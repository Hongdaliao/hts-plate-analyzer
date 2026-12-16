# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""在内嵌 WebEngine 里渲染 plotly 图（本地 HTML，不联网、不开端口）。"""
from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QVBoxLayout, QWidget

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    WEB_OK = True
except Exception:  # noqa: BLE001
    QWebEngineView = None
    WEB_OK = False

from . import theme


def fig_html(fig, height: int = 360) -> str:
    """把 plotly Figure 包成一个浅色主题的独立 HTML。"""
    fig = fig.update_layout(
        height=height,
        margin=dict(l=52, r=18, t=44, b=42),
        paper_bgcolor=theme.SURFACE,
        plot_bgcolor=theme.SURFACE,
        font=dict(family="Microsoft YaHei, Segoe UI", size=12, color=theme.TEXT),
        title_font=dict(size=13, color=theme.TEXT),
    )
    body = fig.to_html(include_plotlyjs="inline", full_html=False,
                       config={"displayModeBar": False, "responsive": True})
    return f"""<!doctype html><html><head><meta charset="utf-8">
<style>html,body{{margin:0;padding:0;background:{theme.SURFACE};overflow:hidden;}}</style>
</head><body>{body}</body></html>"""


class PlotView(QWidget):
    """包装 QWebEngineView；WEB_OK 为 False 时退化成一个提示条。"""

    def __init__(self, height: int = 360, parent=None):
        super().__init__(parent)
        self._height = height
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.setMinimumHeight(height)
        self._tmpdir = os.path.join(tempfile.gettempdir(), "hts_client_preview")
        os.makedirs(self._tmpdir, exist_ok=True)
        self._seq = 0
        if WEB_OK:
            self.view = QWebEngineView(self)
            self.view.setMinimumHeight(height)
            lay.addWidget(self.view)
            self._fallback = None
        else:
            self.view = None
            from PySide6.QtWidgets import QLabel
            self._fallback = QLabel("当前环境缺少 QtWebEngine，图表不可用。")
            self._fallback.setObjectName("Hint")
            lay.addWidget(self._fallback)

    def show_fig(self, fig, height: int | None = None):
        if not WEB_OK:
            return
        h = int(height or self._height)
        self._seq += 1
        path = os.path.join(self._tmpdir, f"fig_{os.getpid()}_{self._seq}.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(fig_html(fig, h))
        self.view.setHtml(fig_html(fig, h), QUrl.fromLocalFile(path))

    def clear(self):
        if WEB_OK:
            self.view.setHtml("<html><body style='background:#fff'></body></html>")
