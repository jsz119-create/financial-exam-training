# -*- coding: utf-8 -*-
"""错题算法（PRD 10）：

- 当天错题连续 3 次强化（中间答错归零重排）
- 跨日复习 D+1 / D+3 / D+7 / D+14，任一节点答错重启周期
- 掌握等级 0-6
"""

from __future__ import annotations

from app.common.constants import REVIEW_STAGE_OFFSETS, REVIEW_STAGES, SAME_DAY_REINFORCE_TARGET
from app.common.utils import add_days, new_id, now_str
from app.domain.state_machine import REVIEW_STAGE_MASTERY


def ensure_state(db, employee_code: str, question_id: str) -> dict:
    row = db.query_one(
        "SELECT * FROM question_state WHERE employee_code=? AND question_id=?",
        (employee_code, question_id))
    if row:
        return row
    db.execute(
        """INSERT INTO question_state
           (id, employee_code, question_id, next_review_stage, is_in_wrong_pool)
           VALUES (?,?,?,?,0)""",
        (new_id(), employee_code, question_id, "none"))
    return db.query_one(
        "SELECT * FROM question_state WHERE employee_code=? AND question_id=?",
        (employee_code, question_id))


def apply_attempt_result(db, employee_code: str, question_id: str, is_correct: bool,
                         mode: str, review_stage: str, today: str,
                         answer_raw: str = "") -> dict:
    """把一次作答结果写入题目状态。返回事件描述，由调用方决定队列动作。

    mode: daily / review / reinforce / free（模拟模式由 simulation_service 单独处理）
    事件: reinforce_needed / reinforce_progress / reinforce_cleared /
          reinforce_reset / review_advanced / mastered / review_failed / none
    """
    st = ensure_state(db, employee_code, question_id)
    events = {"event": "none", "streak": st["same_day_reinforce_streak"] or 0,
              "cleared": False, "review_failed": False}

    total_attempts = (st["total_attempts"] or 0) + 1
    total_correct = (st["total_correct"] or 0) + (1 if is_correct else 0)
    total_wrong = (st["total_wrong"] or 0) + (0 if is_correct else 1)
    current_streak = (st["current_streak"] or 0) + 1 if is_correct else 0
    mastery = st["mastery_level"] or 0
    streak = st["same_day_reinforce_streak"] or 0
    in_pool = st["is_in_wrong_pool"] or 0
    next_review_date = st["next_review_date"]
    next_review_stage = st["next_review_stage"] or "none"
    base_date = st["reinforce_base_date"]

    if is_correct:
        if mode == "reinforce":
            streak += 1
            events["streak"] = streak
            if streak >= SAME_DAY_REINFORCE_TARGET:
                # 当天强化完成 → 启动跨日复习周期
                in_pool = 0
                mastery = max(mastery, 2)
                base_date = today
                next_review_stage = "D1"
                next_review_date = add_days(today, REVIEW_STAGE_OFFSETS["D1"])
                events.update(event="reinforce_cleared", cleared=True)
            else:
                events["event"] = "reinforce_progress"
        elif mode == "review":
            # 跨日节点通过 → 推进到下一节点
            stage = review_stage if review_stage in REVIEW_STAGES else next_review_stage
            if stage in REVIEW_STAGES:
                mastery = max(mastery, REVIEW_STAGE_MASTERY[stage])
                idx = REVIEW_STAGES.index(stage)
                if idx + 1 < len(REVIEW_STAGES):
                    nxt = REVIEW_STAGES[idx + 1]
                    anchor = base_date or today
                    next_review_stage = nxt
                    next_review_date = add_days(anchor, REVIEW_STAGE_OFFSETS[nxt])
                    events["event"] = "review_advanced"
                else:
                    next_review_stage = "none"
                    next_review_date = None
                    mastery = 6
                    events["event"] = "mastered"
        else:
            # daily / free：只更新记录；自由训练不推进到期复习节点（PRD 8.5-5）
            events["event"] = "none"
            if mastery == 0:
                mastery = 0  # 答对不改变“未纳入记忆周期”的事实，由强化/复习驱动
    else:
        # 答错：进入错题池，强化归零
        current_streak = 0
        streak = 0
        in_pool = 1
        mastery = 1
        if mode == "review":
            # 跨日节点失败：强化清零后从 D+1 重新计算（PRD 10.2）
            next_review_stage = "none"
            next_review_date = None
            base_date = None
            events.update(event="review_failed", review_failed=True)
        elif mode == "reinforce":
            events["event"] = "reinforce_reset"
        else:
            events["event"] = "reinforce_needed"

    db.execute(
        """UPDATE question_state SET
           total_attempts=?, total_correct=?, total_wrong=?, current_streak=?,
           same_day_reinforce_streak=?, mastery_level=?, last_result=?,
           last_answer_raw=?, last_attempt_at=?, next_review_date=?,
           next_review_stage=?, is_in_wrong_pool=?, reinforce_base_date=?,
           dirty_since_export=1
           WHERE employee_code=? AND question_id=?""",
        (total_attempts, total_correct, total_wrong, current_streak, streak, mastery,
         "correct" if is_correct else "wrong", answer_raw, now_str(),
         next_review_date, next_review_stage, in_pool, base_date,
         employee_code, question_id))
    return events


def mark_simulation_wrong(db, employee_code: str, question_id: str, when: str) -> None:
    """模拟考试判出的错题：进入错题池，等待普通训练订正，不触发即时判题。"""
    ensure_state(db, employee_code, question_id)
    db.execute(
        """UPDATE question_state SET
           is_in_wrong_pool=1, mastery_level=1, same_day_reinforce_streak=0,
           last_simulation_wrong_at=?, dirty_since_export=1
           WHERE employee_code=? AND question_id=?""",
        (when, employee_code, question_id))


def wrong_pool(db, employee_code: str) -> list[dict]:
    return db.query(
        """SELECT qs.*, q.stem, q.question_type, q.category
           FROM question_state qs JOIN question q ON q.question_id = qs.question_id
           WHERE qs.employee_code=? AND qs.is_in_wrong_pool=1 AND q.is_active=1
           ORDER BY qs.last_attempt_at DESC""",
        (employee_code,))


def due_reviews(db, employee_code: str, today: str) -> list[dict]:
    """到期（含过期）复习题。"""
    return db.query(
        """SELECT qs.*, q.stem, q.question_type FROM question_state qs
           JOIN question q ON q.question_id = qs.question_id
           WHERE qs.employee_code=? AND qs.next_review_stage != 'none'
             AND qs.next_review_date IS NOT NULL AND qs.next_review_date <= ?
             AND q.is_active=1
           ORDER BY qs.next_review_date""",
        (employee_code, today))


def weak_questions(db, employee_code: str, limit: int,
                   exclude_ids: set[str] | None = None) -> list[dict]:
    """弱项题：按错误率排序（最近高错优先），用于复习日补强（PRD 8.3-5）。"""
    rows = db.query(
        """SELECT q.*, COALESCE(qs.total_wrong,0) AS wrongs,
                  COALESCE(qs.total_attempts,0) AS attempts
           FROM question q
           LEFT JOIN question_state qs
             ON qs.question_id=q.question_id AND qs.employee_code=?
           WHERE q.is_active=1
           ORDER BY CASE WHEN COALESCE(qs.total_attempts,0)=0 THEN 0
                         ELSE CAST(qs.total_wrong AS REAL)/qs.total_attempts END DESC,
                    qs.total_wrong DESC, RANDOM()
           LIMIT ?""",
        (employee_code, limit * 3))
    out = []
    for r in rows:
        if exclude_ids and r["question_id"] in exclude_ids:
            continue
        out.append(r)
        if len(out) >= limit:
            break
    return out
