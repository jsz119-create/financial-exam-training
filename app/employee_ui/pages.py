# -*- coding: utf-8 -*-
"""员工端页面（PRD 6.1）。所有界面使用简明中文，结果导向。

页面：首次设置 / 首页今日任务 / 训练作答 / 自由训练 / 模拟考试 /
      场次总结 / 个人曲线 / 成就 / 导出
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
    QRadioButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from app.common.enums import QUESTION_TYPE_LABELS, TASK_STATUS_LABELS
from app.common.errors import AppError
from app.common.utils import fmt_seconds, today_str
from app.services import (
    employee_service, export_service, readiness_service, session_service,
    simulation_service, task_service, training_plan_service,
)
from app.services import wrong_question_service as wq
from app.services.question_bank_service import current_bank_info, load_bank_pkg


def info(parent, text):
    QMessageBox.information(parent, "提示", text)


def warn(parent, text):
    QMessageBox.warning(parent, "提示", text)


# ---------------------------------------------------------------- 首次设置

class SetupPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<h2>首次使用设置</h2>"))
        lay.addWidget(QLabel("请录入本人信息并导入统一题库与训练配置。信息保存后锁定，"
                             "如需修改须通过“重置本机档案”重新初始化。"))
        form = QFormLayout()
        self.code = QLineEdit()
        self.name = QLineEdit()
        self.company = QLineEdit()
        form.addRow("员工编号", self.code)
        form.addRow("姓名", self.name)
        form.addRow("所属单位", self.company)
        lay.addLayout(form)

        self.bank_label = QLabel("题库：未导入")
        btn_bank = QPushButton("导入题库包 question_bank.pkg")
        btn_bank.clicked.connect(self.import_bank)
        self.plan_label = QLabel("训练配置：未导入")
        btn_plan = QPushButton("导入训练配置 training_plan.json")
        btn_plan.clicked.connect(self.import_plan)
        lay.addWidget(btn_bank)
        lay.addWidget(self.bank_label)
        lay.addWidget(btn_plan)
        lay.addWidget(self.plan_label)

        self.btn_save = QPushButton("保存并进入训练")
        self.btn_save.setStyleSheet("font-size:16px; padding:10px;")
        self.btn_save.clicked.connect(self.save)
        lay.addWidget(self.btn_save)
        lay.addStretch(1)
        self.bank_imported = False

    def import_bank(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择题库包", "", "题库包 (*.pkg)")
        if not path:
            return
        try:
            meta = load_bank_pkg(path, self.app.db)
        except AppError as e:
            warn(self, str(e))
            return
        self.bank_imported = True
        self.bank_label.setText(
            f"题库：{meta['bank_name']}（版本 {meta['bank_version']}，"
            f"共 {meta['total_questions']} 题：单选 {meta['single_count']} / "
            f"多选 {meta['multi_count']} / 判断 {meta['judge_count']}，"
            f"发布于 {meta['published_at']}）")

    def import_plan(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择训练配置", "", "训练配置 (*.json)")
        if not path:
            return
        try:
            plan = training_plan_service.load_plan(path)
            training_plan_service.apply_plan_to_db(self.app.db, plan)
        except AppError as e:
            warn(self, str(e))
            return
        self.plan_label.setText(
            f"训练配置：开始 {plan['training_start_date'] or '未定'}，"
            f"考试 {plan['exam_date'] or '未定'}（版本 {plan['config_version']}）")

    def save(self):
        if not self.bank_imported:
            warn(self, "请先导入题库包。")
            return
        plan_start = self.app.db.query_one(
            "SELECT value FROM runtime_flag WHERE key='training_start_date'")
        plan_exam = self.app.db.query_one(
            "SELECT value FROM runtime_flag WHERE key='exam_date'")
        try:
            employee_service.create_profile(
                self.app.db, self.code.text(), self.name.text(), self.company.text(),
                (plan_start or {}).get("value", ""), (plan_exam or {}).get("value", ""))
        except AppError as e:
            warn(self, str(e))
            return
        self.app.show_home()


# ---------------------------------------------------------------- 首页 / 今日任务

class HomePage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.lay = QVBoxLayout(self)

    def refresh(self):
        while self.lay.count():
            item = self.lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        db = self.app.db
        profile = employee_service.get_profile(db)
        today = today_str()
        if task_service.check_clock_anomaly(db, today):
            flag = db.query_one("SELECT value FROM runtime_flag WHERE key='clock_anomaly'")
            warn(self, f"检测到系统时间异常：{flag['value']}。\n请校准电脑时间后再训练。")
        task = task_service.get_or_create_daily_task(db, profile["employee_code"], today)
        summary = task_service.task_summary(db, task["task_id"])
        r = readiness_service.readiness(db, profile["employee_code"], today)
        curves = readiness_service.personal_curves(db, profile["employee_code"])
        exam_date = db.query_one("SELECT value FROM runtime_flag WHERE key='exam_date'")

        self.lay.addWidget(QLabel(
            f"<h2>今天是训练第 {task['training_day_no']} 天</h2>"
            f"<p>{profile['employee_name']}（{profile['company_name']}）　"
            f"考试日期：{(exam_date or {}).get('value') or '未定'}</p>"))

        status_text = TASK_STATUS_LABELS.get(task["status"], task["status"])
        prog = QProgressBar()
        prog.setRange(0, 100)
        prog.setValue(int((task["completion_rate"] or 0) * 100))
        self.lay.addWidget(QLabel(
            f"今日状态：<b>{status_text}</b>　完成度 {int((task['completion_rate'] or 0) * 100)}%"
            f"　剩余 {summary['items_total'] - summary['items_done']} 题"
            f"　当前错题 {r['current_wrong_count']} 题"
            f"　连续满分 {r['consecutive_full_score']} 次"))
        self.lay.addWidget(prog)

        group_labels = {"overdue": "逾期任务", "review": "到期复习", "full_bank": "全题库训练",
                        "mixed": "补强/订正", "reinforce": "错题强化"}
        box = QGroupBox("今日必须完成")
        bl = QVBoxLayout(box)
        has_items = False
        for g, stat in summary["groups"].items():
            has_items = True
            bl.addWidget(QLabel(f"· {group_labels.get(g, g)}：{stat['done']}/{stat['total']} 题"))
        sim_info = simulation_service.simulation_info(db, profile["employee_code"], today)
        if sim_info["is_simulation_day"]:
            from app.common.enums import PHASE_LABELS
            phase = PHASE_LABELS.get(sim_info["phase"], sim_info["phase"])
            limit = sim_info["time_limit_minutes"]
            bl.addWidget(QLabel(
                f"· {phase}：全题库 {sim_info['total']} 题"
                f"（单选 {sim_info['single_count']} / 多选 {sim_info['multi_count']} / "
                f"判断 {sim_info['judge_count']}）"
                + (f"，限时 {limit} 分钟" if limit else "，⚠ 尚未设置模拟考试时间")))
        if not has_items and not sim_info["is_simulation_day"]:
            bl.addWidget(QLabel("· 今日没有待办题目。"))
        self.lay.addWidget(box)

        btn = QPushButton("开始今日任务")
        btn.setStyleSheet("font-size:18px; padding:14px; background:#4472C4; color:white;")
        btn.clicked.connect(lambda: self.app.start_training(task))
        self.lay.addWidget(btn)
        if sim_info["is_simulation_day"]:
            btn_sim = QPushButton("进入模拟考试")
            btn_sim.setStyleSheet("font-size:16px; padding:10px; background:#C0504D; color:white;")
            btn_sim.clicked.connect(self.app.start_simulation)
            self.lay.addWidget(btn_sim)

        row = QHBoxLayout()
        for text, slot in (("自由训练", self.app.show_free),
                           ("个人曲线", self.app.show_curves),
                           ("成就", self.app.show_achievements),
                           ("导出训练数据", self.app.show_export)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        self.lay.addLayout(row)
        level_label = {"ready": "✅ 考试就绪", "stabilizing": "🟡 稳定中", "not_ready": "🔴 未就绪"}
        self.lay.addWidget(QLabel(f"就绪状态：{level_label.get(r['level'], r['level'])}"))
        self.lay.addStretch(1)


# ---------------------------------------------------------------- 作答组件

class QuestionWidget(QWidget):
    """单题作答区：根据题型渲染单选/多选/判断。"""

    def __init__(self, question: dict):
        super().__init__()
        self.question = question
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>[{QUESTION_TYPE_LABELS.get(question['question_type'])}]</b> "
                             f"{question['stem']}"))
        self.qtype = question["question_type"]
        self.group = QButtonGroup(self)
        self.checks: list[QCheckBox] = []
        self.radios: list[QRadioButton] = []
        if self.qtype == "judge":
            for label in ("对", "错"):
                rb = QRadioButton(label)
                self.group.addButton(rb)
                self.radios.append(rb)
                lay.addWidget(rb)
        else:
            options = [(l, question.get(f"option_{l.lower()}")) for l in "ABCDEF"]
            for letter, text in options:
                if not text:
                    continue
                if self.qtype == "single":
                    w = QRadioButton(f"{letter}. {text}")
                    w.setProperty("letter", letter)
                    self.group.addButton(w)
                    self.radios.append(w)
                else:
                    w = QCheckBox(f"{letter}. {text}")
                    w.setProperty("letter", letter)
                    self.checks.append(w)
                lay.addWidget(w)

    def answer(self) -> str:
        if self.qtype == "judge":
            for rb in self.radios:
                if rb.isChecked():
                    return rb.text()
            return ""
        if self.qtype == "single":
            for rb in self.radios:
                if rb.isChecked():
                    return rb.property("letter")
            return ""
        return "".join(sorted(c.property("letter") for c in self.checks if c.isChecked()))


# ---------------------------------------------------------------- 训练作答页

class TrainPage(QWidget):
    def __init__(self, app, task):
        super().__init__()
        self.app = app
        self.task = task
        self.session = session_service.start_task_session(app.db, app.employee_code(),
                                                          task["task_id"])
        self.lay = QVBoxLayout(self)
        self.head = QLabel()
        self.lay.addWidget(self.head)
        self.qw: QuestionWidget | None = None
        self.current_item = None
        self.question_start = datetime.now()
        self.btn_submit = QPushButton("提交答案")
        self.btn_submit.setStyleSheet("font-size:15px; padding:8px;")
        self.btn_submit.clicked.connect(self.submit)
        self.btn_next = QPushButton("下一题")
        self.btn_next.setStyleSheet("font-size:15px; padding:8px;")
        self.btn_next.clicked.connect(self.load_next)
        self.btn_next.hide()
        btn_back = QPushButton("暂停并返回首页")
        btn_back.clicked.connect(self.pause)
        self.lay.addWidget(self.btn_submit)
        self.lay.addWidget(self.btn_next)
        self.lay.addWidget(btn_back)
        self.lay.addStretch(1)
        self.load_next()

    def _clear_question(self):
        if self.qw:
            self.lay.removeWidget(self.qw)
            self.qw.deleteLater()
            self.qw = None

    def load_next(self):
        self._clear_question()
        self.btn_next.hide()
        self.btn_submit.show()
        item = task_service.next_pending_item(self.app.db, self.task["task_id"])
        if not item:
            task = task_service.refresh_task_status(self.app.db, self.task["task_id"])
            self.app.show_session_summary(self.session["session_id"], task)
            return
        self.current_item = item
        q = self.app.db.query_one("SELECT * FROM question WHERE question_id=?",
                                  (item["question_id"],))
        stage = {"overdue": "逾期任务", "review": f"复习 {item['stage_label']}",
                 "reinforce": "错题强化", "plan": "计划任务",
                 "sim_correct": "模拟订正"}.get(item["stage_label"], item["item_type"])
        if item["item_type"] == "reinforce":
            st = wq.ensure_state(self.app.db, self.app.employee_code(), item["question_id"])
            stage += f"（已连续答对 {st['same_day_reinforce_streak'] or 0}/3 次）"
        remaining = self.app.db.scalar(
            """SELECT COUNT(*) FROM task_item WHERE task_id=?
               AND status IN ('pending','failed_pending_reinforce')""",
            (self.task["task_id"],))
        self.head.setText(f"<b>{stage}</b>　剩余 {remaining} 题")
        self.qw = QuestionWidget(q)
        self.lay.insertWidget(1, self.qw)
        self.question_start = datetime.now()

    def submit(self):
        ans = self.qw.answer() if self.qw else ""
        if not ans:
            warn(self, "请先作答再提交。")
            return
        used = int((datetime.now() - self.question_start).total_seconds())
        result = session_service.submit_task_answer(
            self.app.db, self.session["session_id"], self.current_item["item_id"], ans, used)
        if result["is_correct"]:
            extra = ""
            ev = result["event"]["event"]
            if ev == "reinforce_progress":
                extra = f"\n强化进度：已连续答对 {result['event']['streak']}/3 次。"
            elif ev == "reinforce_cleared":
                extra = "\n本题当天强化完成，已安排跨日复习。"
            elif ev == "mastered":
                extra = "\n本题已达到稳定掌握。"
            info(self, "✅ 回答正确！" + extra)
        else:
            info(self, f"❌ 回答错误。\n\n正确答案：{result['correct_answer']}\n"
                       f"解析：{result['explanation'] or '无'}\n"
                       f"记忆方法：{result['mnemonic'] or '无'}\n\n"
                       f"本题已加入今天强化队列，需要连续答对 3 次。")
        self.btn_submit.hide()
        self.btn_next.show()

    def pause(self):
        session_service.pause_session(self.app.db, self.session["session_id"])
        self.app.show_home()


# ---------------------------------------------------------------- 自由训练页

class FreeTrainPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<h2>自由训练</h2><p>自由训练计入复习记录和个人曲线，"
                             "但不抵扣今日必做任务。</p>"))
        form = QFormLayout()
        self.scope = QComboBox()
        self.scope.addItem("全题库随机", "full")
        self.scope.addItem("按题型", "by_type")
        self.scope.addItem("按分类", "by_category")
        self.scope.addItem("当前错题", "wrong")
        self.scope.addItem("已掌握题抽检", "mastered")
        self.qtype = QComboBox()
        for label, val in (("单选题", "single"), ("多选题", "multi"), ("判断题", "judge")):
            self.qtype.addItem(label, val)
        self.category = QComboBox()
        for c in session_service.categories(app.db):
            self.category.addItem(c)
        self.count = QComboBox()
        for label, val in (("10 题", 10), ("20 题", 20), ("50 题", 50),
                           ("100 题", 100), ("全部", None)):
            self.count.addItem(label, val)
        self.count.setCurrentIndex(1)
        self.shuffle = QCheckBox("随机顺序")
        self.shuffle.setChecked(True)
        form.addRow("训练范围", self.scope)
        form.addRow("题型", self.qtype)
        form.addRow("分类", self.category)
        form.addRow("题量", self.count)
        form.addRow("", self.shuffle)
        lay.addLayout(form)
        btn = QPushButton("开始自由训练")
        btn.setStyleSheet("font-size:15px; padding:8px;")
        btn.clicked.connect(self.start)
        lay.addWidget(btn)
        btn_back = QPushButton("返回首页")
        btn_back.clicked.connect(app.show_home)
        lay.addWidget(btn_back)
        lay.addStretch(1)

    def start(self):
        try:
            qs = session_service.select_free_questions(
                self.app.db, self.app.employee_code(),
                self.scope.currentData(), self.count.currentData(),
                self.qtype.currentData(), self.category.currentText(),
                self.shuffle.isChecked())
            session = session_service.start_free_session(self.app.db,
                                                         self.app.employee_code(), qs)
        except AppError as e:
            warn(self, str(e))
            return
        self.app.show_free_session(session, qs)


class FreeSessionPage(QWidget):
    def __init__(self, app, session, questions):
        super().__init__()
        self.app = app
        self.session = session
        self.questions = questions
        self.idx = 0
        self.lay = QVBoxLayout(self)
        self.head = QLabel()
        self.lay.addWidget(self.head)
        self.qw: QuestionWidget | None = None
        self.question_start = datetime.now()
        self.btn_submit = QPushButton("提交答案")
        self.btn_submit.clicked.connect(self.submit)
        self.btn_next = QPushButton("下一题")
        self.btn_next.clicked.connect(self.load_next)
        self.btn_next.hide()
        btn_end = QPushButton("结束自由训练")
        btn_end.clicked.connect(self.finish)
        self.lay.addWidget(self.btn_submit)
        self.lay.addWidget(self.btn_next)
        self.lay.addWidget(btn_end)
        self.lay.addStretch(1)
        self.load_next()

    def _clear(self):
        if self.qw:
            self.lay.removeWidget(self.qw)
            self.qw.deleteLater()
            self.qw = None

    def load_next(self):
        self._clear()
        self.btn_next.hide()
        self.btn_submit.show()
        if self.idx >= len(self.questions):
            self.finish()
            return
        q = self.questions[self.idx]
        self.idx += 1
        self.head.setText(f"<b>自由训练</b>　第 {self.idx}/{len(self.questions)} 题")
        self.qw = QuestionWidget(q)
        self.lay.insertWidget(1, self.qw)
        self.question_start = datetime.now()

    def submit(self):
        ans = self.qw.answer() if self.qw else ""
        if not ans:
            warn(self, "请先作答再提交。")
            return
        used = int((datetime.now() - self.question_start).total_seconds())
        q = self.questions[self.idx - 1]
        result = session_service.submit_free_answer(
            self.app.db, self.session["session_id"], q["question_id"], ans, used)
        if result["is_correct"]:
            info(self, "✅ 回答正确！")
        else:
            info(self, f"❌ 回答错误。\n正确答案：{result['correct_answer']}\n"
                       f"解析：{result['explanation'] or '无'}\n记忆方法：{result['mnemonic'] or '无'}\n\n"
                       f"本题已进入错题池，今天需要连续答对 3 次清零。")
        self.btn_submit.hide()
        self.btn_next.show()

    def finish(self):
        done = session_service.finish_free_session(self.app.db, self.session["session_id"])
        acc = (done["correct_count"] / done["question_count"] * 100) if done["question_count"] else 0
        info(self, f"自由训练结束：{done['question_count']} 题，正确 {done['correct_count']} 题，"
                   f"正确率 {acc:.0f}%，用时 {fmt_seconds(done['elapsed_seconds'])}。")
        self.app.show_home()


# ---------------------------------------------------------------- 模拟考试页

class SimulationPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        try:
            started = simulation_service.start_simulation(app.db, app.employee_code())
        except AppError as e:
            warn(self, str(e))
            QTimer.singleShot(0, app.show_home)
            return
        self.session = started["session"]
        self.questions = started["questions"]
        self.idx = 0
        self.answers = simulation_service.saved_answers(app.db, self.session["session_id"])
        self.lay = QVBoxLayout(self)
        self.timer_label = QLabel()
        self.lay.addWidget(self.timer_label)
        self.head = QLabel()
        self.lay.addWidget(self.head)
        self.qw: QuestionWidget | None = None
        nav = QHBoxLayout()
        self.btn_prev = QPushButton("上一题")
        self.btn_prev.clicked.connect(lambda: self.move(-1))
        self.btn_next = QPushButton("下一题")
        self.btn_next.clicked.connect(lambda: self.move(1))
        self.btn_submit_all = QPushButton("交卷")
        self.btn_submit_all.setStyleSheet("background:#C0504D; color:white; padding:8px;")
        self.btn_submit_all.clicked.connect(self.submit_all)
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.btn_next)
        nav.addWidget(self.btn_submit_all)
        self.lay.addLayout(nav)
        self.lay.addStretch(1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.load_question()

    def remaining_seconds(self) -> int:
        started_at = datetime.strptime(self.session["started_at"], "%Y-%m-%d %H:%M:%S")
        elapsed = (datetime.now() - started_at).total_seconds()
        return max(0, int((self.session["time_limit_seconds"] or 0) - elapsed))

    def tick(self):
        left = self.remaining_seconds()
        self.timer_label.setText(f"⏱ 剩余时间：{fmt_seconds(left)}　（时间到自动交卷，未答题按错误计算）")
        if left <= 0:
            self.timer.stop()
            simulation_service.submit_simulation(self.app.db, self.session["session_id"], auto=True)
            warn(self, "考试时间已到，系统已自动交卷。")
            self.show_result()

    def _clear(self):
        if self.qw:
            self.lay.removeWidget(self.qw)
            self.qw.deleteLater()
            self.qw = None

    def load_question(self):
        self._clear()
        q = self.questions[self.idx]
        answered = sum(1 for v in self.answers.values() if v)
        self.head.setText(f"第 {self.idx + 1}/{len(self.questions)} 题　已作答 {answered} 题")
        self.qw = QuestionWidget(q)
        # 回填已保存答案（交卷前可修改）
        saved = self.answers.get(q["question_id"], "")
        if saved:
            if self.qw.qtype == "judge":
                for rb in self.qw.radios:
                    rb.setChecked(rb.text() == ("对" if saved == "True" else "错"))
            elif self.qw.qtype == "single":
                for rb in self.qw.radios:
                    rb.setChecked(rb.property("letter") == saved)
            else:
                for c in self.qw.checks:
                    c.setChecked(c.property("letter") in saved)
        self.lay.insertWidget(2, self.qw)

    def save_current(self):
        if not self.qw:
            return
        q = self.questions[self.idx]
        ans = self.qw.answer()
        self.answers[q["question_id"]] = ans
        if ans:
            simulation_service.save_answer(self.app.db, self.session["session_id"],
                                           q["question_id"], ans)

    def move(self, delta: int):
        self.save_current()
        self.idx = max(0, min(len(self.questions) - 1, self.idx + delta))
        self.load_question()

    def submit_all(self):
        self.save_current()
        unanswered = sum(1 for v in self.answers.values() if not v)
        if QMessageBox.question(
                self, "确认交卷",
                f"确定交卷吗？交卷后统一评分，不能修改。\n未作答 {unanswered} 题将按错误计入成绩。"
        ) != QMessageBox.Yes:
            return
        self.timer.stop()
        simulation_service.submit_simulation(self.app.db, self.session["session_id"])
        self.show_result()

    def show_result(self):
        result = simulation_service.submit_simulation(self.app.db, self.session["session_id"])
        self.app.show_simulation_result(result)


class SimulationResultPage(QWidget):
    def __init__(self, app, result):
        super().__init__()
        lay = QVBoxLayout(self)
        s = result["session"]
        lay.addWidget(QLabel(f"<h2>模拟考试成绩：{result['score']} 分</h2>"))
        lay.addWidget(QLabel(
            f"共 {s['question_count']} 题，正确 {s['correct_count']}，错误 {s['wrong_count']}，"
            f"用时 {fmt_seconds(s['elapsed_seconds'])}"
            f"{'（时间到自动交卷）' if result['auto_submitted'] else ''}"))
        if result["wrong_questions"]:
            lay.addWidget(QLabel("<b>错题清单（已加入错题池，需在普通训练中订正）：</b>"))
            table = QTableWidget(len(result["wrong_questions"]), 3)
            table.setHorizontalHeaderLabels(["题目", "正确答案", "你的答案"])
            for i, w in enumerate(result["wrong_questions"]):
                table.setItem(i, 0, QTableWidgetItem((w["stem"] or "")[:60]))
                table.setItem(i, 1, QTableWidgetItem(w["correct_answer_norm"] or ""))
                table.setItem(i, 2, QTableWidgetItem(w["answer_raw"] or "（未作答）"))
            table.horizontalHeader().setStretchLastSection(True)
            lay.addWidget(table)
        else:
            lay.addWidget(QLabel("🎉 满分！保持状态。"))
        btn = QPushButton("返回首页")
        btn.clicked.connect(app.show_home)
        lay.addWidget(btn)


# ---------------------------------------------------------------- 场次总结页

class SessionSummaryPage(QWidget):
    def __init__(self, app, session_id, task):
        super().__init__()
        lay = QVBoxLayout(self)
        s = app.db.query_one("SELECT * FROM study_session WHERE session_id=?", (session_id,))
        status = TASK_STATUS_LABELS.get(task["status"], task["status"])
        lay.addWidget(QLabel(f"<h2>今日任务总结</h2>"))
        total = (s["correct_count"] or 0) + (s["wrong_count"] or 0)
        acc = (s["correct_count"] / total * 100) if total else 0
        lay.addWidget(QLabel(
            f"今日状态：<b>{status}</b><br>"
            f"本次作答 {total} 题，正确率 {acc:.0f}%<br>"
            f"当天新错题 {task['new_wrong_count']} 题，已清零 {task['cleared_wrong_count']} 题<br>"
            f"用时 {fmt_seconds(s['elapsed_seconds'])}"))
        if task["status"] != "qualified":
            lay.addWidget(QLabel("⚠ 今日尚未达标：仍有题目或错题强化未完成，今日必做任务不能跳过。"))
        btn = QPushButton("返回首页")
        btn.clicked.connect(app.show_home)
        lay.addWidget(btn)
        lay.addStretch(1)


# ---------------------------------------------------------------- 个人曲线页

class CurvesPage(QWidget):
    def __init__(self, app):
        super().__init__()
        from app.employee_ui.charts import LineChartWidget
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<h2>个人曲线（最近 30 天）</h2>"))
        curves = readiness_service.personal_curves(app.db, app.employee_code())
        lay.addWidget(QLabel(
            f"当前错题 {curves['current_wrong_count']} 题　"
            f"连续满分 {curves['consecutive_full_score']} 次"))
        c1 = LineChartWidget()
        c1.set_data("每日完成率 %", [(t["task_date"][5:], (t["completion_rate"] or 0) * 100)
                                   for t in curves["daily"]])
        c2 = LineChartWidget()
        c2.set_data("模拟成绩", [(s["submitted_at"][5:10], s["score"])
                                for s in reversed(curves["simulations"]) if s["score"] is not None])
        c3 = LineChartWidget()
        c3.set_data("自由训练题量", [(f["task_date"][5:], min(100, f["questions"] or 0))
                                   for f in curves["free_training"]])
        lay.addWidget(c1)
        lay.addWidget(c2)
        lay.addWidget(c3)
        btn = QPushButton("返回首页")
        btn.clicked.connect(app.show_home)
        lay.addWidget(btn)


# ---------------------------------------------------------------- 成就页

class AchievementsPage(QWidget):
    def __init__(self, app):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<h2>成就</h2><p>成就只作为激励，不能替代任务完成标准。</p>"))
        for a in readiness_service.update_achievements(app.db, app.employee_code()):
            mark = "🏆" if a["unlocked"] else "⬜"
            lay.addWidget(QLabel(
                f"{mark} {a['label']}　进度 {int(a['progress'] * 100)}%"
                + (f"（{a['unlocked_at']} 达成）" if a["unlocked"] else "")))
        btn = QPushButton("返回首页")
        btn.clicked.connect(app.show_home)
        lay.addWidget(btn)
        lay.addStretch(1)


# ---------------------------------------------------------------- 导出页

class ExportPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<h2>导出训练数据</h2>"))
        task = task_service.get_or_create_daily_task(app.db, app.employee_code(), today_str())
        status = TASK_STATUS_LABELS.get(task["status"], task["status"])
        self.status_label = QLabel(f"今日状态：{status}（即使未达标也允许导出，导出包会明确标注）")
        lay.addWidget(self.status_label)
        last = app.db.query_one(
            "SELECT * FROM export_package WHERE employee_code=? ORDER BY exported_at DESC LIMIT 1",
            (app.employee_code(),))
        lay.addWidget(QLabel(f"上次导出：{last['exported_at'] if last else '从未导出'}"))
        btn = QPushButton("导出今日训练数据（.study）")
        btn.setStyleSheet("font-size:16px; padding:12px;")
        btn.clicked.connect(self.do_export)
        lay.addWidget(btn)
        btn_back = QPushButton("返回首页")
        btn_back.clicked.connect(app.show_home)
        lay.addWidget(btn_back)
        lay.addStretch(1)

    def do_export(self):
        try:
            out = export_service.export_study_package(
                self.app.db, self.app.employee_code(), self.app.dirs.exports)
        except AppError as e:
            warn(self, str(e))
            return
        info(self, f"导出成功：\n{out}\n\n请把该文件交给联络员。")
        self.app.show_home()
