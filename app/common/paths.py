# -*- coding: utf-8 -*-
"""运行目录管理：员工端/汇总端各自的数据、导出、日志目录（PRD 22.3）。支持中文路径。"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def app_root() -> Path:
    """程序所在目录（打包后为 exe 同级目录，开发时为项目根目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


class RuntimeDirs:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else app_root()
        self.data = self.root / "data"
        self.exports = self.root / "exports"
        self.imports = self.root / "imports"
        self.logs = self.root / "logs"
        self.templates = self.root / "templates"
        for d in (self.data, self.exports, self.imports, self.logs):
            d.mkdir(parents=True, exist_ok=True)

    @property
    def employee_db(self) -> Path:
        return self.data / "employee.db"

    @property
    def admin_db(self) -> Path:
        return self.data / "admin.db"


def default_dirs() -> RuntimeDirs:
    return RuntimeDirs()
