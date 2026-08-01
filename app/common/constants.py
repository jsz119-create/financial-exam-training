# -*- coding: utf-8 -*-
"""全局常量。本系统所有题量、时长均从题库/配置动态读取，此处只放与题库无关的固定常量。"""

APP_VERSION = "1.0.0"
EMPLOYEE_APP_NAME = "财务考试训练器"
ADMIN_APP_NAME = "财务考试汇总器"

# 导出包格式
STUDY_PACKAGE_EXT = ".study"
STUDY_MANIFEST = "manifest.json"
STUDY_DAILY_TASK = "daily_task.json"
STUDY_QUESTION_STATE_DELTA = "question_state_delta.json"
STUDY_ANSWER_ATTEMPT_DELTA = "answer_attempt_delta.json"
STUDY_SIMULATION_SUMMARY = "simulation_summary.json"
STUDY_FREE_TRAINING_SUMMARY = "free_training_summary.json"
STUDY_CHECKSUM = "checksum.sha256"

# 题库包格式
QUESTION_BANK_PKG = "question_bank.pkg"
TRAINING_PLAN_FILE = "training_plan.json"

# 错题强化：当天必须连续答对的次数（PRD 核心规则，不可删除）
SAME_DAY_REINFORCE_TARGET = 3

# 跨日复习节点（天数偏移）
REVIEW_STAGES = ["D1", "D3", "D7", "D14"]
REVIEW_STAGE_OFFSETS = {"D1": 1, "D3": 3, "D7": 7, "D14": 14}

# 复习日保底训练强度：复习题不足时补充弱项题到全题库题量的 40%（PRD 8.4）
REVIEW_DAY_MIN_RATIO = 0.40

# 考试就绪（PRD 1.3）：连续全题库正式模拟满分次数
READINESS_FULL_SCORE_STREAK = 5
READINESS_RECENT_WRONG_DAYS = 7
SIMULATION_HISTORY_KEEP = 10

# 建议时长计算器参考参数（秒/题），仅供管理员参考，不得自动套用（PRD 11.3）
SUGGESTED_SECONDS_PER_TYPE = {"judge": 30, "single": 45, "multi": 75}
