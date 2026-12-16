# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""① 导入板数据。"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QSplitter, QVBoxLayout,
                               QWidget)

from .. import theme
from ..plate_view import PlateHeatmap
from ..state import list_plate_files
from ..widgets import (Card, DataTable, hline, label, section, stat_row)
from ..workers import ParseJob
from . import Page

class ImportPage(Page):
    INDEX = 0

    def __init__(self, win):
        super().__init__(win, "导入板数据",
                         "一个文件 = 一块板。支持 EnVision 等酶标仪导出的 CSV / TXT / Excel，"
                         "自动识别 96 / 384 / 1536 等板型的数值矩阵（8×12 / 16×24 / 32×48），"
                         "取识别到的第一个数值块。")
        self._job = None

        # ---------------- 选择来源
        src = Card()
        src.add(section("数据来源"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.ed_folder = QLineEdit()
        self.ed_folder.setPlaceholderText("点「浏览…」选择板数据文件夹，或直接粘贴路径")
        self.ed_folder.returnPressed.connect(self.scan_folder)
        btn_folder = QPushButton("浏览…")
        btn_folder.clicked.connect(self.choose_folder)
        btn_scan = QPushButton("扫描文件夹")
        btn_scan.clicked.connect(self.scan_folder)
        row.addWidget(self.ed_folder, 1)
        row.addWidget(btn_folder)
        row.addWidget(btn_scan)
        src.body().addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.ed_files = QLineEdit()
        self.ed_files.setPlaceholderText("或直接选择若干板文件（可多选）")
        self.ed_files.setReadOnly(True)
        btn_files = QPushButton("选择文件…")
        btn_files.clicked.connect(self.choose_files)
        row2.addWidget(self.ed_files, 1)
        row2.addWidget(btn_files)
        src.body().addLayout(row2)

        opts = QHBoxLayout()
        opts.setSpacing(18)
        self.ck_dup = QCheckBox("剔除读数完全相同的重复板文件")
        self.ck_dup.setChecked(True)
        self.ck_dup.setToolTip("同一块板被导出成多个文件时，避免重复统计")
        opts.addWidget(self.ck_dup)
        opts.addStretch(1)
        self.lb_count = label("", "Hint")
        opts.addWidget(self.lb_count)
        self.btn_parse = QPushButton("解析板文件")
        self.btn_parse.setProperty("variant", "primary")
        self.btn_parse.setStyleSheet(theme.PRIMARY_BTN)
        self.btn_parse.clicked.connect(self.start_parse)
        opts.addWidget(self.btn_parse)
        src.body().addLayout(opts)

        # 进度条（只在解析时出现）
        self.prog_wrap = QWidget()
        pl = QVBoxLayout(self.prog_wrap)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(4)
        self.prog = QProgressBar()
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(8)
        self.lb_prog = label("", "Hint")
        pl.addWidget(self.prog)
        pl.addWidget(self.lb_prog)
        self.prog_wrap.setVisible(False)
        src.body().addWidget(self.prog_wrap)

        # 格式指引（折叠式说明）
        self.lb_guide = label(
            "文件要求：.csv / .txt / .xlsx / .xls ｜ 前面允许有仪器元数据行 ｜ "
            "板尺寸自动识别（96: 8×12 / 384: 16×24 / 1536: 32×48，也支持其它行列）｜ "
            "数值带千分位逗号或分号分隔时请先另存为标准 CSV",
            "Hint", wrap=True)
        src.body().addWidget(self.lb_guide)

        self.add(src)

        # ---------------- 结果摘要
        self.stat_wrap = QWidget()
        sl = QVBoxLayout(self.stat_wrap)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(stat_row([
            ("已解析板数", "—", "accent"),
            ("板尺寸", "—", "default"),
            ("孔位总数", "—", "default"),
            ("失败文件", "—", "default"),
        ]))
        self.stats = self.stat_wrap.findChildren(QWidget)
        self.add(self.stat_wrap)

        # ---------------- 列表 + 预览
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        left = Card()
        head = QHBoxLayout()
        head.addWidget(section("板文件清单"))
        head.addStretch(1)
        left.body().addLayout(head)
        self.tbl = DataTable(max_rows=20000)
        self.tbl.setMinimumHeight(300)
        self.tbl.selectionModel().selectionChanged.connect(self._on_select)
        left.body().addWidget(self.tbl, 1)
        left.body().addWidget(label("点选一行可预览该板的原始读数与元数据", "Faint"))
        split.addWidget(left)

        right = Card()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(section("选中板预览"))
        top.addStretch(1)
        self.cb_view = QComboBox()
        theme.style_combo(self.cb_view)
        self.cb_view.addItems(["原始读数热图", "元数据"])
        self.cb_view.currentIndexChanged.connect(self._refresh_preview)
        top.addWidget(self.cb_view)
        right.body().addLayout(top)

        self.heat = PlateHeatmap()
        right.body().addWidget(self.heat, 1)

        self.tbl_meta = DataTable(max_rows=200)
        self.tbl_meta.setVisible(False)
        right.body().addWidget(self.tbl_meta, 1)
        split.addWidget(right)

        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 4)
        split.setSizes([620, 520])
        self.split = split
        self.add(split)

        self.card_warn = Card()
        self.lb_warn = label("", "Hint", wrap=True)
        self.card_warn.add(self.lb_warn)
        self.card_warn.setVisible(False)
        self.add(self.card_warn)
        self.add_stretch()

        self._sync_count()

    # ------------------------------------------------------------ 工具
    def _sync_count(self):
        folder = self.ed_folder.text().strip()
        files = list_plate_files(folder)
        if files:
            self.lb_count.setText(f"文件夹内识别到 {len(files)} 个板文件")
        elif folder:
            self.lb_count.setText("该文件夹内没有可识别的板文件")
        else:
            self.lb_count.setText("")

    # ------------------------------------------------------------ 选择
    def choose_folder(self):
        start = self.ed_folder.text().strip() or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "选择板数据文件夹", start)
        if folder:
            self.ed_folder.setText(folder)
            self._sync_count()
            self.start_parse()

    def choose_files(self):
        start = self.ed_folder.text().strip() or os.path.expanduser("~")
        files, _ = QFileDialog.getOpenFileNames(
            self, "选择板数据文件", start,
            "板数据文件 (*.csv *.txt *.xlsx *.xls);;所有文件 (*.*)")
        if files:
            self.ed_files.setText(f"已选 {len(files)} 个文件")
            self._pending_paths = files
            self.ed_folder.setText(os.path.dirname(files[0]))
            self._sync_count()
            self.start_parse()

    def scan_folder(self):
        """只扫描不解析，用于确认文件夹里有东西。"""
        folder = self.ed_folder.text().strip()
        files = list_plate_files(folder)
        self._sync_count()
        if not files:
            QMessageBox.warning(self, "没有找到文件",
                                f"文件夹内没有 .csv / .txt / .xlsx / .xls 文件：\n{folder}")
            return
        self.start_parse()

    # ------------------------------------------------------------ 解析
    def start_parse(self):
        if self._job is not None and self._job.isRunning():
            return
        paths = getattr(self, "_pending_paths", None)
        if not paths:
            paths = list_plate_files(self.ed_folder.text().strip())
        if not paths:
            QMessageBox.warning(self, "没有文件", "请先选择一个包含板文件的文件夹。")
            return
        self._pending_paths = None
        self.btn_parse.setEnabled(False)
        self.btn_parse.setText("解析中…")
        self.prog_wrap.setVisible(True)
        self.prog.setRange(0, 100)
        self.prog.setValue(0)
        self.lb_prog.setText(f"待解析 {len(paths)} 个文件")
        self.win.set_status("正在解析板文件…")

        self._job = ParseJob(paths, self.ck_dup.isChecked(), self)
        self._job.progressed.connect(self._on_progress)
        self._job.finished_ok.connect(self._on_done)
        self._job.failed.connect(self._on_fail)
        self._job.start()

    def _on_progress(self, done: int, total: int, name: str):
        pct = int(100 * done / max(1, total))
        self.prog.setValue(pct)
        self.lb_prog.setText(f"{done}/{total}　{name}")

    def _on_done(self, plates, errors, dup_info):
        s = self.session
        s.plates = plates
        s.parse_errors = errors
        s.dup_info = dup_info
        s.result = None
        self.btn_parse.setEnabled(True)
        self.btn_parse.setText("解析板文件")
        self.prog.setValue(100)
        self.lb_prog.setText(f"完成：{len(plates)} 块板")
        self.win.set_status(f"已导入 {len(plates)} 块板")
        self.refresh()
        self.changed.emit()

    def _on_fail(self, msg: str):
        self.btn_parse.setEnabled(True)
        self.btn_parse.setText("解析板文件")
        self.prog_wrap.setVisible(False)
        QMessageBox.critical(self, "解析失败", msg)

    # ------------------------------------------------------------ 展示
    def on_enter(self):
        self.refresh()

    def refresh(self):
        s = self.session
        if not s.plates:
            return
        rows = []
        for p in s.plates:
            v = p.matrix.to_numpy(dtype="float64")
            finite = v[np.isfinite(v)]
            rows.append({
                "plate_id": p.plate_id,
                "文件名": os.path.basename(p.source_path),
                "尺寸": f"{p.n_rows}×{p.n_cols}",
                "格式": p.plate_format,
                "孔数": int(p.n_rows * p.n_cols),
                "中位数": float(np.median(finite)) if finite.size else np.nan,
                "最小": float(np.min(finite)) if finite.size else np.nan,
                "最大": float(np.max(finite)) if finite.size else np.nan,
                "数值块": len(p.block_titles),
            })
        df = pd.DataFrame(rows)
        self.tbl.set_df(df)
        self.tbl.setColumnWidth(0, 190)
        self.tbl.setColumnWidth(1, 240)

        n_rows, n_cols = s.n_rows, s.n_cols
        from ..widgets import Stat
        chips = self.stat_wrap.findChildren(Stat)
        if len(chips) >= 4:
            chips[0].set_value(f"{len(s.plates)}", "accent")
            chips[1].set_value(f"{n_rows}×{n_cols}")
            chips[2].set_value(f"{n_rows * n_cols * len(s.plates):,}")
            chips[3].set_value(f"{len(s.parse_errors)}",
                               "danger" if s.parse_errors else "ok")

        notes = []
        if s.parse_errors:
            notes.append("解析失败：" + "；".join(s.parse_errors[:5]))
        if s.dup_info:
            pairs = "；".join(f"{a} ≡ {b}" for a, b in s.dup_info[:6])
            notes.append(f"剔除重复板 {len(s.dup_info)} 组：{pairs}")
        self.card_warn.setVisible(bool(notes))
        self.lb_warn.setText("\n".join(notes))
        self.lb_warn.setStyleSheet(
            f"color:{theme.WARN};font-size:12px;" if not s.parse_errors else
            f"color:{theme.DANGER};font-size:12px;")

        if self.tbl.model().rowCount() and not self.tbl.selectionModel().hasSelection():
            self.tbl.selectRow(0)
        self._refresh_preview()

    def _on_select(self, *_):
        self._refresh_preview()

    def _selected_plate(self):
        df = self.tbl.selected_rows_df()
        if df.empty:
            return None
        return self.session.plate_by_id(str(df.iloc[0]["plate_id"]))

    def _refresh_preview(self):
        pl = self._selected_plate()
        if pl is None:
            return
        if self.cb_view.currentIndex() == 0:
            self.heat.setVisible(True)
            self.tbl_meta.setVisible(False)
            self.heat.set_matrix(pl.matrix, f"{pl.plate_id} · 原始读数")
        else:
            self.heat.setVisible(False)
            self.tbl_meta.setVisible(True)
            meta = pd.DataFrame([{"项目": k, "值": v}
                                 for k, v in (pl.metadata or {}).items()])
            if meta.empty:
                meta = pd.DataFrame([{"项目": "（无元数据）", "值": ""}])
            self.tbl_meta.set_df(meta)
            self.tbl_meta.setColumnWidth(0, 200)
