# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""HTS 板数据分析 · 原生桌面客户端入口。

    python main.py            # 开发运行
    HTS板数据分析_客户端.exe    # 打包后的程序

设计约束：
  - 计算内核位于 htscore/，与界面层分离，便于独立测试和复用；
  - 界面为 PySide6 原生窗口，不启动 Web 服务、不占用端口、不需要账号；
  - 分析和报告均在本机完成，不上传板数据或化合物库。
"""
from __future__ import annotations

import os
import sys

# 打包后 sys._MEIPASS 为临时解包目录；开发时为本文件所在目录
BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

# 让 Windows 任务栏使用本程序图标、避免 Python 控制台图标
if os.name == "nt":
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "HTS.PlateAnalyzer.Client.1")
    except Exception:  # noqa: BLE001
        pass


def resource(*parts: str) -> str:
    for root in (getattr(sys, "_MEIPASS", ""), BASE):
        if root:
            p = os.path.join(root, *parts)
            if os.path.exists(p):
                return p
    return os.path.join(BASE, *parts)


def main() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    # 高分屏：允许按系统缩放，关闭会导致文字发虚
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("HTS板数据分析")
    app.setOrganizationName("HTS")
    app.setStyle("Fusion")

    font = QFont("Microsoft YaHei UI", 9)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)

    icon_path = resource("assets", "app.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    from client import theme
    app.setStyleSheet(theme.QSS)

    from client.main_window import MainWindow
    win = MainWindow()
    if os.path.exists(icon_path):
        win.setWindowIcon(QIcon(icon_path))
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
