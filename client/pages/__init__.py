# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""步骤页面的公共基底。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from .. import theme
from ..widgets import PageHeader


class Page(QWidget):
    """右栏页面：标题 + 可滚动内容区。"""

    changed = Signal()

    INDEX = 0

    def __init__(self, win, title: str, hint: str, scroll: bool = True):
        super().__init__(win)
        self.win = win
        self.session = win.session

        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 22)
        outer.setSpacing(14)
        outer.addWidget(PageHeader(self.INDEX + 1, title, hint))

        if scroll:
            self.scroll = QScrollArea()
            self.scroll.setWidgetResizable(True)
            self.scroll.setFrameShape(QScrollArea.NoFrame)
            self.scroll.setStyleSheet("QScrollArea{background:transparent;}"
                                      "QScrollArea>QWidget>QWidget{background:transparent;}")
            outer.addWidget(self.scroll, 1)
            self.content = QWidget()
            self.content.setStyleSheet("background:transparent;")
            self.body = QVBoxLayout(self.content)
            self.body.setContentsMargins(0, 0, 6, 0)
            self.body.setSpacing(14)
            self.scroll.setWidget(self.content)
        else:
            self.scroll = None
            self.content = QWidget()
            self.content.setStyleSheet("background:transparent;")
            self.body = QVBoxLayout(self.content)
            self.body.setContentsMargins(0, 0, 0, 0)
            self.body.setSpacing(14)
            outer.addWidget(self.content, 1)

    def add(self, w):
        self.body.addWidget(w)
        return w

    def add_stretch(self):
        self.body.addStretch(1)

    def on_enter(self):
        """页面被切到时调用。"""
