# -*- coding: utf-8 -*-
"""旧题库转换工具（PRD 13.4）：

把旧《题目整理.xlsx》（题型/关键字/答案/备注/记忆方法/类别 结构）
转换为【待人工复核】的标准虚拟题库表 Excel。
转换结果不是正式题库，必须人工补齐题干和选项后再导入。
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from app.common.errors import QuestionBankError
from app.common.utils import normalize_answer
from app.domain.virtual_bank import REQUIRED_FIELDS, VIRTUAL_BANK_FIELDS

_TYPE_MAP = {"单选": "single", "多选": "multi", "判断": "judge",
             "single": "single", "multi": "multi", "judge": "judge"}

# 旧表常见列名 → 虚拟字段
_COLUMN_ALIASES = {
    "序号": None, "题型": "question_type", "关键字": "stem_keywords",
    "关键词": "stem_keywords", "答案": "correct_answer", "几个选项": "answer_count",
    "选项数": "answer_count", "备注": "explanation", "记忆方法": "mnemonic",
    "类别": "category", "分类": "category",
}

REVIEW_FILL = PatternFill("solid", fgColor="FFF2CC")  # 待复核标记色


def convert_legacy_bank(legacy_xlsx: str | Path, out_xlsx: str | Path) -> dict:
    """转换旧题库，返回统计信息。输出为标准虚拟表结构 + 复核标记。"""
    path = Path(legacy_xlsx)
    if not path.exists():
        raise QuestionBankError(f"旧题库文件不存在：{path}")
    wb = load_workbook(path, read_only=True, data_only=True)
    stats = {"sheets": 0, "rows": 0, "single": 0, "multi": 0, "judge": 0}

    out_rows: list[dict] = []
    seq = {"single": 0, "multi": 0, "judge": 0}
    for sheet in wb.sheetnames:
        ws = wb[sheet]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header = [str(c).strip() if c is not None else "" for c in rows[0]]
        col_map = {}
        for i, name in enumerate(header):
            if name in _COLUMN_ALIASES and _COLUMN_ALIASES[name]:
                col_map[i] = _COLUMN_ALIASES[name]
        if not col_map:
            continue
        stats["sheets"] += 1
        for row in rows[1:]:
            if row is None or all(c is None or str(c).strip() == "" for c in row):
                continue
            rec = {f: "" for f in VIRTUAL_BANK_FIELDS}
            for i, target in col_map.items():
                if i < len(row) and row[i] is not None:
                    rec[target] = str(row[i]).strip()
            qtype = _TYPE_MAP.get(rec["question_type"], "")
            if not qtype:
                continue  # 无法识别题型的行跳过，由人工补录
            stats["rows"] += 1
            stats[qtype] += 1
            seq[qtype] += 1
            prefix = {"single": "S", "multi": "M", "judge": "J"}[qtype]
            rec["question_id"] = f"{prefix}{seq[qtype]:06d}"
            rec["question_type"] = qtype
            kw = rec.get("stem_keywords", "")
            rec["stem"] = f"【待复核】关于「{kw}」的正确说法是？" if kw else "【待复核】请补充完整题干"
            if qtype == "judge":
                rec["correct_answer"] = normalize_answer("judge", rec["correct_answer"]) or "True"
            else:
                rec["correct_answer"] = normalize_answer(qtype, rec["correct_answer"])
                if qtype == "multi" and rec.get("answer_count"):
                    try:
                        rec["answer_count"] = int(float(rec["answer_count"]))
                    except ValueError:
                        rec["answer_count"] = ""
            rec["is_active"] = "1"
            rec["source"] = f"历史题库/{sheet}"
            rec["tags"] = rec.get("category", "")
            rec["version_note"] = "旧题库自动转换，待人工复核补齐题干与选项"
            out_rows.append(rec)
    wb.close()

    if not out_rows:
        raise QuestionBankError("未能从旧题库识别任何题目，请检查表头是否为：题型/关键字/答案/备注/记忆方法/类别。")

    out = Path(out_xlsx)
    owb = Workbook()
    ws = owb.active
    ws.title = "题库"
    ws.append(VIRTUAL_BANK_FIELDS)
    for col in range(1, len(VIRTUAL_BANK_FIELDS) + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True)
        if VIRTUAL_BANK_FIELDS[col - 1] in REQUIRED_FIELDS:
            cell.fill = PatternFill("solid", fgColor="FFC7CE")
    for rec in out_rows:
        ws.append([rec.get(f, "") for f in VIRTUAL_BANK_FIELDS])
    # 整行标记待复核
    for r in range(2, len(out_rows) + 2):
        for c in range(1, len(VIRTUAL_BANK_FIELDS) + 1):
            ws.cell(row=r, column=c).fill = REVIEW_FILL
    note = owb.create_sheet("复核说明")
    note.append(["本表由旧题库自动转换生成，仅供人工复核，不能直接作为正式题库导入。"])
    note.append(["必须人工完成：1) 补齐完整题干 stem；2) 单选/多选补齐 option_a~option_d；"])
    note.append(["3) 核对 correct_answer；4) 确认无误后删除题干中的【待复核】标记。"])
    owb.save(out)
    stats["out"] = str(out)
    return stats
