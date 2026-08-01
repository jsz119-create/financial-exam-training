# -*- coding: utf-8 -*-
"""汇总端批量导入（PRD 4.4 / 12.2 / 12.3）：

- 校验 ZIP、manifest、checksum、题库版本、名单归属
- 去重：export_id 相同跳过；员工+日期+时间+摘要相同跳过；同人同日保留最新
- 写入快照与汇总表，记录导入日志
"""

from __future__ import annotations

import json
from pathlib import Path

from app.common.constants import STUDY_PACKAGE_EXT
from app.common.errors import BrokenPackageError
from app.common.utils import new_id, now_str, today_str
from app.services.export_service import parse_study_package


def import_folder(db, folder: str | Path) -> dict:
    """导入文件夹内全部 .study 包，返回统计结果。"""
    folder = Path(folder)
    if not folder.is_dir():
        raise BrokenPackageError(f"导入路径不是文件夹：{folder}")
    files = sorted(folder.glob(f"*{STUDY_PACKAGE_EXT}"))
    import_id = new_id()
    stats = {"total": len(files), "success": 0, "duplicate": 0, "broken": 0,
             "version_mismatch": 0, "outside_roster": 0, "details": []}

    known_versions = {r["bank_version"] for r in db.query("SELECT bank_version FROM question_bank_version")}
    roster_codes = {r["employee_code"] for r in db.query("SELECT employee_code FROM roster_employee")}

    for f in files:
        try:
            payload = parse_study_package(f)
        except BrokenPackageError as e:
            stats["broken"] += 1
            stats["details"].append(str(e))
            continue
        m = payload["manifest"]
        code = m.get("employee_code", "")
        if roster_codes and code not in roster_codes:
            stats["outside_roster"] += 1
            stats["details"].append(f"{f.name}：员工编号 {code} 不在名单中，按名单外文件处理")
            continue
        if known_versions and m.get("bank_version") not in known_versions:
            stats["version_mismatch"] += 1
            stats["details"].append(f"{f.name}：题库版本 {m.get('bank_version')} 与汇总端不一致，已列入版本异常名单")
            continue

        # 去重规则（PRD 12.2）
        if db.query_one("SELECT 1 AS x FROM imported_package WHERE export_id=?", (m.get("export_id"),)):
            stats["duplicate"] += 1
            stats["details"].append(f"{f.name}：重复文件已跳过（export_id 相同）")
            continue
        dup = db.query_one(
            """SELECT 1 AS x FROM imported_package
               WHERE employee_code=? AND task_date=? AND exported_at=? AND package_checksum=?""",
            (code, m.get("task_date"), m.get("exported_at"), m.get("checksum")))
        if dup:
            stats["duplicate"] += 1
            stats["details"].append(f"{f.name}：重复文件已跳过（内容完全一致）")
            continue

        # 同人同日多次导出：保留导出时间最新的一份（PRD 12.2-3）
        newer = db.query_one(
            """SELECT exported_at FROM imported_package
               WHERE employee_code=? AND task_date=? ORDER BY exported_at DESC LIMIT 1""",
            (code, m.get("task_date")))
        if newer and newer["exported_at"] > m.get("exported_at", ""):
            stats["duplicate"] += 1
            stats["details"].append(f"{f.name}：同一员工同日已有更新的导出，本包跳过")
            continue
        if newer:
            db.execute("DELETE FROM imported_package WHERE employee_code=? AND task_date=?",
                       (code, m.get("task_date")))
            db.execute("DELETE FROM employee_daily_snapshot WHERE employee_code=? AND task_date=?",
                       (code, m.get("task_date")))

        _write_snapshot(db, import_id, payload, f.name)
        stats["success"] += 1
        stats["details"].append(f"{f.name}：导入成功（{m.get('employee_name')} {m.get('task_date')}）")

    db.execute(
        """INSERT INTO import_log
           (import_id, import_date, folder_path, total_files, success_files,
            duplicate_files, broken_files, version_mismatch_files,
            outside_roster_files, imported_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (import_id, today_str(), str(folder), stats["total"], stats["success"],
         stats["duplicate"], stats["broken"], stats["version_mismatch"],
         stats["outside_roster"], now_str()))
    _refresh_summaries(db)
    stats["import_id"] = import_id
    return stats


def _write_snapshot(db, import_id: str, payload: dict, file_name: str) -> None:
    m = payload["manifest"]
    sim = payload.get("simulation_summary", {}) or {}
    free = payload.get("free_training_summary", {}) or {}
    ready = payload.get("readiness", {}) or {}
    task = payload.get("daily_task", {}) or {}
    status_map = {"qualified": "qualified", "completed": "completed"}
    task_status = status_map.get(m.get("task_status"), "not_completed")
    db.execute(
        """INSERT OR REPLACE INTO employee_daily_snapshot
           (snapshot_id, import_id, employee_code, task_date, submitted, task_status,
            overdue_count, current_wrong_count, recent_simulation_score,
            consecutive_full_score_count, free_training_question_count,
            free_training_accuracy, bank_version, exported_at,
            simulation_scores, raw_payload)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (new_id(), import_id, m.get("employee_code"), m.get("task_date"), 1, task_status,
         ready.get("overdue_count") or task.get("overdue_count") or 0,
         ready.get("current_wrong_count") or 0,
         sim.get("latest_score"), sim.get("consecutive_full_score_count") or 0,
         free.get("question_count") or 0, free.get("accuracy"),
         m.get("bank_version"), m.get("exported_at"),
         json.dumps(sim.get("recent_scores", []), ensure_ascii=False),
         json.dumps(payload, ensure_ascii=False)))
    db.execute(
        """INSERT INTO imported_package
           (export_id, import_id, employee_code, task_date, exported_at,
            package_checksum, file_name)
           VALUES (?,?,?,?,?,?,?)""",
        (m.get("export_id"), import_id, m.get("employee_code"), m.get("task_date"),
         m.get("exported_at"), m.get("checksum"), file_name))


