# -*- coding: utf-8 -*-
"""测试辅助：构建样例题库 Excel、员工库、汇总库。"""

from __future__ import annotations

import tempfile
from pathlib import Path

from openpyxl import Workbook

from app.domain.virtual_bank import VIRTUAL_BANK_FIELDS
from app.repositories.db import open_admin_db, open_employee_db
from app.services import employee_service, training_plan_service
from app.services.question_bank_service import import_bank_to_db, read_standard_bank

EMP = "001"


def sample_questions(n_single=6, n_multi=3, n_judge=3):
    """生成样例虚拟题（默认 12 题）。"""
    qs = []
    for i in range(1, n_single + 1):
        qs.append({
            "question_id": f"S{i:04d}", "question_type": "single", "category": "会计核算",
            "knowledge_point": f"知识点{i}", "difficulty": "2",
            "stem": f"单选题题干 {i}：正确选项是 A。",
            "option_a": "正确项", "option_b": "干扰项1", "option_c": "干扰项2", "option_d": "干扰项3",
            "correct_answer": "A", "answer_count": "", "explanation": f"解析{i}",
            "mnemonic": f"记忆{i}", "source": "测试", "tags": "测试",
            "is_active": "1", "version_note": "测试",
        })
    for i in range(1, n_multi + 1):
        qs.append({
            "question_id": f"M{i:04d}", "question_type": "multi", "category": "税务",
            "knowledge_point": "", "difficulty": "3",
            "stem": f"多选题题干 {i}：正确选项是 AB。",
            "option_a": "正确项1", "option_b": "正确项2", "option_c": "干扰项1", "option_d": "干扰项2",
            "correct_answer": "AB", "answer_count": "2", "explanation": "",
            "mnemonic": "", "source": "测试", "tags": "", "is_active": "1", "version_note": "",
        })
    for i in range(1, n_judge + 1):
        qs.append({
            "question_id": f"J{i:04d}", "question_type": "judge", "category": "集团制度",
            "knowledge_point": "", "difficulty": "1",
            "stem": f"判断题题干 {i}。",
            "option_a": "", "option_b": "", "option_c": "", "option_d": "",
            "correct_answer": "对", "answer_count": "", "explanation": "",
            "mnemonic": "", "source": "测试", "tags": "", "is_active": "1", "version_note": "",
        })
    return qs


def write_bank_xlsx(path: Path, questions: list[dict]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "题库"
    ws.append(VIRTUAL_BANK_FIELDS)
    for q in questions:
        ws.append([q.get(f, "") for f in VIRTUAL_BANK_FIELDS])
    wb.save(path)
    return path


def make_employee_db(tmp: Path, questions=None, start_date="2026-08-01",
                     exam_date="2026-09-15", with_plan=True):
    """创建员工端库：导入样例题库 + 建档 + 训练配置。"""
    db = open_employee_db(tmp / "employee.db")
    questions = questions if questions is not None else sample_questions()
    bank_path = write_bank_xlsx(tmp / "bank.xlsx", questions)
    qs, report = read_standard_bank(bank_path)
    assert report.ok, report.to_text()
    import_bank_to_db(db, qs, "测试题库", "bank.xlsx", "v2026.1")
    employee_service.create_profile(db, EMP, "张三", "测试单位", start_date, exam_date)
    if with_plan:
        plan = training_plan_service.DEFAULT_PLAN.copy()
        plan = {"config_version": "1", "training_start_date": start_date,
                "exam_date": exam_date,
                "phases": {p: {"question_scope": "full_bank", "custom_question_count": None,
                               "time_limit_minutes": 30, "auto_submit_when_timeout": 1}
                           for p in ("pre", "formal", "sprint")}}
        training_plan_service.apply_plan_to_db(db, plan)
    return db


def make_admin_db(tmp: Path):
    return open_admin_db(tmp / "admin.db")


def tmpdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="exam_test_"))
