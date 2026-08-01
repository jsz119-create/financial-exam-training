# -*- coding: utf-8 -*-
"""题库导入测试：T02、T03、T23。"""

import unittest

from app.common.errors import QuestionBankError
from app.repositories.db import open_employee_db
from app.services.legacy_convert_service import convert_legacy_bank
from app.services.question_bank_service import (
    active_questions, build_bank_pkg, import_bank_to_db, load_bank_pkg,
    read_standard_bank,
)
from app.tests.helpers import make_employee_db, sample_questions, tmpdir, write_bank_xlsx

from openpyxl import Workbook


class TestBankImport(unittest.TestCase):
    def test_t02_import_standard_bank(self):
        tmp = tmpdir()
        db = open_employee_db(tmp / "e.db")
        path = write_bank_xlsx(tmp / "bank.xlsx", sample_questions())
        qs, report = read_standard_bank(path)
        self.assertTrue(report.ok, report.to_text())
        info = import_bank_to_db(db, qs, "测试题库", "bank.xlsx", "v1")
        self.assertEqual(info["total_questions"], 12)
        self.assertEqual(info["single_count"], 6)
        self.assertEqual(info["multi_count"], 3)
        self.assertEqual(info["judge_count"], 3)
        # 答案规范化
        judge = db.query_one("SELECT * FROM question WHERE question_type='judge' LIMIT 1")
        self.assertEqual(judge["correct_answer_norm"], "True")
        multi = db.query_one("SELECT * FROM question WHERE question_type='multi' LIMIT 1")
        self.assertEqual(multi["correct_answer_norm"], "AB")
        db.close()

    def test_t03_invalid_bank_rejected(self):
        tmp = tmpdir()
        # 缺 stem
        bad = sample_questions()
        bad[0]["stem"] = ""
        path = write_bank_xlsx(tmp / "bad.xlsx", bad)
        qs, report = read_standard_bank(path)
        self.assertFalse(report.ok)
        self.assertTrue(any(i.field_name == "stem" for i in report.issues))
        # 判断题答案非法
        bad2 = sample_questions()
        bad2[-1]["correct_answer"] = "也许"
        path2 = write_bank_xlsx(tmp / "bad2.xlsx", bad2)
        _, report2 = read_standard_bank(path2)
        self.assertTrue(any("判断题" in i.reason for i in report2.issues))
        # 多选 answer_count 不一致
        bad3 = sample_questions()
        bad3[6]["answer_count"] = "5"
        path3 = write_bank_xlsx(tmp / "bad3.xlsx", bad3)
        _, report3 = read_standard_bank(path3)
        self.assertTrue(any(i.field_name == "answer_count" for i in report3.issues))

    def test_missing_columns_fails(self):
        tmp = tmpdir()
        wb = Workbook()
        ws = wb.active
        ws.title = "题库"
        ws.append(["question_id", "stem"])  # 缺 correct_answer / question_type / is_active
        ws.append(["Q1", "题干"])
        path = tmp / "missing.xlsx"
        wb.save(path)
        with self.assertRaises(QuestionBankError):
            read_standard_bank(path)

    def test_bank_pkg_roundtrip(self):
        tmp = tmpdir()
        db = make_employee_db(tmp)
        pkg = build_bank_pkg(db, tmp / "question_bank.pkg")
        db2 = open_employee_db(tmp / "e2.db")
        meta = load_bank_pkg(pkg, db2)
        self.assertEqual(meta["total_questions"], 12)
        self.assertEqual(len(active_questions(db2)), 12)
        db.close()
        db2.close()

    def test_t23_legacy_convert(self):
        tmp = tmpdir()
        wb = Workbook()
        ws = wb.active
        ws.title = "Sheet1"
        ws.append(["序号", "题型", "关键字", "答案", "几个选项", "备注", "记忆方法", "类别"])
        ws.append([1, "单选", "销售费用", "A", "", "代垫运费不算", "口诀", "会计核算"])
        ws.append([2, "多选", "债务融资", "ABD", "3", "", "", "融资"])
        path = tmp / "legacy.xlsx"
        wb.save(path)
        out = tmp / "converted.xlsx"
        stats = convert_legacy_bank(path, out)
        self.assertEqual(stats["rows"], 2)
        self.assertEqual(stats["single"], 1)
        self.assertEqual(stats["multi"], 1)
        # 转换产物带待复核标记；因缺少选项，校验会拦截——必须由人工补齐后才能导入
        qs, report = read_standard_bank(out)
        self.assertEqual(len(qs), 0)
        self.assertTrue(any(i.field_name.startswith("option_") for i in report.issues))
        from openpyxl import load_workbook
        wb2 = load_workbook(out)
        rows = list(wb2["题库"].iter_rows(values_only=True))
        self.assertEqual(len(rows), 3)  # 表头 + 2 条待复核题目
        self.assertIn("待复核", rows[1][5])  # stem 列
        wb2.close()


if __name__ == "__main__":
    unittest.main()