def _refresh_summaries(db) -> None:
    """重算 employee_summary（含风险标记，PRD 5.2 风险识别）。"""
    codes = [r["employee_code"] for r in db.query("SELECT employee_code FROM roster_employee")]
    extra = db.query("SELECT DISTINCT employee_code FROM employee_daily_snapshot")
    for r in extra:
        if r["employee_code"] not in codes:
            codes.append(r["employee_code"])
    for code in codes:
        snaps = db.query(
            "SELECT * FROM employee_daily_snapshot WHERE employee_code=? ORDER BY task_date DESC",
            (code,))
        if not snaps:
            db.execute(
                """INSERT OR IGNORE INTO employee_summary
                   (employee_code, last_task_status, readiness_level, risk_flag)
                   VALUES (?, 'not_submitted', 'not_ready', 'none')""", (code,))
            continue
        latest = snaps[0]
        # 连续 2 天未达标
        unqualified_streak = 0
        for s in snaps:
            if s["task_status"] in ("qualified",):
                break
            unqualified_streak += 1
        # 连续 3 次模拟未满分
        scores = []
        for s in snaps:
            for item in json.loads(s["simulation_scores"] or "[]"):
                scores.append(item.get("score"))
            if len(scores) >= 3:
                break
        sim_fail_streak = 0
        for sc in scores:
            if sc is not None and sc >= 100:
                break
            sim_fail_streak += 1
        overdue_backlog = sum(s["overdue_count"] or 0 for s in snaps[:3])

        reasons = []
        if unqualified_streak >= 2:
            reasons.append(f"连续 {unqualified_streak} 天未达标")
        if sim_fail_streak >= 3:
            reasons.append(f"连续 {sim_fail_streak} 次模拟未满分")
        if overdue_backlog >= 20:
            reasons.append(f"逾期任务积压 {overdue_backlog} 题")
        risk = "high" if (unqualified_streak >= 3 or sim_fail_streak >= 5) else \
               ("medium" if reasons else "none")

        ready = "ready" if (latest["consecutive_full_score_count"] or 0) >= 5 and \
            latest["task_status"] == "qualified" and not (latest["current_wrong_count"] or 0) \
            else ("stabilizing" if (latest["consecutive_full_score_count"] or 0) >= 2 else "not_ready")

        db.execute(
            """INSERT INTO employee_summary
               (employee_code, last_submit_date, last_task_status, current_wrong_count,
                last_simulation_score, consecutive_full_score_count,
                full_bank_coverage_rate, recent_free_training_count,
                readiness_level, risk_flag, risk_reasons)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(employee_code) DO UPDATE SET
                 last_submit_date=excluded.last_submit_date,
                 last_task_status=excluded.last_task_status,
                 current_wrong_count=excluded.current_wrong_count,
                 last_simulation_score=excluded.last_simulation_score,
                 consecutive_full_score_count=excluded.consecutive_full_score_count,
                 full_bank_coverage_rate=excluded.full_bank_coverage_rate,
                 recent_free_training_count=excluded.recent_free_training_count,
                 readiness_level=excluded.readiness_level,
                 risk_flag=excluded.risk_flag,
                 risk_reasons=excluded.risk_reasons""",
            (code, latest["task_date"], latest["task_status"],
             latest["current_wrong_count"] or 0, latest["recent_simulation_score"],
             latest["consecutive_full_score_count"] or 0, 0,
             latest["free_training_question_count"] or 0,
             ready, risk, "；".join(reasons)))
