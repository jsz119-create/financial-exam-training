# -*- coding: utf-8 -*-
"""训练场次服务：普通训练（即时判题）、自由训练、断点恢复（PRD 5.1/8.5/14）。"""

from __future__ import annotations

import random

from app.common.enums import AttemptMode, SessionStatus, SessionType
from app.common.utils import new_id, now_str, today_str
from app.services import task_service, wrong_question_service as wq
from app.services.question_bank_service import question_by_id

ITEM_MODE = {
    "overdue": AttemptMode.DAILY.value,
    "full_bank": AttemptMode.DAILY.value,
    "mixed": AttemptMode.DAILY.value,
    "review": AttemptMode.REVIEW.value,
    "reinforce": AttemptMode.REINFORCE.value,
}


# ---------------------------------------------------------------- 今日任务场次

def start_task_session(db, employee_code: str, task_id: str) -> dict:
    """为今日任务开启（或恢复）训练场次。"""
    task_service.start_task(db, task_id)
    existing = db.query_one(
        """SELECT * FROM study_session WHERE employee_code=? AND task_id=?
           AND status IN ('in_progress','paused') AND session_type != 'simulation'
           ORDER BY started_at DESC LIMIT 1""",
        (employee_code, task_id))
    if existing:
        db.execute("UPDATE study_session SET status='in_progress' WHERE session_id=?",
                   (existing["session_id"],))
        return db.query_one("SELECT * FROM study_session WHERE session_id=?",
                            (existing["session_id"],))
    sid = new_id()
    count = db.scalar(
        """SELECT COUNT(*) FROM task_item WHERE task_id=?
           AND status IN ('pending','failed_pending_reinforce')""",
        (task_id,))
    task = db.query_one("SELECT * FROM daily_task WHERE task_id=?", (task_id,))
    db.execute(
        """INSERT INTO study_session
           (session_id, employee_code, session_type, task_id, status,
            question_count, task_date, started_at)
           VALUES (?,?,?,?, 'in_progress', ?, ?, ?)""",
        (sid, employee_code, SessionType.FULL_BANK.value, task_id, count,
         task["task_date"], now_str()))
    return db.query_one("SELECT * FROM study_session WHERE session_id=?", (sid,))


