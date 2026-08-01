# -*- coding: utf-8 -*-
"""员工端入口：财务考试训练器。

运行：python -m app.employee_ui.main
打包：PyInstaller 生成 财务考试训练器.exe
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QScrollArea, QStackedWidget

from app.common.constants import EMPLOYEE_APP_NAME
from app.common.log import get_logger
from app.common.paths import default_dirs
from app.repositories.db import open_employee_db
from app.services import employee_service


class EmployeeApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.dirs = default_dirs()
        self.log = get_logger("employee", self.dirs.logs)
        self.db = open_employee_db(self.dirs.employee_db)
        self.setWindowTitle(EMPLOYEE_APP_NAME)
        self.resize(860, 640)
        self.stack = QStackedWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.stack)
        self.setCentralWidget(scroll)

        if employee_service.get_profile(self.db):
            self.show_home()
        else:
            self._show_setup()

    # ------------------------------------------------------------- 导航

    def _replace(self, widget):
        old = self.stack.currentWidget()
        self.stack.addWidget(widget)
        self.stack.setCurrentWidget(widget)
        if old:
            self.stack.removeWidget(old)
            old.deleteLater()

    def _show_setup(self):
        from app.employee_ui.pages import SetupPage
        self._replace(SetupPage(self))

    def show_home(self):
        from app.employee_ui.pages import HomePage
        page = HomePage(self)
        self._replace(page)
        page.refresh()

    def start_training(self, task):
        from app.employee_ui.pages import TrainPage
        self._replace(TrainPage(self, task))

    def start_simulation(self):
        from app.employee_ui.pages import SimulationPage
        self._replace(SimulationPage(self))

    def show_simulation_result(self, result):
        from app.employee_ui.pages import SimulationResultPage
        self._replace(SimulationResultPage(self, result))

    def show_session_summary(self, session_id, task):
        from app.employee_ui.pages import SessionSummaryPage
        self._replace(SessionSummaryPage(self, session_id, task))

    def show_free(self):
        from app.employee_ui.pages import FreeTrainPage
        self._replace(FreeTrainPage(self))

    def show_free_session(self, session, questions):
        from app.employee_ui.pages import FreeSessionPage
        self._replace(FreeSessionPage(self, session, questions))

    def show_curves(self):
        from app.employee_ui.pages import CurvesPage
        self._replace(CurvesPage(self))

    def show_achievements(self):
        from app.employee_ui.pages import AchievementsPage
        self._replace(AchievementsPage(self))

    def show_export(self):
        from app.employee_ui.pages import ExportPage
        self._replace(ExportPage(self))

    def employee_code(self) -> str:
        profile = employee_service.get_profile(self.db)
        return profile["employee_code"] if profile else ""

    # ------------------------------------------------------------- 关闭保护

    def closeEvent(self, event):
        """软件可以关闭，但关闭不等于完成：未完成场次落库保留。"""
        from app.services import session_service
        session = session_service.find_unfinished_session(self.db, self.employee_code())
        if session:
            session_service.pause_session(self.db, session["session_id"])
            self.log.info("退出时保留未完成场次 %s", session["session_id"])
        self.db.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    win = EmployeeApp()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
