# -*- coding: utf-8 -*-
"""模拟考试测试：T10、T11、T12、T18、T19、T21、T22。"""

import unittest
from datetime import datetime, timedelta

from app.common.errors import ConfigError
from app.common.utils import add_days, today_str
from app.services import readiness_service, simulation_service, task_service
from app.tests.helpers import EMP, make_employee_db, tmpdir

SIM_DAY_OFFSET = 21  # Day 22 = 正式模拟 1（开始日 +21 天）


def sim_today(db):
    start = db.query_one("SELECT value FROM runtime_flag WHERE key='training_start_date'")["value"]
    return add_days(start, SIM_DAY_OFFSET)


def run_simulation(db, today, score_100=True, leave_unanswered=0):
    start = simulation_service.start_simulation(db, EMP, today)
    sid = start["session"]["session_id"]
    questions = start["questions"]
    for i, q in enumerate(questions):
        if i < leave_unanswered:
            continue
        if score_100 or q["question_type"] == "judge":
            ans = q["correct_answer_norm"] if q["question_type"] != "judge" else "对"
        else:
            ans = "B"
        simulation_service.save_answer(db, sid, q["question_id"], ans)
    return simulation_service.submit_simulation(db, sid)


class TestSimulation(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.db = make_employee_db(self.tmp)
        self.today = sim_today(self.db)

    def tearDown(self):
        self.db.close()

    def test_t21_admin_time_limit_shown(self):
        info = simulation_service.simulation_info(self.db, EMP, self.today)
        self.assertTrue(info["is_simulation_day"])
        self.assertEqual(info["time_limit_minutes"], 30)   # 管理员配置，非写死
        self.assertEqual(info["total"], 12)
        self.assertEqual(info["single_count"], 6)
        self.assertEqual(info["multi_count"], 3)
        self.assertEqual(info["judge_count"], 3)

    def test_missing_time_limit_blocks(self):
        self.db.execute("UPDATE simulation_config SET time_limit_minutes=NULL")
        with self.assertRaises(ConfigError):
            simulation_service.start_simulation(self.db, EMP, self.today)

    def test_t11_submit_and_score(self):
        result = run_simulation(self.db, self.today, score_100=True)
        self.assertEqual(result["score"], 100.0)
        s = result["session"]
        self.assertEqual(s["status"], "scored")

    def test_t12_score_not_overwritten_by_correction(self):
        result = run_simulation(self.db, self.today, score_100=False)
        score = result["score"]
        self.assertLess(score, 100)
        # 模拟错题订正（普通训练）后成绩保持
        s = self.db.query_one("SELECT * FROM study_session WHERE session_id=?",
                              (result["session"]["session_id"],))
        self.assertEqual(s["score"], score)

    def test_t10_resume_without_scoring(self):
        start = simulation_service.start_simulation(self.db, EMP, self.today)
        sid = start["session"]["session_id"]
        q = start["questions"][0]
        simulation_service.save_answer(self.db, sid, q["question_id"], "A")
        self.db.execute("UPDATE study_session SET status='paused' WHERE session_id=?", (sid,))
        # 重新开考 → 恢复答卷，不判分
        start2 = simulation_service.start_simulation(self.db, EMP, self.today)
        self.assertTrue(start2["resumed"])
        saved = simulation_service.saved_answers(self.db, sid)
        self.assertEqual(saved.get(q["question_id"]), "A")
        s = self.db.query_one("SELECT status FROM study_session WHERE session_id=?", (sid,))
        self.assertEqual(s["status"], "in_progress")

    def test_t22_timeout_auto_submit_unanswered_wrong(self):
        start = simulation_service.start_simulation(self.db, EMP, self.today)
        sid = start["session"]["session_id"]
        # 只答 2 题，其余未答；把开始时间拨到超时前
        for q in start["questions"][:2]:
            simulation_service.save_answer(self.db, sid, q["question_id"],
                                           q["correct_answer_norm"] if q["question_type"] != "judge" else "对")
        past = (datetime.now() - timedelta(minutes=31)).strftime("%Y-%m-%d %H:%M:%S")
        self.db.execute("UPDATE study_session SET started_at=? WHERE session_id=?", (past, sid))
        self.assertTrue(simulation_service.check_timeout(self.db, sid))
        s = self.db.query_one("SELECT * FROM study_session WHERE session_id=?", (sid,))
        self.assertEqual(s["auto_submitted"], 1)
        self.assertEqual(s["wrong_count"], 10)  # 未答 10 题全算错

    def test_t18_five_full_scores_ready(self):
        # 清空错题池（无未清零错题、无逾期）
        day = self.today
        for i in range(5):
            d = add_days(day, i * 2)  # 正式模拟日：22/24/26/28/29
            run_simulation(self.db, d, score_100=True)
        streak = simulation_service.consecutive_full_scores(self.db, EMP)
        self.assertEqual(streak, 5)
        r = readiness_service.readiness(self.db, EMP, add_days(day, 8))
        self.assertTrue(r["ready"], r["conditions"])
        self.assertEqual(r["level"], "ready")

    def test_t19_overdue_blocks_ready(self):
        # 人为制造一个带欠账的逾期任务（昨日全题库训练只做了一部分）
        yesterday = add_days(self.today, -1)
        self.db.execute(
            """INSERT INTO daily_task (task_id, employee_code, task_date, training_day_no,
               main_task, status, started_at) VALUES ('t_over', ?, ?, 1, 'full_bank',
               'in_progress', '2026-08-01 09:00:00')""",
            (EMP, yesterday))
        self.db.execute(
            """INSERT INTO task_item (item_id, task_id, item_type, question_id,
               stage_label, queue_order, status)
               VALUES ('i_over', 't_over', 'full_bank', 'S0001', 'plan', 1, 'pending')""")
        for i in range(5):
            run_simulation(self.db, add_days(self.today, i * 2), score_100=True)
        r = readiness_service.readiness(self.db, EMP, add_days(self.today, 8))
        self.assertFalse(r["ready"])
        self.assertFalse(r["conditions"]["无逾期任务"])


if __name__ == "__main__":
    unittest.main()
