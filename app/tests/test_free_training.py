# -*- coding: utf-8 -*-
"""自由训练测试：T24、T25、T26。"""

import unittest

from app.common.utils import today_str
from app.services import export_service, session_service, task_service
from app.services import wrong_question_service as wq
from app.tests.helpers import EMP, make_employee_db, tmpdir


class TestFreeTraining(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.db = make_employee_db(self.tmp)

    def tearDown(self):
        self.db.close()

    def test_t24_free_session_recorded(self):
        qs = session_service.select_free_questions(self.db, EMP, "full", 20)
        self.assertEqual(len(qs), 12)  # 全库仅 12 题
        session = session_service.start_free_session(self.db, EMP, qs)
        for q in qs:
            ans = q["correct_answer_norm"] if q["question_type"] != "judge" else "对"
            session_service.submit_free_answer(self.db, session["session_id"],
                                               q["question_id"], ans)
        done = session_service.finish_free_session(self.db, session["session_id"])
        self.assertEqual(done["session_type"], "free")
        self.assertEqual(done["question_count"], 12)
        attempts = self.db.query(
            "SELECT * FROM answer_attempt WHERE session_id=? AND mode='free'",
            (session["session_id"],))
        self.assertEqual(len(attempts), 12)
        # 导出包含自由训练摘要
        out = export_service.export_study_package(self.db, EMP, self.tmp / "exp")
        payload = export_service.parse_study_package(out)
        self.assertEqual(payload["free_training_summary"]["question_count"], 12)
        self.assertEqual(payload["free_training_summary"]["accuracy"], 1.0)

    def test_t25_free_wrong_triggers_reinforce(self):
        qs = session_service.select_free_questions(self.db, EMP, "by_type", 5,
                                                   question_type="single")
        session = session_service.start_free_session(self.db, EMP, qs)
        session_service.submit_free_answer(self.db, session["session_id"],
                                           qs[0]["question_id"], "B")  # 答错
        st = wq.ensure_state(self.db, EMP, qs[0]["question_id"])
        self.assertEqual(st["is_in_wrong_pool"], 1)
        task = task_service.get_or_create_daily_task(self.db, EMP, today_str())
        items = task_service.task_items(self.db, task["task_id"])
        reinforces = [i for i in items if i["item_type"] == "reinforce"
                      and i["question_id"] == qs[0]["question_id"]]
        self.assertEqual(len(reinforces), 1)

    def test_t26_free_does_not_change_qualification(self):
        # 今日必做任务一题未做，自由训练刷完全库 → 仍不达标
        qs = session_service.select_free_questions(self.db, EMP, "full", None)
        session = session_service.start_free_session(self.db, EMP, qs)
        for q in qs:
            ans = q["correct_answer_norm"] if q["question_type"] != "judge" else "对"
            session_service.submit_free_answer(self.db, session["session_id"],
                                               q["question_id"], ans)
        session_service.finish_free_session(self.db, session["session_id"])
        task = task_service.get_or_create_daily_task(self.db, EMP, today_str())
        self.assertNotEqual(task["status"], "qualified")
        out = export_service.export_study_package(self.db, EMP, self.tmp / "exp2")
        payload = export_service.parse_study_package(out)
        self.assertEqual(payload["manifest"]["task_status"], "not_completed")
        self.assertEqual(payload["free_training_summary"]["question_count"], 12)

    def test_free_wrong_pool_scope(self):
        qs = session_service.select_free_questions(self.db, EMP, "full", 3)
        session = session_service.start_free_session(self.db, EMP, qs)
        session_service.submit_free_answer(self.db, session["session_id"],
                                           qs[0]["question_id"], "B")
        wrong_qs = session_service.select_free_questions(self.db, EMP, "wrong", None)
        self.assertEqual([q["question_id"] for q in wrong_qs], [qs[0]["question_id"]])


if __name__ == "__main__":
    unittest.main()
