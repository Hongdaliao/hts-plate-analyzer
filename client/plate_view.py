# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""原生 Qt 绘制的板热图与布局预览（不依赖 Web 引擎，滚动缩放顺滑）。"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter,
                           QPen)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from htscore.layout import row_label

from . import theme

# 布局配色（科研习惯：阳性偏暖、阴性偏冷、样品中性）
STATUS_COLORS = {
    "Positive": QColor("#E08A6B"),
    "Negative": QColor("#7FA6D6"),
    "Sample": QColor("#DCE1E8"),
    "Blank": QColor("#F2F4F7"),
    "Reference": QColor("#9B8FD1"),
    "Excluded": QColor("#C9CDD4"),
}
STATUS_ORDER = {"Blank": 0, "Sample": 1, "Negative": 2, "Positive": 3, "Reference": 4}


class PlateHeatmap(QWidget):
    """把一块板的读数或孔位状态画成网格。

    mode="value"   → 连续色阶（蓝-白-红，以中位数为中心）
    mode="status"  → 按孔位状态分类着色
    """

    wellClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "value"
        self.matrix: Optional[pd.DataFrame] = None
        self.status: Optional[pd.DataFrame] = None
        self.title = ""
        self._cells: Dict[tuple, QRectF] = {}
        self._hover: Optional[tuple] = None
        self._vals: Optional[np.ndarray] = None
        self._vmin = self._vmax = 0.0
        self._mid = 0.0
        self.setMouseTracking(True)
        self.setMinimumSize(360, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    # ---------------------------------------------------------- 数据
    def set_matrix(self, matrix: pd.DataFrame, title: str = ""):
        self.mode = "value"
        self.matrix = matrix
        self.status = None
        self.title = title
        v = matrix.to_numpy(dtype="float64")
        self._vals = v
        finite = v[np.isfinite(v)]
        if finite.size:
            lo, hi = np.percentile(finite, [1, 99])
            self._mid = float(np.median(finite))
            span = max(abs(hi - self._mid), abs(self._mid - lo))
            span = span or 1.0
            self._vmin, self._vmax = self._mid - span, self._mid + span
        else:
            self._vmin, self._vmax, self._mid = 0.0, 1.0, 0.5
        self.update()

    def set_status(self, status: pd.DataFrame, title: str = ""):
        self.mode = "status"
        self.status = status
        self.matrix = None
        self.title = title
        self.update()

    # ---------------------------------------------------------- 颜色
    def _value_color(self, v: float) -> QColor:
        if not np.isfinite(v):
            return QColor("#F2F4F7")
        mid, lo, hi = self._mid, self._vmin, self._vmax
        if v >= mid:
            t = 0.0 if hi == mid else min(1.0, (v - mid) / (hi - mid))
            return _mix(QColor("#F5F6F8"), QColor("#C0392B"), t)
        t = 0.0 if mid == lo else min(1.0, (mid - v) / (mid - lo))
        return _mix(QColor("#F5F6F8"), QColor("#1F4E8C"), t)

    # ---------------------------------------------------------- 绘制
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        self._cells.clear()

        src = self.matrix if self.mode == "value" else self.status
        if src is None or src.empty:
            p.setPen(QColor(theme.TEXT_FAINT))
            p.drawText(self.rect(), Qt.AlignCenter, "暂无数据")
            return

        n_rows, n_cols = src.shape
        top = 46 if self.title else 20
        left = 26
        bottom = 22 if self.mode == "status" else 34
        right = 14
        avail_w = self.width() - left - right
        avail_h = self.height() - top - bottom
        cell = max(4.0, min(avail_w / n_cols, avail_h / n_rows))
        gw, gh = cell * n_cols, cell * n_rows

        # 标题
        if self.title:
            f = QFont(self.font())
            f.setPointSizeF(9.5)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(left, 14, gw, 22), Qt.AlignLeft | Qt.AlignVCenter,
                       self.title)
            p.setPen(QColor(theme.TEXT_MUTED))
            f2 = QFont(self.font())
            f2.setPointSizeF(8)
            p.setFont(f2)
            p.drawText(QRectF(left, 14, gw, 22), Qt.AlignRight | Qt.AlignVCenter,
                       f"{n_rows} × {n_cols}")

        # 列号（每隔 2 列标一次，避免拥挤）
        f3 = QFont(self.font())
        f3.setPointSizeF(7)
        p.setFont(f3)
        p.setPen(QColor(theme.TEXT_FAINT))
        step = 2 if n_cols >= 20 else (4 if n_cols >= 40 else 1)
        for c in range(n_cols):
            if (c + 1) % step and c != n_cols - 1:
                continue
            x = left + c * cell
            p.drawText(QRectF(x - 6, top - 15, cell + 12, 12),
                       Qt.AlignHCenter | Qt.AlignVCenter, str(c + 1))
        # 行号
        for r in range(n_rows):
            y = top + r * cell
            p.drawText(QRectF(2, y, left - 6, cell),
                       Qt.AlignRight | Qt.AlignVCenter, row_label(r))

        vals = self._vals
        for r in range(n_rows):
            for c in range(n_cols):
                rect = QRectF(left + c * cell, top + r * cell, cell - 1, cell - 1)
                self._cells[(r, c)] = rect
                if self.mode == "value":
                    col = self._value_color(float(vals[r, c]))
                else:
                    st = str(src.iloc[r, c])
                    col = STATUS_COLORS.get(st, QColor("#DCE1E8"))
                p.fillRect(rect, col)

        # hover 高亮
        if self._hover and self._hover in self._cells:
            p.setPen(QPen(QColor(theme.TEXT), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self._cells[self._hover].adjusted(-0.5, -0.5, 0.5, 0.5))

        # 细边框
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(left - 0.5, top - 0.5, gw + 1, gh + 1))

        if self.mode == "status":
            self._paint_legend(p, left, top + gh + 6, gw)
        else:
            self._paint_colorbar(p, left, top + gh + 8, gw)

    def _paint_colorbar(self, p: QPainter, x: float, y: float, w: float):
        bar = QRectF(x, y, w, 8)
        g = QLinearGradient(bar.topLeft(), bar.topRight())
        for i in range(9):
            t = i / 8
            g.setColorAt(t, self._value_color(self._vmin + t * (self._vmax - self._vmin)))
        p.fillRect(bar, QBrush(g))
        f = QFont(self.font())
        f.setPointSizeF(7)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_MUTED))
        p.drawText(QRectF(x, y + 9, 100, 14), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{self._vmin:,.2f}")
        p.drawText(QRectF(x + w / 2 - 50, y + 9, 100, 14),
                   Qt.AlignHCenter | Qt.AlignVCenter, f"中位 {self._mid:,.2f}")
        p.drawText(QRectF(x + w - 100, y + 9, 100, 14),
                   Qt.AlignRight | Qt.AlignVCenter, f"{self._vmax:,.2f}")

    def _paint_legend(self, p: QPainter, x: float, y: float, w: float):
        f = QFont(self.font())
        f.setPointSizeF(7.5)
        p.setFont(f)
        keys = ["Positive", "Negative", "Sample", "Blank", "Reference"]
        chip, gap = 9, 6
        cursor = x
        for k in keys:
            p.fillRect(QRectF(cursor, y + 2, chip, chip), STATUS_COLORS[k])
            txt = {"Positive": "阳性", "Negative": "阴性", "Sample": "样品",
                   "Blank": "空白", "Reference": "参考"}[k]
            tw = p.fontMetrics().horizontalAdvance(txt)
            p.setPen(QColor(theme.TEXT_MUTED))
            p.drawText(QRectF(cursor + chip + 4, y - 1, tw + 4, 14),
                       Qt.AlignLeft | Qt.AlignVCenter, txt)
            cursor += chip + 4 + tw + 12

    # ---------------------------------------------------------- 交互
    def _well_at(self, pos) -> Optional[tuple]:
        for key, rect in self._cells.items():
            if rect.contains(pos):
                return key
        return None

    def mouseMoveEvent(self, ev):
        hit = self._well_at(ev.position())
        if hit != self._hover:
            self._hover = hit
            self.update()
        if hit and self.matrix is not None:
            r, c = hit
            v = self.matrix.iloc[r, c]
            well = f"{row_label(r)}{c + 1}"
            QToolTip.showText(ev.globalPosition().toPoint(),
                              f"{well}   读数 {v:,.1f}", self)
        elif hit and self.status is not None:
            r, c = hit
            well = f"{row_label(r)}{c + 1}"
            QToolTip.showText(ev.globalPosition().toPoint(),
                              f"{well}   {self.status.iloc[r, c]}", self)

    def mousePressEvent(self, ev):
        hit = self._well_at(ev.position())
        if hit:
            r, c = hit
            self.wellClicked.emit(f"{row_label(r)}{c + 1}")

    def leaveEvent(self, _ev):
        if self._hover is not None:
            self._hover = None
            self.update()


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )
