# -*- coding: utf-8 -*-
"""任务状态机与单题状态（PRD 9）。"""

from __future__ import annotations

from app.common.enums import TaskStatus

# 今日任务状态机可转移关系
TASK_TRANSITIONS = {
    TaskStatus.NOT_STARTED: {TaskStatus.IN_PROGRESS},
    TaskStatus.IN_PROGRESS: {TaskStatus.PAUSED, TaskStatus.COMPLETED, TaskStatus.OVERDUE, TaskStatus.QUALIFIED},
    TaskStatus.PAUSED: {TaskStatus.IN_PROGRESS, TaskStatus.OVERDUE},
    TaskStatus.COMPLETED: {TaskStatus.QUALIFIED, TaskStatus.OVERDUE, TaskStatus.EXPORTED},
    TaskStatus.QUALIFIED: {TaskStatus.EXPORTED},
    TaskStatus.OVERDUE: {TaskStatus.IN_PROGRESS},
    TaskStatus.EXPORTED: set(),
}


def can_transition(current: str, target: str) -> bool:
    try:
        cur = TaskStatus(current)
        tgt = TaskStatus(target)
    except ValueError:
        return False
    return tgt in TASK_TRANSITIONS.get(cur, set())


# 单题训练状态（PRD 9.2，由 question_state 字段组合推导，不单独建表）
QUESTION_STATES = [
    "unseen", "answered_correct", "answered_wrong",
    "reinforce_pending", "reinforce_in_progress", "reinforce_cleared",
    "review_due", "review_failed", "mastered",
]

# 掌握等级（PRD 10.3）
MASTERY_LABELS = {
    0: "从未作答",
    1: "已出现且答错",
    2: "当天强化通过",
    3: "D+1 通过",
    4: "D+3 通过",
    5: "D+7 通过",
    6: "D+14 通过（稳定掌握）",
}

REVIEW_STAGE_MASTERY = {"D1": 3, "D3": 4, "D7": 5, "D14": 6}
