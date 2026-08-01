# -*- coding: utf-8 -*-
"""VirtualQuestionBank 标准虚拟题库表（PRD 13）。

本系统唯一正式题库结构。旧《题目整理.xlsx》只作为迁移来源，
任何题库 Excel 导入后都必须先转换成本虚拟表，再写入 SQLite question 表。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

# 虚拟表字段定义（顺序即标准 Excel 模板列顺序）
VIRTUAL_BANK_FIELDS = [
    "question_id", "question_type", "category", "knowledge_point", "difficulty",
    "stem", "stem_keywords",
    "option_a", "option_b", "option_c", "option_d", "option_e", "option_f",
    "correct_answer", "answer_count", "explanation", "mnemonic",
    "source", "tags", "is_active", "version_note",
]

# 必填字段（标准模板中用醒目颜色标出）
REQUIRED_FIELDS = ["question_id", "question_type", "stem", "correct_answer", "is_active"]

# 单选/多选必填选项
CHOICE_REQUIRED_OPTIONS = ["option_a", "option_b", "option_c", "option_d"]

VALID_TYPES = {"single", "multi", "judge"}
VALID_DIFFICULTY = {"1", "2", "3", ""}
OPTION_LETTERS = ["A", "B", "C", "D", "E", "F"]


@dataclass
class VirtualQuestion:
    question_id: str = ""
    question_type: str = ""
    category: str = ""
    knowledge_point: str = ""
    difficulty: str = ""
    stem: str = ""
    stem_keywords: str = ""
    option_a: Optional[str] = None
    option_b: Optional[str] = None
    option_c: Optional[str] = None
    option_d: Optional[str] = None
    option_e: Optional[str] = None
    option_f: Optional[str] = None
    correct_answer: str = ""          # 规范化后：A / ACD / True / False
    answer_count: Optional[int] = None
    explanation: str = ""
    mnemonic: str = ""
    source: str = ""
    tags: str = ""
    is_active: int = 1
    version_note: str = ""
    source_row_no: int = 0            # Excel 原始行号
    source_sheet: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def options(self) -> list[tuple[str, str]]:
        out = []
        for letter, key in zip(OPTION_LETTERS, ["option_a", "option_b", "option_c", "option_d", "option_e", "option_f"]):
            val = getattr(self, key)
            if val not in (None, ""):
                out.append((letter, str(val)))
        return out


@dataclass
class BankCheckIssue:
    row_no: int
    question_id: str
    field_name: str
    reason: str


@dataclass
class BankCheckReport:
    total_rows: int = 0
    valid_rows: int = 0
    issues: list[BankCheckIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues

    def to_text(self) -> str:
        lines = [f"题库检查报告：共 {self.total_rows} 行，有效 {self.valid_rows} 行，问题 {len(self.issues)} 条。"]
        for it in self.issues:
            lines.append(f"  第 {it.row_no} 行（题号 {it.question_id or '-'}）字段 [{it.field_name}]：{it.reason}")
        return "\n".join(lines)
