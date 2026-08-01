# -*- coding: utf-8 -*-
"""轻量折线图（QPainter 绘制，无第三方依赖）：个人曲线用。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class LineChartWidget(QWidget):
    """绘制一组 (label, value) 折线，value 0-100 自动归一。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._points: list[tuple[str, float | None]] = []
        self._title = ""
        self.setMinimumHeight(160)

    def set_data(self, title: str, points: list[tuple[str, float | None]]):
        self._title = title
        self._points = points
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#ffffff"))
        p.setPen(QPen(QColor("#333333")))
        p.drawText(8, 18, self._title)
        pts = [(lbl, v) for lbl, v in self._points if v is not None]
        left, top, bottom = 36, 28, h - 22
        # 坐标轴
        p.setPen(QPen(QColor("#cccccc")))
        p.drawLine(left, top, left, bottom)
        p.drawLine(left, bottom, w - 8, bottom)
        for pct in (0, 50, 100):
            y = bottom - (bottom - top) * pct / 100
            p.drawLine(left - 3, y, w - 8, y)
            p.drawText(2, int(y) + 4, str(pct))
        if len(pts) >= 2:
            step = (w - left - 16) / (len(pts) - 1)
            p.setPen(QPen(QColor("#4472C4"), 2))
            prev = None
            for i, (_, v) in enumerate(pts):
                x = left + i * step
                y = bottom - (bottom - top) * max(0, min(100, v)) / 100
                if prev:
                    p.drawLine(int(prev[0]), int(prev[1]), int(x), int(y))
                prev = (x, y)
            p.setPen(QPen(QColor("#4472C4"), 5))
            for i, (_, v) in enumerate(pts):
                x = left + i * step
                y = bottom - (bottom - top) * max(0, min(100, v)) / 100
                p.drawPoint(int(x), int(y))
            if pts:
                p.setPen(QPen(QColor("#666666")))
                p.drawText(int(left), h - 6, pts[0][0])
                p.drawText(int(left + (len(pts) - 1) * step) - 40, h - 6, pts[-1][0])
        elif not pts:
            p.setPen(QPen(QColor("#999999")))
            p.drawText(left + 8, (top + bottom) // 2, "暂无数据")
        p.end()
