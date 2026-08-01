# -*- coding: utf-8 -*-
"""每日任务与错题算法测试：T04-T09。"""

import unittest

from app.common.utils import add_days, today_str
from app.services import session_service, task_service
from app.services import wrong_question_service as wq
from app.tests.helpers import EMP, make_employee_db, tmpdir


def answer_all(db, task, correct_for=None, wrong_for=None):
    """把任务队列全部作答；wrong_for 中的题首次答错，随后自动走完强化 3 连对。"""
    correct_for = correct_for or set()
    wrong_for = wrong_for or set()
    session = session_service.start_task_session(db, EMP, task["task_id"])
    answered_wrong = set()
    guard = 0
    while guard < 500:
        guard += 1
        item = task_service.next_pending_item(db, task["task_id"])
        if not item:
            break
        qid = item["question_id"]
        q = db.query_one("SELECT * FROM question WHERE question_id=?", (qid,))
        if qid in wrong_for and qid not in answered_wrong:
            ans = "B" if q["question_type"] != "judge" else "错"
            answered_wrong.add(qid)
        else:
            ans = q["correct_answer_norm"] if q["question_type"] != "judge" else "对"
        session_service.submit_task_answer(db, session["session_id"], item["item_id"], ans)
    return session


class TestDailyTask(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.db = make_employee_db(self.tmp)
        self.today = today_str()

    def tearDown(self):
        self.db.close()

    def test_day1_full_bank_generated(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        self.assertEqual(task["training_day_no"], 1)
        self.assertEqual(task["main_task"], "full_bank")
        items = task_service.task_items(self.db, task["task_id"])
        self.assertEqual(len(items), 12)  # 全题库 12 题

    def test_t05_wrong_enters_reinforce(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        session = session_service.start_task_session(self.db, EMP, task["task_id"])
        item = task_service.next_pending_item(self.db, task["task_id"])
        result = session_service.submit_task_answer(self.db, session["session_id"],
                                                    item["item_id"], "B")  # 答错
        self.assertFalse(result["is_correct"])
        st = wq.ensure_state(self.db, EMP, item["question_id"])
        self.assertEqual(st["is_in_wrong_pool"], 1)
        # 强化项已追加到队尾
        items = task_service.task_items(self.db, task["task_id"])
        reinforces = [i for i in items if i["item_type"] == "reinforce"]
        self.assertEqual(len(reinforces), 1)

    def test_t06_reinforce_reset_on_wrong(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        session = session_service.start_task_session(self.db, EMP, task["task_id"])
        item = task_service.next_pending_item(self.db, task["task_id"])
        qid = item["question_id"]
        session_service.submit_task_answer(self.db, session["session_id"], item["item_id"], "B")
        # 强化第 1 次答对、第 2 次答错 → 归零
        r1 = task_service.next_pending_item(self.db, task["task_id"])  # 下一个计划题
        while r1 and r1["item_type"] != "reinforce":
            q = self.db.query_one("SELECT * FROM question WHERE question_id=?", (r1["question_id"],))
            session_service.submit_task_answer(self.db, session["session_id"], r1["item_id"],
                                               q["correct_answer_norm"])
            r1 = task_service.next_pending_item(self.db, task["task_id"])
        self.assertIsNotNone(r1)
        q = self.db.query_one("SELECT * FROM question WHERE question_id=?", (qid,))
        res = session_service.submit_task_answer(self.db, session["session_id"], r1["item_id"],
                                                 q["correct_answer_norm"])
        self.assertEqual(res["event"]["event"], "reinforce_progress")
        r2 = task_service.next_pending_item(self.db, task["task_id"])
        self.assertEqual(r2["question_id"], qid)
        session_service.submit_task_answer(self.db, session["session_id"], r2["item_id"], "B")
        st = wq.ensure_state(self.db, EMP, qid)
        self.assertEqual(st["same_day_reinforce_streak"], 0)

    def test_reinforce_cleared_after_3_streak(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        session = answer_all(self.db, task, wrong_for={"S0001"})
        st = wq.ensure_state(self.db, EMP, "S0001")
        self.assertEqual(st["is_in_wrong_pool"], 0)
        self.assertEqual(st["same_day_reinforce_streak"], 3)
        self.assertEqual(st["mastery_level"], 2)
        self.assertEqual(st["next_review_stage"], "D1")
        self.assertEqual(st["next_review_date"], add_days(self.today, 1))
        # 全部完成后任务达标
        task = self.db.query_one("SELECT * FROM daily_task WHERE task_id=?", (task["task_id"],))
        self.assertEqual(task["status"], "qualified")

    def test_t07_d1_review_appears_next_day(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        answer_all(self.db, task, wrong_for={"S0002"})
        tomorrow = add_days(self.today, 1)
        task2 = task_service.generate_daily_task(self.db, EMP, tomorrow)
        items = task_service.task_items(self.db, task2["task_id"])
        review_items = [i for i in items if i["item_type"] == "review" and i["question_id"] == "S0002"]
        self.assertEqual(len(review_items), 1)
        self.assertEqual(review_items[0]["stage_label"], "D1")

    def test_t08_d3_fail_restarts_cycle(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        answer_all(self.db, task, wrong_for={"S0003"})
        # D1 通过
        d1 = add_days(self.today, 1)
        t1 = task_service.generate_daily_task(self.db, EMP, d1)
        answer_all(self.db, t1)
        st = wq.ensure_state(self.db, EMP, "S0003")
        self.assertEqual(st["next_review_stage"], "D3")
        self.assertEqual(st["mastery_level"], 3)
        # D3 当天答错 → 回到错题池，周期重启
        d3 = add_days(self.today, 3)
        t3 = task_service.generate_daily_task(self.db, EMP, d3)
        session = session_service.start_task_session(self.db, EMP, t3["task_id"])
        st_right_after_fail = None
        guard = 0
        while guard < 200:
            guard += 1
            item = task_service.next_pending_item(self.db, t3["task_id"])
            if not item:
                break
            q = self.db.query_one("SELECT * FROM question WHERE question_id=?", (item["question_id"],))
            if item["question_id"] == "S0003" and item["item_type"] == "review":
                ans = "B"
            else:
                ans = q["correct_answer_norm"]
            session_service.submit_task_answer(self.db, session["session_id"], item["item_id"], ans)
            if item["question_id"] == "S0003" and item["item_type"] == "review":
                st_right_after_fail = wq.ensure_state(self.db, EMP, "S0003")
        # 答错当时：回到错题池、掌握等级降为 1、跨日周期清零待重启
        self.assertEqual(st_right_after_fail["is_in_wrong_pool"], 1)
        self.assertEqual(st_right_after_fail["mastery_level"], 1)
        self.assertEqual(st_right_after_fail["next_review_stage"], "none")
        # 当天强化 3 连对完成后：跨日周期从 D1 重新计算
        st = wq.ensure_state(self.db, EMP, "S0003")
        self.assertEqual(st["is_in_wrong_pool"], 0)
        self.assertEqual(st["next_review_stage"], "D1")
        self.assertEqual(st["next_review_date"], add_days(d3, 1))

    def test_t09_unfinished_rolls_to_overdue(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        session = session_service.start_task_session(self.db, EMP, task["task_id"])
        # 只答 1 题，其余留下
        item = task_service.next_pending_item(self.db, task["task_id"])
        q = self.db.query_one("SELECT * FROM question WHERE question_id=?", (item["question_id"],))
        session_service.submit_task_answer(self.db, session["session_id"], item["item_id"],
                                           q["correct_answer_norm"])
        tomorrow = add_days(self.today, 1)
        task2 = task_service.generate_daily_task(self.db, EMP, tomorrow)
        items2 = task_service.task_items(self.db, task2["task_id"])
        overdue_items = [i for i in items2 if i["item_type"] == "overdue"]
        self.assertEqual(len(overdue_items), 11)
        # 逾期项排在队列最前
        self.assertEqual(items2[0]["item_type"], "overdue")

    def test_t04_resume_unfinished_session(self):
        task = task_service.generate_daily_task(self.db, EMP, self.today)
        session = session_service.start_task_session(self.db, EMP, task["task_id"])
        session_service.pause_session(self.db, session["session_id"])
        unfinished = session_service.find_unfinished_session(self.db, EMP)
        self.assertIsNotNone(unfinished)
        self.assertEqual(unfinished["session_id"], session["session_id"])
        resumed = session_service.start_task_session(self.db, EMP, task["task_id"])
        self.assertEqual(resumed["session_id"], session["session_id"])

    def test_clock_anomaly(self):
        self.db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('last_open_date', '2026-08-10')")
        self.assertTrue(task_service.check_clock_anomaly(self.db, "2026-08-09"))
        self.assertFalse(task_service.check_clock_anomaly(self.db, "2026-08-11"))


if __name__ == "__main__":
    unittest.main()