def submit_task_answer(db, session_id: str, item_id: str, answer_raw: str,
                       used_seconds: int = 0) -> dict:
    """普通训练作答：即时判题，答错显示解析并触发当天强化。"""
    session = db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))
    item = db.query_one("SELECT * FROM task_item WHERE item_id=?", (item_id,))
    q = question_by_id(db, item["question_id"])
    emp = session["employee_code"]
    mode = ITEM_MODE.get(item["item_type"], AttemptMode.DAILY.value)
    review_stage = item["stage_label"] if item["item_type"] == "review" else "none"

    from app.common.utils import answers_equal
    correct = answers_equal(q["question_type"], answer_raw, q["correct_answer_norm"])

    db.execute(
        """INSERT INTO answer_attempt
           (attempt_id, session_id, employee_code, question_id, mode, review_stage,
            answer_raw, is_correct, used_seconds, answered_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (new_id(), session_id, emp, q["question_id"], mode, review_stage,
         answer_raw, 1 if correct else 0, used_seconds, now_str()))

    ev = wq.apply_attempt_result(db, emp, q["question_id"], correct, mode,
                                 review_stage, session["task_date"], answer_raw)
    task_id = session["task_id"]

    if correct:
        task_service.mark_item(db, item_id, "completed")
        if mode == AttemptMode.REINFORCE.value and not ev["cleared"]:
            task_service.append_reinforce_item(db, task_id, q["question_id"])
        if ev["cleared"]:
            db.execute(
                "UPDATE daily_task SET cleared_wrong_count=cleared_wrong_count+1 WHERE task_id=?",
                (task_id,))
    else:
        task_service.mark_item(db, item_id, "completed" if mode != AttemptMode.REINFORCE.value
                               else "failed_pending_reinforce")
        task_service.append_reinforce_item(db, task_id, q["question_id"])
        if mode != AttemptMode.REINFORCE.value:
            db.execute(
                "UPDATE daily_task SET new_wrong_count=new_wrong_count+1 WHERE task_id=?",
                (task_id,))

    db.execute(
        """UPDATE study_session SET correct_count=correct_count+?, wrong_count=wrong_count+?,
           elapsed_seconds=elapsed_seconds+? WHERE session_id=?""",
        (1 if correct else 0, 0 if correct else 1, used_seconds, session_id))
    task = task_service.refresh_task_status(db, task_id)

    return {
        "is_correct": correct,
        "correct_answer": q["correct_answer_raw"] or q["correct_answer_norm"],
        "explanation": q["note_text"] or "",
        "mnemonic": q["mnemonic"] or "",
        "event": ev,
        "reinforce_target": 3,
        "task_status": task["status"],
        "remaining": task_service.task_summary(db, task_id)["items_total"]
                     - task_service.task_summary(db, task_id)["items_done"],
    }


def pause_session(db, session_id: str) -> None:
    """中途退出：场次保留为 paused，再次打开恢复（关闭不等于完成）。"""
    db.execute(
        "UPDATE study_session SET status='paused' WHERE session_id=? AND status='in_progress'",
        (session_id,))
    session = db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))
    if session and session["task_id"]:
        task_service.pause_task(db, session["task_id"])


def find_unfinished_session(db, employee_code: str) -> dict | None:
    """恢复续做（PRD 5.3）：返回最近的未完成普通训练场次。"""
    return db.query_one(
        """SELECT * FROM study_session WHERE employee_code=?
           AND status IN ('in_progress','paused') AND session_type != 'simulation'
           ORDER BY started_at DESC LIMIT 1""",
        (employee_code,))


# ---------------------------------------------------------------- 自由训练

FREE_SCOPES = ("full", "by_type", "by_category", "wrong", "mastered")


def select_free_questions(db, employee_code: str, scope: str, count,
                          question_type: str = "", category: str = "",
                          shuffle: bool = True) -> list[dict]:
    """自由训练抽题（PRD 8.5）。count 为 None 表示全部。"""
    if scope == "wrong":
        rows = db.query(
            """SELECT q.* FROM question q
               JOIN question_state qs ON qs.question_id=q.question_id AND qs.employee_code=?
               WHERE qs.is_in_wrong_pool=1 AND q.is_active=1""",
            (employee_code,))
    elif scope == "mastered":
        rows = db.query(
            """SELECT q.* FROM question q
               JOIN question_state qs ON qs.question_id=q.question_id AND qs.employee_code=?
               WHERE qs.mastery_level>=4 AND q.is_active=1""",
            (employee_code,))
    elif scope == "by_type" and question_type:
        rows = db.query("SELECT * FROM question WHERE is_active=1 AND question_type=?",
                        (question_type,))
    elif scope == "by_category" and category:
        rows = db.query("SELECT * FROM question WHERE is_active=1 AND category=?",
                        (category,))
    else:
        rows = db.query("SELECT * FROM question WHERE is_active=1")
    if shuffle:
        random.shuffle(rows)
    if count:
        rows = rows[: int(count)]
    return rows


def start_free_session(db, employee_code: str, questions: list[dict]) -> dict:
    if not questions:
        from app.common.errors import AppError
        raise AppError("该范围下没有可练习的题目。")
    sid = new_id()
    db.execute(
        """INSERT INTO study_session
           (session_id, employee_code, session_type, status, question_count,
            task_date, started_at)
           VALUES (?,?, 'free', 'in_progress', ?, ?, ?)""",
        (sid, employee_code, len(questions), today_str(), now_str()))
    return db.query_one("SELECT * FROM study_session WHERE session_id=?", (sid,))


def submit_free_answer(db, session_id: str, question_id: str, answer_raw: str,
                       used_seconds: int = 0) -> dict:
    """自由训练作答：计入记录与曲线；答错进错题池并触发当天强化；
    但不改变今日必做任务达标判断（PRD 8.5）。"""
    session = db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))
    q = question_by_id(db, question_id)
    emp = session["employee_code"]

    from app.common.utils import answers_equal
    correct = answers_equal(q["question_type"], answer_raw, q["correct_answer_norm"])

    db.execute(
        """INSERT INTO answer_attempt
           (attempt_id, session_id, employee_code, question_id, mode, review_stage,
            answer_raw, is_correct, used_seconds, answered_at)
           VALUES (?,?,?,?, 'free', 'none', ?,?,?,?)""",
        (new_id(), session_id, emp, question_id, answer_raw,
         1 if correct else 0, used_seconds, now_str()))

    ev = wq.apply_attempt_result(db, emp, question_id, correct, "free", "none",
                                 session["task_date"], answer_raw)
    if not correct:
        # 自由训练答错 → 进入错题池 + 今日强化队列（PRD 8.5-4）
        task = task_service.get_or_create_daily_task(db, emp, session["task_date"])
        task_service.append_reinforce_item(db, task["task_id"], question_id)
        db.execute(
            "UPDATE daily_task SET new_wrong_count=new_wrong_count+1 WHERE task_id=?",
            (task["task_id"],))
        task_service.refresh_task_status(db, task["task_id"])

    db.execute(
        """UPDATE study_session SET correct_count=correct_count+?, wrong_count=wrong_count+?,
           elapsed_seconds=elapsed_seconds+? WHERE session_id=?""",
        (1 if correct else 0, 0 if correct else 1, used_seconds, session_id))
    return {
        "is_correct": correct,
        "correct_answer": q["correct_answer_raw"] or q["correct_answer_norm"],
        "explanation": q["note_text"] or "",
        "mnemonic": q["mnemonic"] or "",
        "event": ev,
    }


def finish_free_session(db, session_id: str) -> dict:
    db.execute("UPDATE study_session SET status='submitted', submitted_at=? WHERE session_id=?",
               (now_str(), session_id))
    return db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))


def categories(db) -> list[str]:
    rows = db.query(
        "SELECT DISTINCT category FROM question WHERE is_active=1 AND category IS NOT NULL AND category != '' ORDER BY category")
    return [r["category"] for r in rows]
