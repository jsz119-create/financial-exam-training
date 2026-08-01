# -*- coding: utf-8 -*-
"""枚举定义：与 PRD 第 7、9 章字段取值保持一致。"""

from enum import Enum


class QuestionType(str, Enum):
    SINGLE = "single"
    MULTI = "multi"
    JUDGE = "judge"


QUESTION_TYPE_LABELS = {"single": "单选题", "multi": "多选题", "judge": "判断题"}


class TaskStatus(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    PAUSED = "paused"
    COMPLETED = "completed"      # 必做题做完但可能错题未清零（未达标）
    QUALIFIED = "qualified"      # 当日达标
    OVERDUE = "overdue"
    EXPORTED = "exported"


TASK_STATUS_LABELS = {
    "not_started": "未开始",
    "in_progress": "进行中",
    "paused": "已暂停",
    "completed": "未达标",
    "qualified": "已达标",
    "overdue": "已逾期",
    "exported": "已导出",
    "not_submitted": "未提交",
    "not_completed": "未完成",
}


class TaskItemType(str, Enum):
    OVERDUE = "overdue"
    REVIEW = "review"
    FULL_BANK = "full_bank"
    MIXED = "mixed"
    SIMULATION = "simulation"
    REINFORCE = "reinforce"


class TaskItemStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED_PENDING_REINFORCE = "failed_pending_reinforce"


class SessionType(str, Enum):
    FULL_BANK = "full_bank"
    REVIEW = "review"
    REINFORCE = "reinforce"
    SIMULATION = "simulation"
    FREE = "free"


class SessionStatus(str, Enum):
    IN_PROGRESS = "in_progress"
    PAUSED = "paused"
    SUBMITTED = "submitted"
    SCORED = "scored"


class AttemptMode(str, Enum):
    DAILY = "daily"
    REVIEW = "review"
    REINFORCE = "reinforce"
    SIMULATION = "simulation"
    FREE = "free"


class SimulationPhase(str, Enum):
    PRE = "pre"
    FORMAL = "formal"
    SPRINT = "sprint"


PHASE_LABELS = {"pre": "预模拟", "formal": "正式模拟", "sprint": "冲刺模拟"}


class SnapshotStatus(str, Enum):
    NOT_SUBMITTED = "not_submitted"
    NOT_COMPLETED = "not_completed"
    COMPLETED = "completed"
    QUALIFIED = "qualified"


class ReadinessLevel(str, Enum):
    NOT_READY = "not_ready"
    STABILIZING = "stabilizing"
    READY = "ready"


READINESS_LABELS = {"not_ready": "未就绪", "stabilizing": "稳定中", "ready": "考试就绪"}


class RiskFlag(str, Enum):
    NONE = "none"
    MEDIUM = "medium"
    HIGH = "high"


RISK_LABELS = {"none": "正常", "medium": "中风险", "high": "高风险"}


# 成就编码（PRD 5.1：只作激励，不喧宾夺主）
ACHIEVEMENTS = {
    "first_full_score": "首次满分",
    "stable_full_score": "稳定满分（连续5次模拟满分）",
    "exam_ready": "考试就绪",
    "first_clear_all_wrong": "首次清零全部错题",
    "seven_day_streak": "连续 7 天达标",
}
