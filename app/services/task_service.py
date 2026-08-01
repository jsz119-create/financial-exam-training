# -*- coding: utf-8 -*-
"""每日任务生成与状态推进（PRD 8、9）。

优先级（不可颠倒）：逾期 → 到期复习 → 当天计划 → 当天新错题强化。
达标：四项同时完成，状态才变为 qualified。
"""

from __future__ import annotations

import random

from app.common.constants import REVIEW_DAY_MIN_RATIO
from app.common.enums import TaskItemStatus, TaskStatus
from app.common.utils import days_between, new_id, now_str, today_str
from app.domain.training_calendar import plan_for_day
from app.services import wrong_question_service as wq
from app.services.question_bank_service import active_questions


# ---------------------------------------------------------------- 生成

def training_day_no(db, today: str | None = None) -> int:
    today = today or today_str()
    row = db.query_one("SELECT value FROM runtime_flag WHERE key='training_start_date'")
    if not row or not row["value"]:
        # 未配置开始日时以员工建档日为开始日
        prof = db.query_one("SELECT training_start_date FROM employee_profile LIMIT 1")
        if not prof or not prof["training_start_date"]:
            return 1
        start = prof["training_start_date"]
    else:
        start = row["value"]
    return max(1, days_between(start, today) + 1)


def rollover_overdue(db, employee_code: str, today: str) -> int:
    """把此前未完成任务的 pending 项转为逾期，返回逾期题数。"""
    old_tasks = db.query(
        """SELECT * FROM daily_task WHERE employee_code=? AND task_date < ?
           AND status NOT IN ('qualified','exported')""",
        (employee_code, today))
    count = 0
    for t in old_tasks:
        pending = db.query(
            """SELECT * FROM task_item WHERE task_id=?
               AND status IN ('pending','in_progress','failed_pending_reinforce')""",
            (t["task_id"],))
        if pending:
            count += len(pending)
            db.execute("UPDATE daily_task SET status='overdue' WHERE task_id=?", (t["task_id"],))
        else:
            # 没有欠账的历史任务按“未达标”收尾归档，避免永远悬挂阻塞就绪判定
            db.execute("UPDATE daily_task SET status='completed' WHERE task_id=? AND status='overdue'",
                       (t["task_id"],))
    return count


def generate_daily_task(db, employee_code: str, today: str | None = None) -> dict:
    """生成（或返回已生成的）今日任务。每天必须自动有“今日必做任务”。"""
    today = today or today_str()
    existing = db.query_one(
        "SELECT * FROM daily_task WHERE employee_code=? AND task_date=?",
        (employee_code, today))
    if existing:
        return existing

    day_no = training_day_no(db, today)
    plan = plan_for_day(day_no)
    overdue_n = rollover_overdue(db, employee_code, today)

    task_id = new_id()
    db.execute(
        """INSERT INTO daily_task
           (task_id, employee_code, task_date, training_day_no, main_task,
            status, overdue_count)
           VALUES (?,?,?,?,?,?,?)""",
        (task_id, employee_code, today, day_no, plan.main_task,
         TaskStatus.NOT_STARTED.value, overdue_n))

    order = 0
    queued: set[str] = set()

    def add_item(item_type: str, qid: str, stage: str):
        nonlocal order
        order += 1
        queued.add(qid)
        db.execute(
            """INSERT INTO task_item (item_id, task_id, item_type, question_id,
                                      stage_label, queue_order, status)
               VALUES (?,?,?,?,?,?, 'pending')""",
            (new_id(), task_id, item_type, qid, stage, order))

    # 1. 逾期任务（昨日未完成项“转移”到今日队列最前，原条目随迁避免重复计数）
    overdue_items = db.query(
        """SELECT ti.* FROM task_item ti
           JOIN daily_task dt ON dt.task_id = ti.task_id
           WHERE dt.employee_code=? AND dt.task_date < ? AND dt.status='overdue'
             AND ti.status IN ('pending','in_progress','failed_pending_reinforce')
           ORDER BY dt.task_date, ti.queue_order""",
        (employee_code, today))
    for it in overdue_items:
        if it["question_id"] in queued:
            db.execute("DELETE FROM task_item WHERE item_id=?", (it["item_id"],))
            continue
        order += 1
        queued.add(it["question_id"])
        db.execute(
            """UPDATE task_item SET task_id=?, item_type='overdue', stage_label='overdue',
               status='pending', queue_order=? WHERE item_id=?""",
            (task_id, order, it["item_id"]))

    # 2. 到期复习（D1/D3/D7/D14）
    due = wq.due_reviews(db, employee_code, today)
    for st in due:
        if st["question_id"] not in queued:
            add_item("review", st["question_id"], st["next_review_stage"])

    # 3. 当天计划任务
    plan_n = 0
    if plan.main_task in ("full_bank", "half_timed"):
        for q in active_questions(db):
            if q["question_id"] not in queued:
                add_item("full_bank", q["question_id"], "plan")
                plan_n += 1
    elif plan.main_task == "review_mixed":
        # 复习日保底强度：不足全题库 40% 补弱项题（PRD 8.4-3）
        total_active = db.scalar("SELECT COUNT(*) FROM question WHERE is_active=1") or 0
        target = int(total_active * REVIEW_DAY_MIN_RATIO)
        deficit = max(0, target - len(queued))
        if deficit:
            for q in wq.weak_questions(db, employee_code, deficit, queued):
                add_item("mixed", q["question_id"], "plan")
                plan_n += 1
    elif plan.main_task == "sim_correct":
        # 模拟错题订正：当前错题池全部进入今日订正队列
        for st in wq.wrong_pool(db, employee_code):
            if st["question_id"] not in queued:
                add_item("mixed", st["question_id"], "sim_correct")
                plan_n += 1
    # simulation_pre / simulation_formal：题目在模拟场次内统一抽取，不进日常队列

    db.execute(
        """UPDATE daily_task SET due_review_count=?, plan_question_count=?,
           overdue_count=? WHERE task_id=?""",
        (len(due), plan_n, len(overdue_items), task_id))
    return db.query_one("SELECT * FROM daily_task WHERE task_id=?", (task_id,))


