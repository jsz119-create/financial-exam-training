# -*- coding: utf-8 -*-
"""员工档案服务：首次设置、本机档案锁定与重置（PRD 3/6.1）。"""

from __future__ import annotations

from app.common.errors import ValidationError
from app.common.utils import device_id, new_id, now_str


def get_profile(db) -> dict | None:
    return db.query_one("SELECT * FROM employee_profile ORDER BY created_at LIMIT 1")


def create_profile(db, employee_code: str, employee_name: str, company_name: str,
                   training_start_date: str = "", exam_date: str = "") -> dict:
    if get_profile(db):
        raise ValidationError("本机档案已存在。如需修改，请使用“重置本机档案”后重新初始化。")
    if not employee_code.strip() or not employee_name.strip():
        raise ValidationError("员工编号和姓名不能为空。")
    db.execute(
        """INSERT INTO employee_profile
           (id, employee_code, employee_name, company_name, device_id,
            training_start_date, exam_date, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (new_id(), employee_code.strip(), employee_name.strip(), company_name.strip(),
         device_id(), training_start_date, exam_date, now_str(), now_str()))
    # 训练开始日/考试日以 training_plan.json 为准；员工端首次设置可确认/回填
    if training_start_date:
        db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('training_start_date', ?)",
                   (training_start_date,))
    if exam_date:
        db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('exam_date', ?)",
                   (exam_date,))
    return get_profile(db)


def reset_profile(db) -> None:
    """重置本机档案：清空全部本地数据后重新初始化。"""
    for table in ("employee_profile", "question_bank_version", "simulation_config",
                  "question", "question_state", "daily_task", "task_item",
                  "study_session", "answer_attempt", "simulation_answer",
                  "achievement_progress", "export_package", "runtime_flag"):
        db.execute(f"DELETE FROM {table}")
