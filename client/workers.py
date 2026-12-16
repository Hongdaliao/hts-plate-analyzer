# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""后台工作线程：把耗时的计算放到子线程，通过信号回传进度与结果。

界面线程只接收信号，绝不在主线程里调用 htscore.pipeline.run，
否则窗口会假死（这是原生客户端最容易踩的坑）。
"""
from __future__ import annotations

import os
import traceback
from typing import List

from PySide6.QtCore import QObject, QThread, Signal


class _ProgressBridge(QObject):
    """htscore 的 progress 回调只接受普通函数，用它把回调转成 Qt 信号。

    pipeline 会在子线程里调用，信号跨线程发送到主线程排队处理，线程安全。
    """

    changed = Signal(float, str)

    def __call__(self, fraction, message):
        self.changed.emit(float(fraction or 0.0), str(message or ""))


class ParseJob(QThread):
    """解析板文件：逐块解析，边解析边报进度。"""

    progressed = Signal(int, int, str)     # 已完成, 总数, 当前文件名
    failed = Signal(str)
    finished_ok = Signal(list, list, list)  # plates, errors, dup_info

    def __init__(self, paths: List[str], drop_dup: bool = True, parent=None):
        super().__init__(parent)
        self.paths = list(paths)
        self.drop_dup = drop_dup

    def run(self):
        from htscore import plate_parser as P

        plates, errors = [], []
        total = len(self.paths)
        for i, path in enumerate(self.paths, 1):
            name = os.path.basename(path)
            self.progressed.emit(i - 1, total, name)
            try:
                plates.append(P.parse_plate_file(path))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{name}: {exc}")
        dup = []
        if self.drop_dup:
            try:
                plates, dup = P.dedupe(plates)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"去重失败：{exc}")
        self.progressed.emit(total, total, "完成")
        self.finished_ok.emit(plates, errors, list(dup or []))


class PreviewJob(QThread):
    """轻量预演：只做指标计算 + 命中判定，用于在运行前看到命中数。"""

    progressed = Signal(float, str)
    failed = Signal(str, str)
    finished_ok = Signal(object, object)   # df(all), sweep

    def __init__(self, cfg, plates, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.plates = list(plates)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            from htscore import hits as H
            from htscore import pipeline as PL

            if self._cancelled:
                return
            self.progressed.emit(0.25, "应用板布局…")
            tidy = PL.build_tidy(self.plates, self.cfg)
            if self._cancelled:
                return
            self.progressed.emit(0.55, "计算指标…")
            df = PL.compute(tidy, self.cfg)
            if self._cancelled:
                return
            self.progressed.emit(0.9, "统计命中…")
            sweep = H.threshold_sweep(df, self.cfg.hit_rule, "value")
            self.progressed.emit(1.0, "完成")
            self.finished_ok.emit(df, sweep)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc), traceback.format_exc())


class RunJob(QThread):
    """完整运行：调 htscore.pipeline.run，产出报告目录。"""

    progressed = Signal(float, str)
    failed = Signal(str, str)
    finished_ok = Signal(dict)

    def __init__(self, cfg, paths: List[str], parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.paths = list(paths)
        self.bridge = _ProgressBridge()
        self.bridge.changed.connect(self.progressed)

    def run(self):
        try:
            from htscore import pipeline as PL

            res = PL.run(self.cfg, self.paths, progress=self.bridge)
            self.finished_ok.emit(res)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc), traceback.format_exc())
