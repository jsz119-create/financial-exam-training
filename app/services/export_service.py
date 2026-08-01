# -*- coding: utf-8 -*-
"""员工导出包（PRD 12.1）：.study = ZIP 容器，含 manifest、增量与校验摘要。

即使未达标也允许导出，但 manifest 必须明确标注未达标状态（PRD 14）。
"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime
from pathlib import Path

from app.common.constants import (
    APP_VERSION, STUDY_ANSWER_ATTEMPT_DELTA, STUDY_CHECKSUM, STUDY_DAILY_TASK,
    STUDY_FREE_TRAINING_SUMMARY, STUDY_MANIFEST, STUDY_PACKAGE_EXT,
    STUDY_QUESTION_STATE_DELTA, STUDY_SIMULATION_SUMMARY,
)
from app.common.errors import PackageError
from app.common.utils import new_id, now_str, payload_checksum, sha256_text, today_str
from app.services import readiness_service, simulation_service, task_service


def build_export_payload(db, employee_code: str, today: str | None = None) -> dict:
    """组装导出包全部内容（不落盘），供打包与测试使用。"""
    today = today or today_str()
    profile = db.query_one(
        "SELECT * FROM employee_profile WHERE employee_code=?", (employee_code,))
    if not profile:
        raise PackageError("尚未建立员工档案，无法导出。")
    bank = db.query_one(
        "SELECT * FROM question_bank_version ORDER BY published_at DESC LIMIT 1")
    config_version = db.query_one("SELECT value FROM runtime_flag WHERE key='config_version'")
    task = task_service.get_or_create_daily_task(db, employee_code, today)

    # 作答日志增量：上次导出以来
    last_export = db.query_one(
        "SELECT exported_at FROM export_package WHERE employee_code=? ORDER BY exported_at DESC LIMIT 1",
        (employee_code,))
    since = last_export["exported_at"] if last_export else "1970-01-01 00:00:00"
    attempts = db.query(
        "SELECT * FROM answer_attempt WHERE employee_code=? AND answered_at > ? ORDER BY answered_at",
        (employee_code, since))
    state_delta = db.query(
        "SELECT * FROM question_state WHERE employee_code=? AND dirty_since_export=1",
        (employee_code,))
    sims = simulation_service.recent_simulation_scores(db, employee_code)
    free_today = db.query_one(
        """SELECT COALESCE(SUM(question_count),0) AS questions,
                  COALESCE(SUM(correct_count),0) AS correct,
                  COALESCE(SUM(elapsed_seconds),0) AS seconds,
                  COALESCE(SUM(wrong_count),0) AS wrongs
           FROM study_session WHERE employee_code=? AND session_type='free'
           AND status='submitted' AND task_date=?""",
        (employee_code, today))
    free_acc = (free_today["correct"] / free_today["questions"]) if free_today["questions"] else None
    ready = readiness_service.readiness(db, employee_code, today)

    # 达标判定：允许未达标导出，但状态必须明确标注
    if task["status"] == "qualified":
        task_status = "qualified"
    elif task["status"] in ("completed",):
        task_status = "completed"      # 未达标：必做题做完但错题未清零
    else:
        task_status = "not_completed"  # 未达标

    payload = {
        "manifest": {
            "export_id": new_id(),
            "employee_code": employee_code,
            "employee_name": profile["employee_name"],
            "company_name": profile["company_name"],
            "task_date": today,
            "task_status": task_status,
            "bank_version": bank["bank_version"] if bank else "",
            "app_version": APP_VERSION,
            "config_version": config_version["value"] if config_version else "",
            "exported_at": now_str(),
        },
        "daily_task": task,
        "question_state_delta": state_delta,
        "answer_attempt_delta": attempts,
        "simulation_summary": {
            "recent_scores": [
                {"score": s["score"], "phase": s["simulation_phase"],
                 "submitted_at": s["submitted_at"], "auto_submitted": s["auto_submitted"]}
                for s in sims],
            "consecutive_full_score_count": simulation_service.consecutive_full_scores(db, employee_code),
            "latest_score": sims[0]["score"] if sims else None,
        },
        "free_training_summary": {
            "task_date": today,
            "question_count": free_today["questions"],
            "accuracy": round(free_acc, 4) if free_acc is not None else None,
            "elapsed_seconds": free_today["seconds"],
            "wrong_count": free_today["wrongs"],
        },
        "readiness": {
            "level": ready["level"],
            "coverage_rate": ready["coverage_rate"],
            "current_wrong_count": ready["current_wrong_count"],
            "consecutive_full_score": ready["consecutive_full_score"],
            "overdue_count": task["overdue_count"],
        },
    }
    payload["manifest"]["checksum"] = payload_checksum(
        {k: v for k, v in payload.items() if k != "manifest"})
    return payload


def export_study_package(db, employee_code: str, out_dir: str | Path,
                         today: str | None = None) -> Path:
    """生成 .study 文件：{编号}_{姓名}_{日期}_{时分秒}.study"""
    payload = build_export_payload(db, employee_code, today)
    m = payload["manifest"]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = "".join(c for c in m["employee_name"] if c not in '\\/:*?"<>|')
    file_name = f"{m['employee_code']}_{safe_name}_{stamp}{STUDY_PACKAGE_EXT}"
    out = Path(out_dir) / file_name
    out.parent.mkdir(parents=True, exist_ok=True)

    files = {
        STUDY_MANIFEST: json.dumps(m, ensure_ascii=False, indent=2),
        STUDY_DAILY_TASK: json.dumps(payload["daily_task"], ensure_ascii=False, indent=2),
        STUDY_QUESTION_STATE_DELTA: json.dumps(payload["question_state_delta"], ensure_ascii=False),
        STUDY_ANSWER_ATTEMPT_DELTA: json.dumps(payload["answer_attempt_delta"], ensure_ascii=False),
        STUDY_SIMULATION_SUMMARY: json.dumps(payload["simulation_summary"], ensure_ascii=False, indent=2),
        STUDY_FREE_TRAINING_SUMMARY: json.dumps(payload["free_training_summary"], ensure_ascii=False, indent=2),
    }
    digest = sha256_text("".join(files[k] for k in sorted(files)))
    files[STUDY_CHECKSUM] = digest
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)

    db.execute(
        """INSERT INTO export_package
           (export_id, employee_code, task_date, task_status, bank_version,
            app_version, config_version, package_checksum, exported_at, file_name)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (m["export_id"], employee_code, m["task_date"], m["task_status"],
         m["bank_version"], m["app_version"], m["config_version"],
         m["checksum"], m["exported_at"], file_name))
    db.execute("UPDATE question_state SET dirty_since_export=0 WHERE employee_code=?",
               (employee_code,))
    db.execute("UPDATE answer_attempt SET exported=1 WHERE employee_code=? AND exported=0",
               (employee_code,))
    # 达标任务导出后进入 exported 终态
    task = payload["daily_task"]
    if task["status"] == "qualified":
        db.execute("UPDATE daily_task SET status='exported' WHERE task_id=?", (task["task_id"],))
    return out


