# -*- coding: utf-8 -*-
"""汇总端入口：财务考试汇总器。

运行：python -m app.admin_ui.main
打包：PyInstaller 生成 财务考试汇总器.exe
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMainWindow, QTabWidget

from app.common.constants import ADMIN_APP_NAME
from app.common.log import get_logger
from app.common.paths import default_dirs
from app.repositories.db import open_admin_db


class AdminApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.dirs = default_dirs()
        self.log = get_logger("admin", self.dirs.logs)
        self.db = open_admin_db(self.dirs.admin_db)
        self.setWindowTitle(ADMIN_APP_NAME)
        self.resize(1000, 680)

        from app.admin_ui.pages import (
            BankPage, DashboardPage, ImportPage, PersonDetailPage,
            ReportPage, RosterPage, SimConfigPage,
        )
        self.dashboard = DashboardPage(self)
        tabs = QTabWidget()
        tabs.addTab(self.dashboard, "首页看板")
        tabs.addTab(RosterPage(self), "人员名单")
        tabs.addTab(BankPage(self), "题库管理")
        tabs.addTab(SimConfigPage(self), "模拟配置")
        tabs.addTab(ImportPage(self), "数据导入")
        tabs.addTab(PersonDetailPage(self), "人员明细")
        tabs.addTab(ReportPage(self), "日报生成")
        self.setCentralWidget(tabs)
        self.refresh_dashboard()

    def refresh_dashboard(self):
        self.dashboard.refresh()

    def closeEvent(self, event):
        self.db.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    win = AdminApp()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
