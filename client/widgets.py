# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""可复用的小组件。"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QSizePolicy, QTableView, QVBoxLayout, QWidget)

from . import theme


# ---------------------------------------------------------------- 基础容器
class Card(QFrame):
    """白底圆角卡片，自带内边距、垂直布局与柔和投影。

    投影用 QGraphicsDropShadowEffect 实现（QSS 不支持 box-shadow）。
    alpha 很低 + 模糊较大，靠 1px 边框打底，投影只做轻微的"浮起"感。
    """

    def __init__(self, spacing: int = 12, margins=(18, 16, 18, 16), parent=None,
                 shadow: bool = True):
        super().__init__(parent)
        self.setObjectName("Card")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(*margins)
        self._lay.setSpacing(spacing)
        if shadow:
            from PySide6.QtGui import QColor
            from PySide6.QtWidgets import QGraphicsDropShadowEffect
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(18)
            eff.setXOffset(0)
            eff.setYOffset(3)
            eff.setColor(QColor(23, 32, 54, 18))
            self.setGraphicsEffect(eff)

    def body(self) -> QVBoxLayout:
        return self._lay

    def add(self, w: QWidget):
        self._lay.addWidget(w)
        return w


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("HLine")
    f.setFrameShape(QFrame.HLine)
    f.setFixedHeight(1)
    return f


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def section(title: str, hint: str = "") -> QWidget:
    """小标题 + 可选说明。"""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(2)
    lay.addWidget(label(title, "SectionTitle"))
    if hint:
        lay.addWidget(label(hint, "Hint", wrap=True))
    return w


