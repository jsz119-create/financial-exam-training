# -*- coding: utf-8 -*-
"""模拟考试服务（PRD 11）：与普通训练完全分离。

- 限时读取管理员配置；未设置则禁止开考并提示
- 不即时判题；交卷前可改答案；统一交卷评分
- 时间到自动交卷，未答题按错误计入
- 成绩单独记录，永不被订正覆盖
"""

from __future__ import annotations

import random

from app.common.constants import SIMULATION_HISTORY_KEEP
from app.common.enums import AttemptMode, SessionType
from app.common.errors import ConfigError
from app.common.utils import answers_equal, new_id, now_str, today_str
from app.domain.training_calendar import simulation_phase_for_day
from app.services import task_service, training_plan_service, wrong_question_service as wq


def simulation_info(db, employee_code: str, today: str | None = None) -> dict:
    """模拟开考前的动态信息（PRD 11.3 展示块）。"""
    today = today or today_str()
    day_no = task_service.training_day_no(db, today)
    phase = simulation_phase_for_day(day_no)
    info = {"day_no": day_no, "phase": phase.value if phase else None,
            "is_simulation_day": phase is not None}
    counts = db.query_one(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN question_type='single' THEN 1 ELSE 0 END) AS single_count,
                  SUM(CASE WHEN question_type='multi' THEN 1 ELSE 0 END) AS multi_count,
                  SUM(CASE WHEN question_type='judge' THEN 1 ELSE 0 END) AS judge_count
           FROM question WHERE is_active=1""")
    info.update(counts or {"total": 0, "single_count": 0, "multi_count": 0, "judge_count": 0})
    if phase:
        cfg = training_plan_service.phase_config_from_db(db, phase.value)
        info["config"] = cfg
        info["time_limit_minutes"] = cfg["time_limit_minutes"] if cfg else None
        info["scope"] = (cfg["question_scope"] if cfg else "full_bank") or "full_bank"
        info["custom_count"] = cfg["custom_question_count"] if cfg else None
    return info


def start_simulation(db, employee_code: str, today: str | None = None) -> dict:
    """开考。正式模拟未配置限时时必须拒绝（PRD 11.3-4）。"""
    today = today or today_str()
    info = simulation_info(db, employee_code, today)
    if not info["is_simulation_day"]:
        raise ConfigError("今天不是模拟考试日，请在首页完成今日训练任务。")
    if info["time_limit_minutes"] is None:
        raise ConfigError("尚未设置模拟考试时间。请联系管理员在汇总端配置后再开考。")

    # 恢复未完成的模拟（中途关闭可恢复，不判分）
    existing = db.query_one(
        """SELECT * FROM study_session WHERE employee_code=? AND session_type='simulation'
           AND status IN ('in_progress','paused') ORDER BY started_at DESC LIMIT 1""",
        (employee_code,))
    if existing:
        db.execute("UPDATE study_session SET status='in_progress' WHERE session_id=?",
                   (existing["session_id"],))
        return {"session": db.query_one("SELECT * FROM study_session WHERE session_id=?",
                                        (existing["session_id"],)),
                "questions": _session_questions(db, existing["session_id"]),
                "info": info, "resumed": True}

    rows = db.query("SELECT * FROM question WHERE is_active=1")
    random.shuffle(rows)
    if info["scope"] == "custom_count" and info["custom_count"]:
        rows = rows[: int(info["custom_count"])]
    task = task_service.get_or_create_daily_task(db, employee_code, today)
    task_service.start_task(db, task["task_id"])

    sid = new_id()
    db.execute(
        """INSERT INTO study_session
           (session_id, employee_code, session_type, simulation_phase, task_id, status,
            question_count, time_limit_seconds, task_date, started_at)
           VALUES (?,?, 'simulation', ?,?, 'in_progress', ?,?,?,?)""",
        (sid, employee_code, info["phase"], task["task_id"], len(rows),
         int(info["time_limit_minutes"]) * 60, today, now_str()))
    for q in rows:
        db.execute(
            "INSERT OR IGNORE INTO simulation_answer (session_id, question_id, answer_raw, updated_at) VALUES (?,?,NULL,?)",
            (sid, q["question_id"], now_str()))
    return {"session": db.query_one("SELECT * FROM study_session WHERE session_id=?", (sid,)),
            "questions": rows, "info": info, "resumed": False}


def _session_questions(db, session_id: str) -> list[dict]:
    return db.query(
        """SELECT q.* FROM simulation_answer sa
           JOIN question q ON q.question_id = sa.question_id
           WHERE sa.session_id=? ORDER BY sa.rowid""",
        (session_id,))


def save_answer(db, session_id: str, question_id: str, answer_raw: str) -> None:
    db.execute(
        "UPDATE simulation_answer SET answer_raw=?, updated_at=? WHERE session_id=? AND question_id=?",
        (answer_raw, now_str(), session_id, question_id))


def saved_answers(db, session_id: str) -> dict[str, str]:
    rows = db.query(
        "SELECT question_id, answer_raw FROM simulation_answer WHERE session_id=? AND answer_raw IS NOT NULL",
        (session_id,))
    return {r["question_id"]: r["answer_raw"] for r in rows}


def check_timeout(db, session_id: str) -> bool:
    """时间到自动交卷。返回是否已自动交卷。"""
    s = db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))
    if not s or s["status"] not in ("in_progress", "paused"):
        return False
    if s["time_limit_seconds"] is None:
        return False
    from datetime import datetime
    started = datetime.strptime(s["started_at"], "%Y-%m-%d %H:%M:%S")
    elapsed = (datetime.now() - started).total_seconds()
    if elapsed >= s["time_limit_seconds"]:
        submit_simulation(db, session_id, auto=True)
        return True
    return False


def submit_simulation(db, session_id: str, auto: bool = False) -> dict:
    """统一交卷评分：未答题按错误计入，成绩永久记录（PRD 11.1/11.2）。"""
    s = db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))
    if s["status"] == "scored":
        return _result(db, session_id)
    rows = db.query(
        """SELECT sa.question_id, sa.answer_raw, q.question_type, q.correct_answer_norm
           FROM simulation_answer sa JOIN question q ON q.question_id=sa.question_id
           WHERE sa.session_id=?""",
        (session_id,))
    correct_n = 0
    wrong_ids = []
    for r in rows:
        answered = r["answer_raw"] is not None and r["answer_raw"] != ""
        ok = answered and answers_equal(r["question_type"], r["answer_raw"], r["correct_answer_norm"])
        if ok:
            correct_n += 1
        else:
            wrong_ids.append(r["question_id"])
        db.execute(
            """INSERT INTO answer_attempt
               (attempt_id, session_id, employee_code, question_id, mode, review_stage,
                answer_raw, is_correct, used_seconds, answered_at)
               VALUES (?,?,?,?, 'simulation', 'none', ?,?,NULL,?)""",
            (new_id(), session_id, s["employee_code"], r["question_id"],
             r["answer_raw"] or "", 1 if ok else 0, now_str()))
        # 模拟作答也累计题目统计（不影响即时判题规则）
        st = wq.ensure_state(db, s["employee_code"], r["question_id"])
        db.execute(
            """UPDATE question_state SET total_attempts=total_attempts+1,
               total_correct=total_correct+?, total_wrong=total_wrong+?,
               last_result=?, last_answer_raw=?, last_attempt_at=?, dirty_since_export=1
               WHERE employee_code=? AND question_id=?""",
            (1 if ok else 0, 0 if ok else 1, "correct" if ok else "wrong",
             r["answer_raw"] or "", now_str(), s["employee_code"], r["question_id"]))
    total = len(rows) or 1
    score = round(correct_n * 100.0 / total, 1)
    for qid in wrong_ids:
        wq.mark_simulation_wrong(db, s["employee_code"], qid, now_str())

    from datetime import datetime
    started = datetime.strptime(s["started_at"], "%Y-%m-%d %H:%M:%S")
    elapsed = int((datetime.now() - started).total_seconds())
    db.execute(
        """UPDATE study_session SET status='scored', correct_count=?, wrong_count=?,
           score=?, elapsed_seconds=?, auto_submitted=?, submitted_at=?
           WHERE session_id=?""",
        (correct_n, total - correct_n, score, elapsed, 1 if auto else 0, now_str(), session_id))
    if s["task_id"]:
        db.execute("UPDATE daily_task SET simulation_score=? WHERE task_id=?",
                   (score, s["task_id"]))
        task_service.refresh_task_status(db, s["task_id"])
    return _result(db, session_id)


def _result(db, session_id: str) -> dict:
    s = db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))
    wrongs = db.query(
        """SELECT q.question_id, q.stem, q.question_type, q.correct_answer_norm,
                  q.note_text, q.mnemonic, sa.answer_raw
           FROM simulation_answer sa JOIN question q ON q.question_id=sa.question_id
           JOIN answer_attempt aa ON aa.session_id=sa.session_id AND aa.question_id=sa.question_id
           WHERE sa.session_id=? AND aa.mode='simulation' AND aa.is_correct=0""",
        (session_id,))
    return {"session": s, "score": s["score"], "wrong_questions": wrongs,
            "auto_submitted": bool(s["auto_submitted"])}


def recent_simulation_scores(db, employee_code: str, limit: int = SIMULATION_HISTORY_KEEP) -> list[dict]:
    """最近模拟成绩（PRD 11.2-1：记录最近 10 次）。"""
    return db.query(
        """SELECT * FROM study_session WHERE employee_code=? AND session_type='simulation'
           AND status='scored' ORDER BY submitted_at DESC LIMIT ?""",
        (employee_code, limit))


def consecutive_full_scores(db, employee_code: str) -> int:
    """连续满分次数：只认正式/冲刺模拟（PRD 11.2-2）。"""
    rows = db.query(
        """SELECT score FROM study_session WHERE employee_code=?
           AND session_type='simulation' AND status='scored'
           AND simulation_phase IN ('formal','sprint')
           ORDER BY submitted_at DESC""",
        (employee_code,))
    streak = 0
    for r in rows:
        if r["score"] is not None and r["score"] >= 100:
            streak += 1
        else:
            break
    return streak
