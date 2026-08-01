# -*- coding: utf-8 -*-
"""汇总端看板与人员明细（PRD 5.2 / 6.2）。"""

from __future__ import annotations


def latest_task_date(db) -> str | None:
    row = db.query_one("SELECT MAX(task_date) AS d FROM employee_daily_snapshot")
    return row["d"] if row else None


def dashboard(db, task_date: str | None = None) -> dict:
    """首页看板：应收/实收/未提交/未达标/连续满分人数（默认最近导入日）。"""
    date = task_date or latest_task_date(db)
    roster_rows = db.query("SELECT * FROM roster_employee WHERE is_required=1")
    expected = len(roster_rows)
    snaps = db.query(
        "SELECT * FROM employee_daily_snapshot WHERE task_date=?", (date,)) if date else []
    got_codes = {s["employee_code"] for s in snaps}
    not_submitted = [r for r in roster_rows if r["employee_code"] not in got_codes]
    unqualified = [s for s in snaps if s["task_status"] != "qualified"]
    full_score_people = [s for s in snaps if (s["consecutive_full_score_count"] or 0) >= 5]
    return {
        "task_date": date,
        "expected": expected,
        "received": len(snaps),
        "not_submitted_count": len(not_submitted),
        "not_submitted": not_submitted,
        "unqualified_count": len(unqualified),
        "unqualified": unqualified,
        "full_score_count": len(full_score_people),
        "snapshots": snaps,
    }


def people_table(db, task_date: str | None = None,
                 company: str = "", status: str = "") -> list[dict]:
    """人员名单页：按单位/状态筛选，每人一行今日状态。"""
    date = task_date or latest_task_date(db)
    roster_rows = db.query("SELECT * FROM roster_employee ORDER BY company_name, employee_code")
    snaps = {s["employee_code"]: s for s in db.query(
        "SELECT * FROM employee_daily_snapshot WHERE task_date=?", (date,))} if date else {}
    summaries = {s["employee_code"]: s for s in db.query("SELECT * FROM employee_summary")}
    out = []
    for r in roster_rows:
        snap = snaps.get(r["employee_code"])
        summ = summaries.get(r["employee_code"], {})
        row_status = snap["task_status"] if snap else "not_submitted"
        if company and r["company_name"] != company:
            continue
        if status and row_status != status:
            continue
        out.append({
            "employee_code": r["employee_code"], "employee_name": r["employee_name"],
            "company_name": r["company_name"], "is_required": r["is_required"],
            "submitted": 1 if snap else 0, "task_status": row_status,
            "overdue_count": (snap or {}).get("overdue_count"),
            "current_wrong_count": (snap or summ or {}).get("current_wrong_count"),
            "recent_simulation_score": (snap or summ or {}).get("recent_simulation_score")
                                       or (summ or {}).get("last_simulation_score"),
            "consecutive_full_score": (snap or summ or {}).get("consecutive_full_score_count")
                                      or (summ or {}).get("consecutive_full_score_count"),
            "free_count": (snap or {}).get("free_training_question_count"),
            "risk_flag": (summ or {}).get("risk_flag", "none"),
            "risk_reasons": (summ or {}).get("risk_reasons", ""),
            "readiness_level": (summ or {}).get("readiness_level", "not_ready"),
        })
    return out


def person_detail(db, employee_code: str) -> dict:
    """人员明细：30 天达标历史、错题趋势、模拟成绩趋势、自由训练记录。"""
    snaps = db.query(
        "SELECT * FROM employee_daily_snapshot WHERE employee_code=? ORDER BY task_date DESC LIMIT 30",
        (employee_code,))
    snaps.reverse()
    summary = db.query_one("SELECT * FROM employee_summary WHERE employee_code=?", (employee_code,))
    roster_row = db.query_one("SELECT * FROM roster_employee WHERE employee_code=?", (employee_code,))
    return {"roster": roster_row, "summary": summary, "daily": snaps}


def version_anomalies(db) -> list[dict]:
    """题库版本异常名单：快照中版本与汇总端当前版本不一致的记录。"""
    current = db.query_one(
        "SELECT bank_version FROM question_bank_version ORDER BY published_at DESC LIMIT 1")
    if not current:
        return []
    return db.query(
        """SELECT DISTINCT s.employee_code, r.employee_name, s.bank_version, s.task_date
           FROM employee_daily_snapshot s
           LEFT JOIN roster_employee r ON r.employee_code=s.employee_code
           WHERE s.bank_version != ? ORDER BY s.task_date DESC""",
        (current["bank_version"],))


def import_logs(db, limit: int = 20) -> list[dict]:
    return db.query("SELECT * FROM import_log ORDER BY imported_at DESC LIMIT ?", (limit,))