# ---------------------------------------------------------------- 页面标题
class PageHeader(QWidget):
    def __init__(self, index: int, title: str, hint: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(10)
        step = label(f"{index:02d}", "VersionChip")
        row.addWidget(step, 0, Qt.AlignVCenter)
        row.addWidget(label(title, "H1"))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(label(hint, "H1Hint", wrap=True))


# ---------------------------------------------------------------- 指标块
class Stat(QFrame):
    """一个数值 + 标签，用于关键结论展示。"""

    def __init__(self, caption: str = "", value: str = "—",
                 tone: str = "default", parent=None):
        super().__init__(parent)
        self.setObjectName("Stat")
        self.setStyleSheet(
            f"#Stat{{background:{theme.SUNKEN};"
            f"border:1px solid {theme.BORDER};border-radius:8px;}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(4)
        self._cap = QLabel(caption)
        self._cap.setStyleSheet(
            f"color:{theme.TEXT_MUTED};font-size:11px;font-weight:600;border:none;")
        self._val = QLabel(value)
        self._val.setStyleSheet(
            f"font-family:{theme.MONO};font-size:20px;font-weight:700;"
            f"border:none;color:{theme.TEXT};")
        lay.addWidget(self._cap)
        lay.addWidget(self._val)
        self._tones = {
            "default": theme.TEXT, "accent": theme.ACCENT_TEXT,
            "ok": theme.OK, "warn": theme.WARN, "danger": theme.DANGER,
        }
        self.set_tone(tone)

    def set_value(self, value: str, tone: Optional[str] = None):
        self._val.setText(value)
        if tone:
            self.set_tone(tone)

    def set_tone(self, tone: str):
        self._val.setStyleSheet(
            f"font-family:{theme.MONO};font-size:20px;font-weight:600;"
            f"border:none;color:{self._tones.get(tone, theme.TEXT)};")


def stat_row(items) -> QWidget:
    """items: [(caption, value, tone)]，横向等宽排列。"""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    for cap, val, tone in items:
        s = Stat(cap, val, tone)
        s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay.addWidget(s)
    return w


# ---------------------------------------------------------------- DataFrame
class DataFrameModel(QAbstractTableModel):
    """只读表格模型；数值右对齐，命中行浅色底。"""

    def __init__(self, df: Optional[pd.DataFrame] = None, max_rows: int = 5000,
                 parent=None):
        super().__init__(parent)
        self._df = df if df is not None else pd.DataFrame()
        self._max = max_rows
        self._mono = QFont("Cascadia Mono")
        self._mono.setStyleHint(QFont.Monospace)
        self._mono.setPointSize(9)
        self._hit_bg = QColor(theme.OK_SOFT)
        self._alt_bg = QColor(theme.SUNKEN)
        self._bad_fg = QColor(theme.DANGER)

    @property
    def df(self) -> pd.DataFrame:
        return self._df

    def set_df(self, df: pd.DataFrame):
        self.beginResetModel()
        self._df = df if df is not None else pd.DataFrame()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else min(len(self._df), self._max)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df.columns)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal:
            return str(self._df.columns[section])
        return str(section + 1)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        idx = index.row()
        if idx >= len(self._df):
            return None
        row = self._df.iloc[idx]
        col = self._df.columns[index.column()]
        val = row[col]
        if role == Qt.DisplayRole:
            return self._fmt(val)
        if role == Qt.TextAlignmentRole:
            if isinstance(val, (int, float, np.integer, np.floating)) and not isinstance(val, bool):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.FontRole and isinstance(val, (int, float, np.floating)):
            return self._mono
        if role == Qt.BackgroundRole:
            if "is_hit" in self._df.columns and bool(row.get("is_hit")):
                return self._hit_bg
            if idx % 2:
                return self._alt_bg
        if role == Qt.ForegroundRole:
            if isinstance(val, (int, float, np.floating)) and not np.isnan(val):
                if val < -1e6:
                    return self._bad_fg
            if col == "Z_Prime" and isinstance(val, (int, float)) and val < 0.5:
                return self._bad_fg
        if role == Qt.ToolTipRole:
            return self._fmt(val) if len(str(val)) > 18 else None
        return None

    @staticmethod
    def _fmt(val) -> str:
        if val is None:
            return ""
        if isinstance(val, float):
            if np.isnan(val):
                return "—"
            if val == int(val) and abs(val) < 1e6:
                return f"{val:,.0f}"
            if abs(val) < 0.01 or abs(val) >= 1e5:
                return f"{val:.3g}"
            return f"{val:,.3f}"
        if isinstance(val, (np.integer,)):
            return f"{int(val):,}"
        if isinstance(val, np.floating):
            return DataFrameModel._fmt(float(val))
        if isinstance(val, bool):
            return "是" if val else "否"
        return str(val)


class DataTable(QTableView):
    """带标准配置的只读表。"""

    def __init__(self, df: Optional[pd.DataFrame] = None, parent=None,
                 max_rows: int = 5000):
        super().__init__(parent)
        self.model_ = DataFrameModel(df, max_rows, self)
        self.setModel(self.model_)
        self.setAlternatingRowColors(False)
        self.setSelectionBehavior(QTableView.SelectRows)
        self.setSelectionMode(QTableView.ExtendedSelection)
        self.setEditTriggers(QTableView.NoEditTriggers)
        self.setSortingEnabled(False)
        self.verticalHeader().setDefaultSectionSize(28)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.setShowGrid(False)
        self.setWordWrap(False)

    def set_df(self, df: pd.DataFrame):
        self.model_.set_df(df)
        self.resizeColumnsToContents()

    def df(self) -> pd.DataFrame:
        return self.model_.df

    def selected_rows_df(self) -> pd.DataFrame:
        rows = sorted({i.row() for i in self.selectionModel().selectedRows()})
        df = self.model_.df
        return df.iloc[rows] if rows else df.iloc[0:0]


# ---------------------------------------------------------------- 步骤按钮
class StepButton(QFrame):
    """左侧步骤条的一行：数字徽章 + 标题，按状态着色。

    用 QFrame + 内部 QLabel 组合而不是纯 QPushButton，
    这样数字徽章能画成圆形并随状态换色（QSS 做不到文本内的双色）。
    整行响应点击与悬停。
    """

    clicked = Signal(int)

    def __init__(self, index: int, title: str, parent=None):
        super().__init__(parent)
        self._i = index
        self._title = title
        self._badge = ""
        self._state = "todo"
        self.setObjectName("StepFrame")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(title)
        self.setAttribute(Qt.WA_StyledBackground, True)

        from PySide6.QtWidgets import QHBoxLayout, QLabel
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 8, 8)
        row.setSpacing(10)
        self._num = QLabel(str(index + 1))
        self._num.setObjectName("StepBadge")
        self._num.setAlignment(Qt.AlignCenter)
        row.addWidget(self._num)
        self._lb = QLabel(title)
        self._lb.setObjectName("StepTitle")
        row.addWidget(self._lb, 1)
        self._mark = QLabel("")
        self._mark.setStyleSheet("font-size:11px;")
        row.addWidget(self._mark)

        self._titles = [self._num, self._lb]
        self.set_state("todo")

    # ---- 让整行可点击 + 悬停反馈 ----
    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(self._i)
        super().mousePressEvent(ev)

    def enterEvent(self, ev):
        self.setProperty("hover", "true")
        self._repolish()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self.setProperty("hover", "false")
        self._repolish()
        super().leaveEvent(ev)

    def _repolish(self):
        self.style().unpolish(self)
        self.style().polish(self)

    def set_title(self, title: str, badge: str = ""):
        self._title = title
        self._badge = badge
        self._lb.setText(title)
        self._mark.setText(badge)

    def set_state(self, state: str):
        self._state = state
        mark = {"done": "✓", "current": "", "todo": ""}.get(state, "")
        self._mark.setText(mark or self._badge)
        self._mark.setStyleSheet(
            "font-size:12px;font-weight:700;color:%s;"
            % (theme.OK if state == "done" else theme.TEXT_FAINT))
        for w in self._titles:
            w.setProperty("state", state)
            w.style().unpolish(w)
            w.style().polish(w)
        self.setProperty("state", "" if state != "current" else "current")
        self.style().unpolish(self)
        self.style().polish(self)