def parse_study_package(path: str | Path) -> dict:
    """汇总端解析并校验 .study 包（PRD 12.3）。损坏即抛 BrokenPackageError。"""
    from app.common.errors import BrokenPackageError
    p = Path(path)
    try:
        with zipfile.ZipFile(p) as zf:
            names = set(zf.namelist())
            if STUDY_MANIFEST not in names or STUDY_CHECKSUM not in names:
                raise BrokenPackageError(f"{p.name}：包内缺少 manifest.json 或 checksum.sha256")
            contents = {}
            for name in (STUDY_MANIFEST, STUDY_DAILY_TASK, STUDY_QUESTION_STATE_DELTA,
                         STUDY_ANSWER_ATTEMPT_DELTA, STUDY_SIMULATION_SUMMARY,
                         STUDY_FREE_TRAINING_SUMMARY):
                contents[name] = zf.read(name).decode("utf-8") if name in names else ""
            stored = zf.read(STUDY_CHECKSUM).decode("utf-8").strip()
    except zipfile.BadZipFile:
        raise BrokenPackageError(f"{p.name}：文件损坏，不是有效的数据包")
    except UnicodeDecodeError:
        raise BrokenPackageError(f"{p.name}：包内容编码损坏")
    digest = sha256_text("".join(contents[k] for k in sorted(contents)))
    if digest != stored:
        raise BrokenPackageError(f"{p.name}：校验摘要不匹配，文件可能被篡改或损坏")
    try:
        manifest = json.loads(contents[STUDY_MANIFEST])
    except json.JSONDecodeError:
        raise BrokenPackageError(f"{p.name}：manifest.json 损坏")
    payload = {"manifest": manifest}
    for key, name in (("daily_task", STUDY_DAILY_TASK),
                      ("question_state_delta", STUDY_QUESTION_STATE_DELTA),
                      ("answer_attempt_delta", STUDY_ANSWER_ATTEMPT_DELTA),
                      ("simulation_summary", STUDY_SIMULATION_SUMMARY),
                      ("free_training_summary", STUDY_FREE_TRAINING_SUMMARY)):
        try:
            payload[key] = json.loads(contents[name]) if contents[name] else ({} if "summary" in key or key == "daily_task" else [])
        except json.JSONDecodeError:
            payload[key] = {} if "summary" in key or key == "daily_task" else []
    return payload
