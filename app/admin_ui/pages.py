# -*- coding: utf-8 -*-
"""汇总端页面（PRD 6.2）：首页看板 / 人员名单 / 题库管理 / 模拟配置 /
数据导入 / 人员明细 / 日报生成。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from app.common.enums import (
    PHASE_LABELS, READINESS_LABELS, RISK_LABELS, TASK_STATUS_LABELS,
)
from app.common.errors import AppError
from app.services import (
    import_service, report_service, roster_service, summary_service,
    training_plan_service,
)
from app.services.question_bank_service import (
    build_bank_pkg, current_bank_info, import_bank_to_db, read_standard_bank,
)


def info(parent, text):
    QMessageBox.information(parent, "提示", text)


def warn(parent, text):
    QMessageBox.warning(parent, "提示", text)


def _fill_table(table: QTableWidget, headers: list[str], rows: list[list]):
    table.setRowCount(len(rows))
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            table.setItem(i, j, QTableWidgetItem("" if val is None else str(val)))
    table.horizontalHeader().setStretchLastSection(True)


# ---------------------------------------------------------------- 首页看板

class DashboardPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.lay = QVBoxLayout(self)

    def refresh(self):
        while self.lay.count():
            item = self.lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        dash = summary_service.dashboard(self.app.db)
        self.lay.addWidget(QLabel(f"<h2>训练看板（{dash['task_date'] or '暂无数据'}）</h2>"))
        self.lay.addWidget(QLabel(
            f"<p style='font-size:16px'>应收 <b>{dash['expected']}</b> 人　"
            f"实收 <b>{dash['received']}</b> 人　"
            f"未提交 <b style='color:#C0504D'>{dash['not_submitted_count']}</b> 人　"
            f"未达标 <b style='color:#C0504D'>{dash['unqualified_count']}</b> 人　"
            f"连续满分 <b style='color:#2E7D32'>{dash['full_score_count']}</b> 人</p>"))
        rows = []
        for s in dash["snapshots"]:
            rows.append([s["employee_code"], s["task_date"],
                         TASK_STATUS_LABELS.get(s["task_status"], s["task_status"]),
                         s["overdue_count"], s["current_wrong_count"],
                         s["recent_simulation_score"], s["consecutive_full_score_count"],
                         s["free_training_question_count"]])
        self.table = QTableWidget()
        _fill_table(self.table,
                    ["编号", "日期", "今日状态", "逾期", "当前错题", "最近模拟", "连续满分", "自由训练"],
                    rows)
        self.lay.addWidget(self.table)
        btn = QPushButton("刷新")
        btn.clicked.connect(self.refresh)
        self.lay.addWidget(btn)


# ---------------------------------------------------------------- 人员名单

class RosterPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        btn = QPushButton("导入人员名单 Excel")
        btn.clicked.connect(self.import_roster)
        row.addWidget(btn)
        row.addWidget(QLabel("单位筛选："))
        self.company = QLineEdit()
        self.company.setPlaceholderText("留空显示全部")
        row.addWidget(self.company)
        row.addWidget(QLabel("状态筛选："))
        self.status = QComboBox()
        for label, val in (("全部", ""), ("未提交", "not_submitted"), ("未完成", "not_completed"),
                           ("未达标", "completed"), ("已达标", "qualified")):
            self.status.addItem(label, val)
        row.addWidget(self.status)
        btn_f = QPushButton("查询")
        btn_f.clicked.connect(self.refresh)
        row.addWidget(btn_f)
        lay.addLayout(row)
        self.table = QTableWidget()
        lay.addWidget(self.table)
        self.refresh()

    def import_roster(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择名单 Excel", "", "Excel (*.xlsx)")
        if not path:
            return
        try:
            result = roster_service.import_roster(self.app.db, path)
        except AppError as e:
            warn(self, str(e))
            return
        info(self, f"名单导入成功：{result['imported']} 人。")
        self.refresh()

    def refresh(self):
        people = summary_service.people_table(self.app.db, company=self.company.text().strip(),
                                              status=self.status.currentData())
        rows = [[p["employee_code"], p["employee_name"], p["company_name"],
                 "是" if p["submitted"] else "否",
                 TASK_STATUS_LABELS.get(p["task_status"], p["task_status"]),
                 p["current_wrong_count"], p["recent_simulation_score"],
                 p["consecutive_full_score"], RISK_LABELS.get(p["risk_flag"], ""),
                 p["risk_reasons"]] for p in people]
        _fill_table(self.table, ["编号", "姓名", "单位", "已提交", "今日状态", "当前错题",
                                 "最近模拟", "连续满分", "风险", "风险原因"], rows)


# ---------------------------------------------------------------- 题库管理

class BankPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        self.info_label = QLabel()
        lay.addWidget(self.info_label)
        btn = QPushButton("导入正式题库 Excel（标准虚拟题库表）")
        btn.clicked.connect(self.import_bank)
        lay.addWidget(btn)
        btn_pkg = QPushButton("生成统一题库包 question_bank.pkg")
        btn_pkg.clicked.connect(self.make_pkg)
        lay.addWidget(btn_pkg)
        self.report = QTextEdit()
        self.report.setReadOnly(True)
        lay.addWidget(self.report)
        self.refresh()

    def refresh(self):
        bank = current_bank_info(self.app.db)
        if bank:
            self.info_label.setText(
                f"当前题库：{bank['bank_name']}（版本 {bank['bank_version']}）　"
                f"共 {bank['total_questions']} 题：单选 {bank['single_count']} / "
                f"多选 {bank['multi_count']} / 判断 {bank['judge_count']}　"
                f"导入时间 {bank['published_at']}")
        else:
            self.info_label.setText("尚未导入题库。")

    def import_bank(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择题库 Excel", "", "Excel (*.xlsx)")
        if not path:
            return
        try:
            qs, report = read_standard_bank(path)
        except AppError as e:
            warn(self, str(e))
            return
        if not report.ok:
            self.report.setText(report.to_text())
            warn(self, f"题库校验未通过，共 {len(report.issues)} 条问题，详见检查报告。未导入。")
            return
        version = f"v{__import__('datetime').datetime.now():%Y%m%d%H%M}"
        info_ = import_bank_to_db(self.app.db, qs, Path(path).stem, Path(path).name, version)
        self.report.setText(report.to_text())
        info(self, f"题库导入成功：{info_['total_questions']} 题，版本 {version}。")
        self.refresh()

    def make_pkg(self):
        out_dir = QFileDialog.getExistingDirectory(self, "选择题库包保存位置")
        if not out_dir:
            return
        try:
            pkg = build_bank_pkg(self.app.db, Path(out_dir) / "question_bank.pkg")
        except AppError as e:
            warn(self, str(e))
            return
        info(self, f"题库包已生成：\n{pkg}\n\n请连同 training_plan.json 一起发给员工。")


# ---------------------------------------------------------------- 模拟配置

class SimConfigPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<h2>模拟考试配置</h2><p>限时分钟数由管理员手工设置；"
                             "员工端只读，不能修改。建议时长仅供参考。</p>"))
        form = QFormLayout()
        self.start_date = QLineEdit()
        self.start_date.setPlaceholderText("YYYY-MM-DD")
        self.exam_date = QLineEdit()
        self.exam_date.setPlaceholderText("YYYY-MM-DD")
        form.addRow("训练开始日", self.start_date)
        form.addRow("考试日期", self.exam_date)
        lay.addLayout(form)

        self.tabs = QTabWidget()
        self.phase_widgets = {}
        for phase in ("pre", "formal", "sprint"):
            w = QWidget()
            f = QFormLayout(w)
            scope = QComboBox()
            scope.addItem("全题库模拟", "full_bank")
            scope.addItem("指定题数模拟", "custom_count")
            count = QSpinBox()
            count.setRange(1, 100000)
            count.setValue(100)
            minutes = QSpinBox()
            minutes.setRange(0, 10000)
            minutes.setSpecialValueText("未设置")
            f.addRow("模拟范围", scope)
            f.addRow("指定题数", count)
            f.addRow("限时分钟数", minutes)
            self.tabs.addTab(w, PHASE_LABELS[phase])
            self.phase_widgets[phase] = (scope, count, minutes)
        lay.addWidget(self.tabs)

        btn_suggest = QPushButton("计算建议时长（仅供参考）")
        btn_suggest.clicked.connect(self.suggest)
        lay.addWidget(btn_suggest)
        btn_save = QPushButton("保存配置并生成 training_plan.json")
        btn_save.setStyleSheet("font-size:15px; padding:8px;")
        btn_save.clicked.connect(self.save)
        lay.addWidget(btn_save)
        self.load()

    def load(self):
        db = self.app.db
        for key, widget in (("training_start_date", self.start_date),
                            ("exam_date", self.exam_date)):
            row = db.query_one("SELECT value FROM runtime_flag WHERE key=?", (key,))
            if row:
                widget.setText(row["value"])
        for phase, (scope, count, minutes) in self.phase_widgets.items():
            cfg = training_plan_service.phase_config_from_db(db, phase)
            if cfg:
                scope.setCurrentIndex(1 if cfg["question_scope"] == "custom_count" else 0)
                if cfg["custom_question_count"]:
                    count.setValue(cfg["custom_question_count"])
                if cfg["time_limit_minutes"]:
                    minutes.setValue(cfg["time_limit_minutes"])

    def suggest(self):
        bank = current_bank_info(self.app.db)
        if not bank:
            warn(self, "请先导入题库，建议时长需要按实际题量计算。")
            return
        m = training_plan_service.suggested_minutes(
            bank["single_count"], bank["multi_count"], bank["judge_count"])
        info(self, f"按当前题库（单选 {bank['single_count']} / 多选 {bank['multi_count']} / "
                   f"判断 {bank['judge_count']}）建议限时约 {m} 分钟。\n"
                   f"仅供参考，请确认后手工填入。")

    def save(self):
        db = self.app.db
        try:
            training_plan_service.set_plan_dates(db, self.start_date.text().strip(),
                                                 self.exam_date.text().strip())
            for phase, (scope, count, minutes) in self.phase_widgets.items():
                training_plan_service.save_phase_config(
                    db, phase, scope.currentData(),
                    count.value() if scope.currentData() == "custom_count" else None,
                    minutes.value() or None, "管理员")
        except AppError as e:
            warn(self, str(e))
            return
        plan = training_plan_service.plan_from_db(db)
        out, _ = QFileDialog.getSaveFileName(self, "保存训练配置", "training_plan.json",
                                             "JSON (*.json)")
        if out:
            training_plan_service.save_plan(out, plan)
            info(self, f"配置已保存并生成：\n{out}\n\n请连同 question_bank.pkg 一起发给员工。")


# ---------------------------------------------------------------- 数据导入

class ImportPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<h2>批量导入员工数据</h2><p>选择联络员收集的 .study 文件夹。</p>"))
        btn = QPushButton("选择文件夹并导入")
        btn.setStyleSheet("font-size:15px; padding:8px;")
        btn.clicked.connect(self.do_import)
        lay.addWidget(btn)
        self.result = QTextEdit()
        self.result.setReadOnly(True)
        lay.addWidget(self.result)
        self.logs_table = QTableWidget()
        lay.addWidget(QLabel("导入日志："))
        lay.addWidget(self.logs_table)
        self.refresh_logs()

    def do_import(self):
        folder = QFileDialog.getExistingDirectory(self, "选择 .study 收集文件夹")
        if not folder:
            return
        try:
            stats = import_service.import_folder(self.app.db, folder)
        except AppError as e:
            warn(self, str(e))
            return
        self.result.setText(
            f"导入完成：共 {stats['total']} 个文件\n"
            f"成功 {stats['success']}　重复 {stats['duplicate']}　损坏 {stats['broken']}　"
            f"版本不一致 {stats['version_mismatch']}　名单外 {stats['outside_roster']}\n\n"
            + "\n".join(stats["details"]))
        self.refresh_logs()
        self.app.refresh_dashboard()

    def refresh_logs(self):
        logs = summary_service.import_logs(self.app.db)
        rows = [[l["import_date"], l["folder_path"], l["total_files"], l["success_files"],
                 l["duplicate_files"], l["broken_files"], l["version_mismatch_files"]]
                for l in logs]
        _fill_table(self.logs_table,
                    ["日期", "文件夹", "总数", "成功", "重复", "损坏", "版本不一致"], rows)


# ---------------------------------------------------------------- 人员明细

class PersonDetailPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("员工编号："))
        self.code = QLineEdit()
        row.addWidget(self.code)
        btn = QPushButton("查看")
        btn.clicked.connect(self.refresh)
        row.addWidget(btn)
        lay.addLayout(row)
        self.summary_label = QLabel()
        lay.addWidget(self.summary_label)
        self.table = QTableWidget()
        lay.addWidget(self.table)

    def refresh(self):
        code = self.code.text().strip()
        if not code:
            return
        detail = summary_service.person_detail(self.app.db, code)
        s = detail["summary"] or {}
        r = detail["roster"] or {}
        self.summary_label.setText(
            f"{r.get('employee_name', '')}（{r.get('company_name', '')}）　"
            f"最近提交：{s.get('last_submit_date', '无')}　"
            f"当前错题：{s.get('current_wrong_count', 0)}　"
            f"最近模拟：{s.get('last_simulation_score', '无')}　"
            f"连续满分：{s.get('consecutive_full_score_count', 0)}　"
            f"就绪：{READINESS_LABELS.get(s.get('readiness_level', 'not_ready'), '')}　"
            f"风险：{RISK_LABELS.get(s.get('risk_flag', 'none'), '')} {s.get('risk_reasons') or ''}")
        rows = [[d["task_date"], TASK_STATUS_LABELS.get(d["task_status"], d["task_status"]),
                 d["overdue_count"], d["current_wrong_count"], d["recent_simulation_score"],
                 d["consecutive_full_score_count"], d["free_training_question_count"],
                 d["free_training_accuracy"]] for d in detail["daily"]]
        _fill_table(self.table,
                    ["日期", "状态", "逾期", "当前错题", "模拟成绩", "连续满分",
                     "自由训练题量", "自由训练正确率"], rows)


# ---------------------------------------------------------------- 日报生成

class ReportPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        btn = QPushButton("生成日报（文字 + Excel）")
        btn.setStyleSheet("font-size:15px; padding:8px;")
        btn.clicked.connect(self.generate)
        lay.addWidget(btn)
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        lay.addWidget(self.preview)

    def generate(self):
        out_dir = QFileDialog.getExistingDirectory(self, "选择日报保存位置")
        if not out_dir:
            return
        try:
            result = report_service.generate_report(self.app.db, out_dir)
        except AppError as e:
            warn(self, str(e))
            return
        self.preview.setText(result["text"])
        info(self, f"日报已生成：\n{result['txt_path']}\n{result['xlsx_path']}")
