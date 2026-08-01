# -*- coding: utf-8 -*-
"""模板生成器（PRD 13.5 / 21）：

生成三个标准模板：
1. 标准题库模板.xlsx（题库 / 填写说明 / 示例题目，必填字段醒目颜色 + 下拉限制）
2. 人员名单模板.xlsx
3. 日报模板.xlsx（日报输出的空样板）

用法：python -m app.reports.make_templates <输出目录>
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from app.domain.virtual_bank import REQUIRED_FIELDS, VIRTUAL_BANK_FIELDS

REQUIRED_FILL = PatternFill("solid", fgColor="FFC7CE")   # 必填：醒目红
OPTIONAL_FILL = PatternFill("solid", fgColor="DDEBF7")   # 选填：淡蓝
HEADER_FONT = Font(bold=True)

FIELD_GUIDE = [
    ("question_id", "是", "全局唯一题号，如 Q000001。留空则导入时自动生成。"),
    ("question_type", "是", "single=单选，multi=多选，judge=判断。下拉选择。"),
    ("category", "否", "一级分类，如：会计核算、税务、融资、集团制度、集团战略。"),
    ("knowledge_point", "否", "知识点，如：固定资产折旧。用于薄弱项分析。"),
    ("difficulty", "否", "1 简单 / 2 普通 / 3 易错。下拉选择。"),
    ("stem", "是", "完整题干，不能为空。"),
    ("stem_keywords", "否", "关键词，多个用分号分隔。"),
    ("option_a", "条件必填", "单选/多选必填。判断题留空。"),
    ("option_b", "条件必填", "单选/多选必填。"),
    ("option_c", "条件必填", "单选/多选必填。"),
    ("option_d", "条件必填", "单选/多选必填。"),
    ("option_e", "否", "超过 4 个选项时使用。"),
    ("option_f", "否", "超过 5 个选项时使用。"),
    ("correct_answer", "是", "单选填一个字母（A）；多选填多个字母升序（ACD）；判断填 对 或 错。"),
    ("answer_count", "条件必填", "多选题必填：答案字母个数，如 ACD 填 3。"),
    ("explanation", "否", "解析或排除项说明。"),
    ("mnemonic", "否", "记忆方法。"),
    ("source", "否", "来源：历史题库 / 集团制度 / 人工补充等。"),
    ("tags", "否", "标签，多个用分号分隔。"),
    ("is_active", "是", "1 启用 / 0 停用。下拉选择。"),
    ("version_note", "否", "版本备注，如：2026-08-01 首版导入。"),
]

EXAMPLES = [
    {"question_id": "Q000001", "question_type": "single", "category": "会计核算",
     "knowledge_point": "期间费用", "difficulty": "2",
     "stem": "下列各项中，应计入销售费用的是？",
     "option_a": "预计产品质量保证损失", "option_b": "为购货方代垫的运费",
     "option_c": "行政管理部门固定资产折旧", "option_d": "生产车间设备维修费",
     "correct_answer": "A", "answer_count": "",
     "explanation": "代垫运费计入应收账款；行政折旧计入管理费用；车间维修计入制造费用。",
     "mnemonic": "代垫不是费用，质量保证才是费用。", "source": "示例",
     "tags": "易错;记账科目", "is_active": "1", "version_note": "示例"},
    {"question_id": "Q000002", "question_type": "single", "category": "税务",
     "knowledge_point": "增值税", "difficulty": "1",
     "stem": "增值税一般纳税人销售货物适用的基本税率是？",
     "option_a": "13%", "option_b": "9%", "option_c": "6%", "option_d": "3%",
     "correct_answer": "A", "answer_count": "", "explanation": "销售货物基本税率 13%。",
     "mnemonic": "货 13、运 9、服 6。", "source": "示例", "tags": "税率",
     "is_active": "1", "version_note": "示例"},
    {"question_id": "Q000003", "question_type": "multi", "category": "会计核算",
     "knowledge_point": "销售费用", "difficulty": "3",
     "stem": "下列各项中，应计入销售费用的有？",
     "option_a": "预计产品质量保证损失", "option_b": "为购货方代垫运费",
     "option_c": "随同商品出售不单独计价的包装物成本", "option_d": "专设销售机构固定资产折旧费",
     "correct_answer": "ACD", "answer_count": "3",
     "explanation": "代垫运费计入应收账款，不计入销售费用。",
     "mnemonic": "代垫不是费用。", "source": "示例", "tags": "易错;高频",
     "is_active": "1", "version_note": "示例"},
    {"question_id": "Q000004", "question_type": "multi", "category": "融资",
     "knowledge_point": "融资方式", "difficulty": "2",
     "stem": "下列属于债务性融资方式的有？",
     "option_a": "银行借款", "option_b": "发行公司债券", "option_c": "发行股票",
     "option_d": "融资租赁",
     "correct_answer": "ABD", "answer_count": "3",
     "explanation": "发行股票属于权益性融资。",
     "mnemonic": "股票是权益，其余是债。", "source": "示例", "tags": "融资分类",
     "is_active": "1", "version_note": "示例"},
    {"question_id": "Q000005", "question_type": "judge", "category": "集团制度",
     "knowledge_point": "费用报销", "difficulty": "1",
     "stem": "员工差旅费报销须在出差结束后 30 日内提交。",
     "correct_answer": "对", "answer_count": "", "explanation": "按集团费用管理办法执行。",
     "mnemonic": "", "source": "示例", "tags": "制度时限", "is_active": "1",
     "version_note": "示例"},
    {"question_id": "Q000006", "question_type": "judge", "category": "税务",
     "knowledge_point": "发票管理", "difficulty": "2",
     "stem": "增值税专用发票的抵扣联可以自行复印后作为记账凭证附件。",
     "correct_answer": "错", "answer_count": "", "explanation": "抵扣联须妥善保管，不得以复印件替代。",
     "mnemonic": "", "source": "示例", "tags": "发票", "is_active": "1",
     "version_note": "示例"},
]


def make_bank_template(out_dir: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "题库"
    ws.append(VIRTUAL_BANK_FIELDS)
    for col, name in enumerate(VIRTUAL_BANK_FIELDS, start=1):
        cell = ws.cell(row=1, column=col)
        cell.font = HEADER_FONT
        cell.fill = REQUIRED_FILL if name in REQUIRED_FIELDS else OPTIONAL_FILL
        ws.column_dimensions[cell.column_letter].width = max(14, len(name) + 4)
    # 填写说明
    guide = wb.create_sheet("填写说明")
    guide.append(["字段", "是否必填", "填写说明"])
    for c in range(1, 4):
        guide.cell(row=1, column=c).font = HEADER_FONT
    for row in FIELD_GUIDE:
        guide.append(list(row))
    guide.append([])
    guide.append(["注意：红色表头为必填字段；本表是唯一正式题库结构，旧《题目整理.xlsx》只作迁移来源。"])
    guide.column_dimensions["A"].width = 18
    guide.column_dimensions["B"].width = 10
    guide.column_dimensions["C"].width = 80
    # 示例题目
    demo = wb.create_sheet("示例题目")
    demo.append(VIRTUAL_BANK_FIELDS)
    for c in range(1, len(VIRTUAL_BANK_FIELDS) + 1):
        demo.cell(row=1, column=c).font = HEADER_FONT
    for ex in EXAMPLES:
        demo.append([ex.get(f, "") for f in VIRTUAL_BANK_FIELDS])
    demo.append([])
    demo.append(["说明：示例仅供参考，正式导入请使用“题库”工作表填写。"])
    # 下拉限制
    dv_type = DataValidation(type="list", formula1='"single,multi,judge"', allow_blank=False)
    dv_diff = DataValidation(type="list", formula1='"1,2,3"', allow_blank=True)
    dv_active = DataValidation(type="list", formula1='"0,1"', allow_blank=False)
    type_col = VIRTUAL_BANK_FIELDS.index("question_type") + 1
    diff_col = VIRTUAL_BANK_FIELDS.index("difficulty") + 1
    active_col = VIRTUAL_BANK_FIELDS.index("is_active") + 1
    for dv, col in ((dv_type, type_col), (dv_diff, diff_col), (dv_active, active_col)):
        letter = ws.cell(row=1, column=col).column_letter
        dv.add(f"{letter}2:{letter}10000")
        ws.add_data_validation(dv)
    path = out_dir / "标准题库模板.xlsx"
    wb.save(path)
    return path


def make_roster_template(out_dir: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "人员名单"
    headers = ["员工编号", "姓名", "单位", "是否应参加", "备注"]
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        ws.cell(row=1, column=c).font = HEADER_FONT
        ws.cell(row=1, column=c).fill = REQUIRED_FILL if c <= 2 else OPTIONAL_FILL
    ws.append(["001", "张三", "示例子公司", "是", ""])
    dv = DataValidation(type="list", formula1='"是,否"', allow_blank=True)
    dv.add("D2:D10000")
    ws.add_data_validation(dv)
    for col, w in zip("ABCDE", (12, 12, 24, 12, 30)):
        ws.column_dimensions[col].width = w
    path = out_dir / "人员名单模板.xlsx"
    wb.save(path)
    return path


def make_report_template(out_dir: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "日报总览"
    ws.append(["财务条线考试训练日报", "（日期）"])
    ws["A1"].font = Font(bold=True, size=14)
    for label in ("应收人数", "实收人数", "未提交人数", "未达标人数", "连续满分人数"):
        ws.append([label, ""])
    ws2 = wb.create_sheet("人员明细")
    headers = ["员工编号", "姓名", "单位", "是否提交", "今日状态", "逾期题数",
               "当前错题", "最近模拟成绩", "连续满分次数", "自由训练题量",
               "自由训练正确率", "就绪等级", "风险等级", "风险原因"]
    ws2.append(headers)
    for c in range(1, len(headers) + 1):
        ws2.cell(row=1, column=c).font = HEADER_FONT
    path = out_dir / "日报模板.xlsx"
    wb.save(path)
    return path


def main(out_dir: str = "templates") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = [make_bank_template(out), make_roster_template(out), make_report_template(out)]
    for p in paths:
        print(f"已生成：{p}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "templates")
