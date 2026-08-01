# -*- coding: utf-8 -*-
"""考试就绪判定、成就、个人曲线（PRD 1.3 / 5.1）。"""

from __future__ import annotations

from app.common.constants import (
    READINESS_FULL_SCORE_STREAK, READINESS_RECENT_WRONG_DAYS,
)
from app.common.enums import ACHIEVEMENTS
from app.common.utils import add_days, new_id, now_str, today_str
from app.services import simulation_service


def readiness(db, employee_code: str, today: str | None = None) -> dict:
    """考试就绪五项条件（PRD 1.3），全部满足才 ready。"""
    today = today or today_str()
    total_active = db.scalar("SELECT COUNT(*) FROM question WHERE is_active=1") or 0
    answered = db.scalar(
        """SELECT COUNT(*) FROM question_state qs
           JOIN question q ON q.question_id=qs.question_id
           WHERE qs.employee_code=? AND qs.total_attempts>0 AND q.is_active=1""",
        (employee_code,)) or 0
    coverage = (answered / total_active) if total_active else 0.0

    wrong_now = db.scalar(
        """SELECT COUNT(*) FROM question_state qs
           JOIN question q ON q.question_id=qs.question_id
           WHERE qs.employee_code=? AND qs.is_in_wrong_pool=1 AND q.is_active=1""",
        (employee_code,)) or 0

    overdue_tasks = db.scalar(
        """SELECT COUNT(*) FROM daily_task WHERE employee_code=? AND task_date < ?
           AND status='overdue'""",
        (employee_code, today)) or 0
    overdue_reviews = db.scalar(
        """SELECT COUNT(*) FROM question_state qs
           JOIN question q ON q.question_id=qs.question_id
           WHERE qs.employee_code=? AND qs.next_review_stage != 'none'
             AND qs.next_review_date < ? AND q.is_active=1""",
        (employee_code, today)) or 0

    overdue_pending = db.scalar(
        """SELECT COUNT(*) FROM task_item ti
           JOIN daily_task dt ON dt.task_id = ti.task_id
           WHERE dt.employee_code=? AND ti.item_type='overdue'
             AND ti.status IN ('pending','in_progress','failed_pending_reinforce')""",
        (employee_code,)) or 0

    streak = simulation_service.consecutive_full_scores(db, employee_code)

    since = add_days(today, -READINESS_RECENT_WRONG_DAYS)
    recent_uncleared = db.scalar(
        """SELECT COUNT(*) FROM question_state qs
           JOIN question q ON q.question_id=qs.question_id
           WHERE qs.employee_code=? AND qs.is_in_wrong_pool=1
             AND qs.last_attempt_at >= ? AND q.is_active=1""",
        (employee_code, since + " 00:00:00")) or 0

    conditions = {
        "全题库至少完成一次有效作答": total_active > 0 and answered >= total_active,
        "当前无未清零错题": wrong_now == 0,
        "无逾期任务": overdue_tasks == 0 and overdue_reviews == 0 and overdue_pending == 0,
        f"最近连续 {READINESS_FULL_SCORE_STREAK} 次全题库模拟满分": streak >= READINESS_FULL_SCORE_STREAK,
        f"最近 {READINESS_RECENT_WRONG_DAYS} 天无新产生未清零错题": recent_uncleared == 0,
    }
    ready = all(conditions.values())
    passed = sum(1 for v in conditions.values() if v)
    level = "ready" if ready else ("stabilizing" if passed >= 3 else "not_ready")
    return {
        "ready": ready, "level": level, "conditions": conditions,
        "coverage_rate": round(coverage, 4), "answered_count": answered,
        "total_active": total_active, "current_wrong_count": wrong_now,
        "overdue_tasks": overdue_tasks, "overdue_reviews": overdue_reviews,
        "consecutive_full_score": streak,
    }


def update_achievements(db, employee_code: str, today: str | None = None) -> list[dict]:
    """刷新成就（只作激励，不替代任务标准）。"""
    today = today or today_str()
    r = readiness(db, employee_code, today)
    sims = simulation_service.recent_simulation_scores(db, employee_code)
    qualified_days = db.scalar(
        """SELECT COUNT(*) FROM (
             SELECT task_date FROM daily_task
             WHERE employee_code=? AND status IN ('qualified','exported')
             ORDER BY task_date DESC LIMIT 7)""",
        (employee_code,)) or 0
    values = {
        "first_full_score": (1.0 if any(s["score"] >= 100 for s in sims) else 0.0,
                             any(s["score"] >= 100 for s in sims)),
        "stable_full_score": (min(1.0, r["consecutive_full_score"] / READINESS_FULL_SCORE_STREAK),
                              r["consecutive_full_score"] >= READINESS_FULL_SCORE_STREAK),
        "exam_ready": (1.0 if r["ready"] else 0.0, r["ready"]),
        "first_clear_all_wrong": (1.0 if (r["answered_count"] > 0 and r["current_wrong_count"] == 0) else 0.0,
                                  r["answered_count"] > 0 and r["current_wrong_count"] == 0),
        "seven_day_streak": (min(1.0, qualified_days / 7), qualified_days >= 7),
    }
    out = []
    for code, label in ACHIEVEMENTS.items():
        progress, unlocked = values[code]
        row = db.query_one(
            "SELECT * FROM achievement_progress WHERE employee_code=? AND achievement_code=?",
            (employee_code, code))
        if row and row["unlocked"]:
            out.append({"code": code, "label": label, "unlocked": True,
                        "unlocked_at": row["unlocked_at"], "progress": 1.0})
            continue
        db.execute(
            """INSERT INTO achievement_progress (id, employee_code, achievement_code,
                                               unlocked, unlocked_at, progress_value)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(employee_code, achievement_code)
               DO UPDATE SET unlocked=excluded.unlocked,
                             unlocked_at=excluded.unlocked_at,
                             progress_value=excluded.progress_value""",
            (new_id(), employee_code, code, 1 if unlocked else 0,
             now_str() if unlocked else None, progress))
        out.append({"code": code, "label": label, "unlocked": unlocked,
                    "unlocked_at": now_str() if unlocked else None, "progress": progress})
    return out


def personal_curves(db, employee_code: str, days: int = 30) -> dict:
    """个人曲线数据：最近 30 天完成率、错题趋势、模拟成绩、自由训练量。"""
    tasks = db.query(
        """SELECT task_date, completion_rate, new_wrong_count, cleared_wrong_count,
                  simulation_score, status FROM daily_task
           WHERE employee_code=? ORDER BY task_date DESC LIMIT ?""",
        (employee_code, days))
    tasks.reverse()
    sims = simulation_service.recent_simulation_scores(db, employee_code, 10)
    free = db.query(
        """SELECT task_date, SUM(question_count) AS questions,
                  SUM(correct_count) AS correct, SUM(elapsed_seconds) AS seconds
           FROM study_session WHERE employee_code=? AND session_type='free'
           AND status='submitted' GROUP BY task_date ORDER BY task_date DESC LIMIT ?""",
        (employee_code, days))
    free.reverse()
    wrong_now = db.scalar(
        "SELECT COUNT(*) FROM question_state WHERE employee_code=? AND is_in_wrong_pool=1",
        (employee_code,)) or 0
    return {
        "daily": tasks, "simulations": sims, "free_training": free,
        "current_wrong_count": wrong_now,
        "consecutive_full_score": simulation_service.consecutive_full_scores(db, employee_code),
    }
