# -*- coding: utf-8 -*-
"""导出/汇总导入/日报测试：T13-T17、T20。"""

import json
import unittest
import zipfile
from pathlib import Path

from openpyxl import Workbook

from app.common.utils import today_str
from app.services import export_service, import_service, report_service, roster_service
from app.services import session_service, task_service
from app.services.export_service import parse_study_package
from app.services.question_bank_service import import_bank_to_db, read_standard_bank
from app.services.summary_service import dashboard, people_table
from app.tests.helpers import EMP, make_admin_db, make_employee_db, sample_questions, tmpdir, write_bank_xlsx


def write_roster(path: Path, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(["员工编号", "姓名", "单位", "是否应参加", "备注"])
    for r in rows:
        ws.append(list(r))
    wb.save(path)


class TestExportImport(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.edb = make_employee_db(self.tmp / "emp")
        self.adb = make_admin_db(self.tmp / "adm")
        # 汇总端导入名单 + 同一题库版本
        write_roster(self.tmp / "roster.xlsx",
                     [(EMP, "张三", "测试单位", "是", ""), ("002", "李四", "测试单位", "是", "")])
        roster_service.import_roster(self.adb, self.tmp / "roster.xlsx")
        bank = write_bank_xlsx(self.tmp / "bank2.xlsx", sample_questions())
        qs, _ = read_standard_bank(bank)
        import_bank_to_db(self.adb, qs, "测试题库", "bank2.xlsx", "v2026.1")

    def tearDown(self):
        self.edb.close()
        self.adb.close()

    def _do_some_training(self):
        task = task_service.generate_daily_task(self.edb, EMP, today_str())
        session = session_service.start_task_session(self.edb, EMP, task["task_id"])
        item = task_service.next_pending_item(self.edb, task["task_id"])
        q = self.edb.query_one("SELECT * FROM question WHERE question_id=?", (item["question_id"],))
        session_service.submit_task_answer(self.edb, session["session_id"], item["item_id"],
                                           q["correct_answer_norm"])
        return task

    def test_t13_export_unqualified_marked(self):
        self._do_some_training()  # 只答 1 题 → 未达标
        out = export_service.export_study_package(self.edb, EMP, self.tmp / "exports")
        self.assertTrue(out.name.endswith(".study"))
        self.assertTrue(out.name.startswith(f"{EMP}_张三_"))
        payload = parse_study_package(out)
        self.assertEqual(payload["manifest"]["task_status"], "not_completed")
        self.assertEqual(payload["manifest"]["bank_version"], "v2026.1")

    def test_t14_duplicate_skipped(self):
        self._do_some_training()
        out = export_service.export_study_package(self.edb, EMP, self.tmp / "exports")
        folder = self.tmp / "collect"
        folder.mkdir()
        (folder / out.name).write_bytes(out.read_bytes())
        (folder / ("copy_" + out.name)).write_bytes(out.read_bytes())
        stats = import_service.import_folder(self.adb, folder)
        self.assertEqual(stats["success"], 1)
        self.assertEqual(stats["duplicate"], 1)

    def test_t15_broken_rejected(self):
        folder = self.tmp / "broken"
        folder.mkdir()
        (folder / "bad.study").write_bytes(b"not a zip at all")
        stats = import_service.import_folder(self.adb, folder)
        self.assertEqual(stats["broken"], 1)
        self.assertEqual(stats["success"], 0)
        # 导入日志已记录
        log = self.adb.query_one("SELECT * FROM import_log ORDER BY imported_at DESC LIMIT 1")
        self.assertEqual(log["broken_files"], 1)
        # 篡改内容的包同样被拒
        self._do_some_training()
        out = export_service.export_study_package(self.edb, EMP, self.tmp / "exports2")
        src = self.tmp / "tamper"
        src.mkdir()
        with zipfile.ZipFile(out) as zf:
            names = zf.namelist()
            data = {n: zf.read(n) for n in names}
        data["daily_task.json"] = json.dumps({"tampered": True}).encode()
        bad = src / "tampered.study"
        with zipfile.ZipFile(bad, "w") as zf:
            for n, b in data.items():
                zf.writestr(n, b)
        stats2 = import_service.import_folder(self.adb, src)
        self.assertEqual(stats2["broken"], 1)

    def test_t16_version_mismatch(self):
        self._do_some_training()
        out = export_service.export_study_package(self.edb, EMP, self.tmp / "exports3")
        folder = self.tmp / "collect3"
        folder.mkdir()
        (folder / out.name).write_bytes(out.read_bytes())
        # 汇总端换成另一个题库版本
        self.adb.execute("DELETE FROM question_bank_version")
        self.adb.execute(
            """INSERT INTO question_bank_version
               (bank_version, bank_name, total_questions, checksum, published_at)
               VALUES ('v2026.2', '新版题库', 12, 'x', '2026-08-02 00:00:00')""")
        stats = import_service.import_folder(self.adb, folder)
        self.assertEqual(stats["version_mismatch"], 1)
        self.assertEqual(stats["success"], 0)

    def test_outside_roster(self):
        self.edb.execute("UPDATE employee_profile SET employee_code='999'")
        self._do_some_training()
        out = export_service.export_study_package(self.edb, "999", self.tmp / "exports4")
        folder = self.tmp / "collect4"
        folder.mkdir()
        (folder / out.name).write_bytes(out.read_bytes())
        stats = import_service.import_folder(self.adb, folder)
        self.assertEqual(stats["outside_roster"], 1)

    def test_dashboard_and_t17_report(self):
        self._do_some_training()
        out = export_service.export_study_package(self.edb, EMP, self.tmp / "exports5")
        folder = self.tmp / "collect5"
        folder.mkdir()
        (folder / out.name).write_bytes(out.read_bytes())
        import_service.import_folder(self.adb, folder)
        dash = dashboard(self.adb)
        self.assertEqual(dash["expected"], 2)
        self.assertEqual(dash["received"], 1)
        self.assertEqual(dash["not_submitted_count"], 1)
        self.assertEqual(dash["not_submitted"][0]["employee_name"], "李四")
        people = people_table(self.adb)
        self.assertEqual(len(people), 2)
        # T17：日报文字 + Excel
        result = report_service.generate_report(self.adb, self.tmp / "reports")
        self.assertTrue(result["txt_path"].exists())
        self.assertTrue(result["xlsx_path"].exists())
        self.assertIn("未提交 1 人", result["text"])
        self.assertIn("李四", result["text"])

    def test_t20_chinese_paths(self):
        self._do_some_training()
        cn_dir = self.tmp / "收齐数据包（八月份）"
        out = export_service.export_study_package(self.edb, EMP, cn_dir)
        stats = import_service.import_folder(self.adb, cn_dir)
        self.assertEqual(stats["success"], 1)


if __name__ == "__main__":
    unittest.main()