def get_or_create_daily_task(db, employee_code: str, today: str | None = None) -> dict:
    return generate_daily_task(db, employee_code, today)


# ---------------------------------------------------------------- 队列操作

def task_items(db, task_id: str) -> list[dict]:
    return db.query(
        "SELECT * FROM task_item WHERE task_id=? ORDER BY queue_order", (task_id,))


def next_pending_item(db, task_id: str) -> dict | None:
    return db.query_one(
        """SELECT * FROM task_item WHERE task_id=?
           AND status IN ('pending','failed_pending_reinforce')
           ORDER BY queue_order LIMIT 1""",
        (task_id,))


def append_reinforce_item(db, task_id: str, question_id: str) -> None:
    """错题强化项追加到今日队列尾部（当天训练结束前必须再出现）。"""
    max_order = db.scalar(
        "SELECT COALESCE(MAX(queue_order),0) FROM task_item WHERE task_id=?", (task_id,))
    db.execute(
        """INSERT INTO task_item (item_id, task_id, item_type, question_id,
                                  stage_label, queue_order, status)
           VALUES (?,?,?,?,?,?, 'pending')""",
        (new_id(), task_id, "reinforce", question_id, "same_day_reinforce", max_order + 1))


def mark_item(db, item_id: str, status: str) -> None:
    db.execute(
        "UPDATE task_item SET status=?, attempt_count_in_item=attempt_count_in_item+1 WHERE item_id=?",
        (status, item_id))


# ---------------------------------------------------------------- 状态推进

def refresh_task_status(db, task_id: str) -> dict:
    """重算完成度与达标状态（PRD 8.1：四项同时满足才 qualified）。"""
    task = db.query_one("SELECT * FROM daily_task WHERE task_id=?", (task_id,))
    if not task or task["status"] == "exported":
        return task
    items = task_items(db, task_id)
    total = len(items)
    done = sum(1 for i in items if i["status"] == TaskItemStatus.COMPLETED.value)
    remaining = total - done
    rate = (done / total) if total else 1.0

    is_sim_day = task["main_task"] in ("simulation_pre", "simulation_formal")
    sim_done = task["simulation_score"] is not None if is_sim_day else True

    if remaining == 0 and sim_done:
        status = TaskStatus.QUALIFIED.value
        finished = now_str()
    elif task["started_at"] and rate >= 1.0:
        status = TaskStatus.COMPLETED.value
        finished = None
    elif task["started_at"]:
        status = task["status"] if task["status"] in ("paused",) else TaskStatus.IN_PROGRESS.value
        finished = None
    else:
        status = TaskStatus.NOT_STARTED.value
        finished = None
    db.execute(
        "UPDATE daily_task SET status=?, completion_rate=?, finished_at=COALESCE(?, finished_at) WHERE task_id=?",
        (status, rate, finished, task_id))
    return db.query_one("SELECT * FROM daily_task WHERE task_id=?", (task_id,))


def start_task(db, task_id: str) -> None:
    task = db.query_one("SELECT * FROM daily_task WHERE task_id=?", (task_id,))
    if task["status"] in (TaskStatus.NOT_STARTED.value, TaskStatus.PAUSED.value,
                          TaskStatus.OVERDUE.value):
        db.execute(
            "UPDATE daily_task SET status='in_progress', started_at=COALESCE(started_at, ?) WHERE task_id=?",
            (now_str(), task_id))


def pause_task(db, task_id: str) -> None:
    db.execute(
        "UPDATE daily_task SET status='paused' WHERE task_id=? AND status='in_progress'",
        (task_id,))


def task_summary(db, task_id: str) -> dict:
    task = db.query_one("SELECT * FROM daily_task WHERE task_id=?", (task_id,))
    items = task_items(db, task_id)
    by_type: dict[str, dict] = {}
    for it in items:
        g = by_type.setdefault(it["item_type"], {"total": 0, "done": 0})
        g["total"] += 1
        if it["status"] == "completed":
            g["done"] += 1
    return {"task": task, "groups": by_type, "items_total": len(items),
            "items_done": sum(1 for i in items if i["status"] == "completed")}


def check_clock_anomaly(db, today: str | None = None) -> bool:
    """员工本机时间回拨检测（PRD 14）。返回是否异常并记录。"""
    today = today or today_str()
    row = db.query_one("SELECT value FROM runtime_flag WHERE key='last_open_date'")
    anomaly = bool(row and row["value"] and today < row["value"])
    if anomaly:
        db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('clock_anomaly', ?)",
                   (f"上次启动日期 {row['value']} 晚于当前系统日期 {today}",))
    if not row or not row["value"] or today > row["value"]:
        db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('last_open_date', ?)",
                   (today,))
    return anomaly
