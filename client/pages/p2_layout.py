# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""② 板布局 / 对照。"""
from __future__ import annotations

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QRadioButton,
                               QSpinBox, QVBoxLayout, QWidget)

from htscore import layout as L

from .. import theme
from ..plate_view import PlateHeatmap
from ..widgets import Card, Stat, label, section, stat_row
from . import Page

MODES = [
    ("colrule", "按列区间", "整列地指定对照；默认随板型自动：96→1/12，384→1-2/23-24，1536→1-2/47-48"),
    ("welllist", "按孔位列表", "精确指定若干孔，支持 A1 / A1,A2 / A1:P3 / 1-2 / A；1536 可写 A1:AF48"),
    ("file", "按 layout 文件", "已有孔位对照表时最稳妥（需含 Well + Status 两列）"),
    ("autoctrl", "按板自动判定（中位值）",
     "每块板用自己的样品中位值判定：候选对照列里明显低于中位值→阳性，与中位值相近→阴性。"
     "适合各板对照列位置不同的批次。"),
]


class LayoutPage(Page):
    INDEX = 1

    def __init__(self, win):
        super().__init__(win, "板布局 / 对照",
                         "把每块板的孔分成阳性对照、阴性对照、空白与样品四类。"
                         "这一步决定后续 Z′、抑制率与命中判定的基准，务必先核对预览。")
        self._cols = list(range(1, 25))
        self._applied_ncols = None   # 已按哪种板宽套用过默认对照列

        # ---------------- 方式选择
        mode_card = Card()
        mode_card.add(section("对照定义方式"))
        row = QHBoxLayout()
        row.setSpacing(26)
        self.mode_group = QButtonGroup(self)
        for i, (key, title, hint) in enumerate(MODES):
            rb = QRadioButton(title)
            rb.setProperty("mode", key)
            rb.setToolTip(hint)
            self.mode_group.addButton(rb, i)
            row.addWidget(rb)
        row.addStretch(1)
        mode_card.body().addLayout(row)
        self.lb_mode_hint = label(MODES[0][2], "Hint", wrap=True)
        mode_card.body().addWidget(self.lb_mode_hint)
        self.mode_group.idClicked.connect(self._on_mode)
        self.add(mode_card)

        # ---------------- 参数面板（三种方式各一页）
        cfg_card = Card()
        cfg_card.add(section("孔位设置"))
        self.panel = QWidget()
        pl = QVBoxLayout(self.panel)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(10)

        # --- 按列区间
        self.w_col = QWidget()
        gl = QGridLayout(self.w_col)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setHorizontalSpacing(14)
        gl.setVerticalSpacing(6)
        gl.addWidget(label("阳性对照（Positive）列", "SectionTitle"), 0, 0)
        gl.addWidget(label("阴性对照（Negative）列", "SectionTitle"), 0, 1)
        gl.addWidget(label("空白（Blank）列", "SectionTitle"), 0, 2)
        self.sp_pos = self._col_spin([1, 2])
        self.sp_neg = self._col_spin([23, 24])
        self.sp_blank = self._col_spin([])
        gl.addWidget(self.sp_pos, 1, 0)
        gl.addWidget(self.sp_neg, 1, 1)
        gl.addWidget(self.sp_blank, 1, 2)
        gl.setColumnStretch(0, 1)
        gl.setColumnStretch(1, 1)
        gl.setColumnStretch(2, 1)
        gl.addWidget(label("默认对照列随板型自动推导（96: 1/12；384: 1-2/23-24；"
                           "1536: 1-2/47-48），其余为样品。点击预览核对每一孔的归类。",
                           "Faint", wrap=True), 2, 0, 1, 3)
        pl.addWidget(self.w_col)

        # --- 按孔位列表
        self.w_list = QWidget()
        vl = QGridLayout(self.w_list)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setHorizontalSpacing(14)
        vl.setVerticalSpacing(6)
        vl.addWidget(label("阳性对照孔位", "SectionTitle"), 0, 0)
        vl.addWidget(label("阴性对照孔位", "SectionTitle"), 0, 1)
        self.ed_pos_wells = QLineEdit("1-2")
        self.ed_neg_wells = QLineEdit("23-24")
        self.ed_pos_wells.textChanged.connect(self._rebuild)
        self.ed_neg_wells.textChanged.connect(self._rebuild)
        vl.addWidget(self.ed_pos_wells, 1, 0)
        vl.addWidget(self.ed_neg_wells, 1, 1)
        vl.addWidget(label("空白孔位", "SectionTitle"), 2, 0)
        vl.addWidget(label("Reference 孔位", "SectionTitle"), 2, 1)
        self.ed_blank_wells = QLineEdit("")
        self.ed_ref_wells = QLineEdit("")
        self.ed_blank_wells.textChanged.connect(self._rebuild)
        self.ed_ref_wells.textChanged.connect(self._rebuild)
        vl.addWidget(self.ed_blank_wells, 3, 0)
        vl.addWidget(self.ed_ref_wells, 3, 1)
        vl.addWidget(label("写法：A1、A1,A2,B3、A1:P3（矩形）、1-2（整列）、A（整行）。"
                           "留空表示该类不设置。", "Faint", wrap=True), 4, 0, 1, 2)
        vl.setColumnStretch(0, 1)
        vl.setColumnStretch(1, 1)
        pl.addWidget(self.w_list)

        # --- 按文件
        self.w_file = QWidget()
        fl = QHBoxLayout(self.w_file)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(8)
        self.ed_layout_file = QLineEdit()
        self.ed_layout_file.setPlaceholderText("选择含 Well + Status 两列的 CSV / Excel")
        self.ed_layout_file.setReadOnly(True)
        btn = QPushButton("选择 layout 文件…")
        btn.clicked.connect(self._choose_layout_file)
        fl.addWidget(self.ed_layout_file, 1)
        fl.addWidget(btn)
        pl.addWidget(self.w_file)

        # --- 按板自动判定（中位值）
        self.w_auto = QWidget()
        al = QGridLayout(self.w_auto)
        al.setContentsMargins(0, 0, 0, 0)
        al.setHorizontalSpacing(14)
        al.setVerticalSpacing(6)
        al.addWidget(label("候选对照列", "SectionTitle"), 0, 0)
        al.addWidget(label("阳性判定阈值", "SectionTitle"), 0, 1)
        self.ed_ctrl_cols = QLineEdit(",".join(str(c) for c in L.CTRL_COLS_DEFAULT))
        self.ed_ctrl_cols.setPlaceholderText("如 1,12（96 板）/ 1,2,23,24（384）/ 1,2,47,48（1536）")
        self.ed_ctrl_cols.setToolTip("这些列里的孔才会被判成阳性 / 阴性，其余列一律当样品")
        self.ed_ctrl_cols.textChanged.connect(self._rebuild)
        self.sp_pos_ratio = QSpinBox()
        self.sp_pos_ratio.setRange(1, 99)
        self.sp_pos_ratio.setValue(int(round(L.CTRL_POS_RATIO_DEFAULT * 100)))
        self.sp_pos_ratio.setSuffix(" %")
        self.sp_pos_ratio.setFixedWidth(110)
        self.sp_pos_ratio.setToolTip(
            "对照列里的读数低于「该板样品中位值 × 此比例」判为阳性（完全抑制）；"
            "其余判为阴性（与中位值相近）")
        self.sp_pos_ratio.valueChanged.connect(self._rebuild)
        al.addWidget(self.ed_ctrl_cols, 1, 0)
        al.addWidget(self.sp_pos_ratio, 1, 1)
        al.setColumnStretch(0, 1)
        al.addWidget(label("每块板单独计算：先用「候选对照列以外」的样品孔取中位值，"
                           "再判定候选列里的每个孔 —— 低于中位值×阈值的判为阳性，其余判为阴性。"
                           "各板对照列位置不同也能一次跑完。", "Faint", wrap=True), 2, 0, 1, 2)
        pl.addWidget(self.w_auto)

        cfg_card.body().addWidget(self.panel)
        self.add(cfg_card)

        # ---------------- 统计 + 预览
        self.stat_card = Card()
        self.stat_card.add(section("各类孔位计数"))
        self.stat_row_w = stat_row([
            ("阳性对照", "—", "default"),
            ("阴性对照", "—", "default"),
            ("样品", "—", "accent"),
            ("空白", "—", "default"),
            ("被排除", "—", "default"),
        ])
        self.stat_card.add(self.stat_row_w)
        self.add(self.stat_card)

        prev = Card()
        head = QHBoxLayout()
        head.addWidget(section("布局预览"))
        head.addStretch(1)
        self.lb_prev = label("", "Hint")
        head.addWidget(self.lb_prev)
        prev.body().addLayout(head)
        self.heat = PlateHeatmap()
        self.heat.setMinimumHeight(300)
        prev.body().addWidget(self.heat)
        self.add(prev)

        self.card_err = Card()
        self.lb_err = label("", "", wrap=True)
        self.lb_err.setStyleSheet(f"color:{theme.DANGER};font-size:12px;")
        self.card_err.add(self.lb_err)
        self.card_err.setVisible(False)
        self.add(self.card_err)
        self.add_stretch()

        self.mode_group.button(0).setChecked(True)
        self._on_mode(0)

    # ------------------------------------------------------------ 构件
    def _col_spin(self, default):
        """「起始列 → 结束列」区间控件：浅底圆角容器 + 等宽窄框 + 居中箭头。"""
        holder = QFrame()
        holder.setObjectName("RangeBox")
        holder.setStyleSheet(
            f"#RangeBox{{background:{theme.NEUTRAL_SOFT};"
            f"border:1px solid {theme.BORDER};border-radius:6px;}}")
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(12, 8, 12, 8)
        hl.setSpacing(8)

        def make_spin(value):
            sp = QSpinBox()
            sp.setRange(0, 24)
            sp.setValue(value)
            sp.setAlignment(Qt.AlignCenter)
            sp.setFixedWidth(88)
            sp.setSpecialValueText("不设置")
            sp.setToolTip("0 或「不设置」表示该类对照不留列")
            sp.valueChanged.connect(self._rebuild)
            return sp

        a = make_spin(default[0] if default else 0)
        b = make_spin(default[-1] if default else 0)
        arrow = label("→", "Hint")
        arrow.setAlignment(Qt.AlignCenter)
        hl.addWidget(a, 0, Qt.AlignVCenter)
        hl.addWidget(arrow, 0, Qt.AlignVCenter)
        hl.addWidget(b, 0, Qt.AlignVCenter)
        hl.addStretch(1)
        holder._a, holder._b = a, b
        return holder

    @staticmethod
    def _cols_of(holder) -> list:
        a, b = holder._a.value(), holder._b.value()
        if a == 0 or b == 0:
            return []
        lo, hi = min(a, b), max(a, b)
        return list(range(lo, hi + 1))

    @staticmethod
    def _set_range(holder, cols):
        a, b = holder._a, holder._b
        a.blockSignals(True)
        b.blockSignals(True)
        a.setValue(cols[0] if cols else 0)
        b.setValue(cols[-1] if cols else 0)
        a.blockSignals(False)
        b.blockSignals(False)

    def _choose_layout_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 layout 文件", "", "表格文件 (*.csv *.xlsx *.xls)")
        if not path:
            return
        self.ed_layout_file.setText(path)
        try:
            smap = L.status_from_layout_file(path)
            self.lb_err.setParent(None)
            self.card_err.setVisible(False)
            self.win.set_status(f"layout 文件读到 {len(smap)} 个孔")
        except Exception as exc:  # noqa: BLE001
            self._show_error(f"读取失败：{exc}")
        self._rebuild()

    # ------------------------------------------------------------ 状态
    @property
    def mode(self) -> str:
        return MODES[self.mode_group.checkedId()][0]

    def _on_mode(self, idx: int):
        self.lb_mode_hint.setText(MODES[idx][2])
        self.w_col.setVisible(idx == 0)
        self.w_list.setVisible(idx == 1)
        self.w_file.setVisible(idx == 2)
        self.w_auto.setVisible(idx == 3)
        self._rebuild()

    def _cfg(self) -> dict:
        if self.mode == "colrule":
            return {"pos_cols": self._cols_of(self.sp_pos),
                    "neg_cols": self._cols_of(self.sp_neg),
                    "blank_cols": self._cols_of(self.sp_blank)}
        if self.mode == "welllist":
            return {"pos_wells": self.ed_pos_wells.text().strip(),
                    "neg_wells": self.ed_neg_wells.text().strip(),
                    "blank_wells": self.ed_blank_wells.text().strip(),
                    "ref_wells": self.ed_ref_wells.text().strip()}
        if self.mode == "autoctrl":
            return {"ctrl_cols": L.parse_cols(self.ed_ctrl_cols.text()),
                    "pos_ratio": self.sp_pos_ratio.value() / 100.0}
        return {"path": self.ed_layout_file.text().strip()}

    def _status_map(self) -> dict:
        """当前模式下的孔位状态表；autoctrl 需要具体某块板（预览用第一块）。"""
        s = self.session
        plate = s.plates[0] if (self.mode == "autoctrl" and s.plates) else None
        return s.status_map(plate)

    def _show_error(self, msg: str):
        self.lb_err.setText(msg)
        self.card_err.setVisible(True)

    def _rebuild(self, *_):
        s = self.session
        if not s.plates:
            return
        idx = self.mode_group.checkedId()
        self.w_col.setVisible(idx == 0)
        self.w_list.setVisible(idx == 1)
        self.w_file.setVisible(idx == 2)
        self.w_auto.setVisible(idx == 3)

        s.layout_mode = self.mode
        s.layout_cfg = self._cfg()
        try:
            smap = self._status_map()
        except Exception as exc:  # noqa: BLE001
            self._show_error(f"布局无效：{exc}")
            return
        self.card_err.setVisible(False)

        counts = pd.Series(list(smap.values())).value_counts().to_dict()
        chips = self.stat_row_w.findChildren(Stat)
        order = [("Positive", "default"), ("Negative", "default"),
                 ("Sample", "accent"), ("Blank", "default"), ("Excluded", "warn")]
        for chip, (key, tone) in zip(chips, order):
            n = counts.get(key, 0)
            chip.set_value(f"{n:,}", tone if n else "default")

        self._draw_preview()
        self.changed.emit()

    def _draw_preview(self):
        s = self.session
        pl = s.plates[0]
        try:
            smap = self._status_map()
        except Exception:  # noqa: BLE001
            return
        t = pl.to_tidy()
        t = L.attach_status(t, smap)
        grid = t.pivot_table(index="row", columns="col", values="status",
                             aggfunc="first")
        self.heat.set_status(grid, f"{pl.plate_id} · 孔位归类预览")
        cnt = pd.Series(list(smap.values())).value_counts().to_dict()
        note = "（每块板各自判定，此处显示第一块）" if self.mode == "autoctrl" else ""
        self.lb_prev.setText(
            f"阳性 {cnt.get('Positive', 0)}　阴性 {cnt.get('Negative', 0)}　"
            f"样品 {cnt.get('Sample', 0)}　空白 {cnt.get('Blank', 0)}{note}")

    def on_enter(self):
        s = self.session
        if not s.plates:
            return
        n_cols = s.n_cols
        for holder in (self.sp_pos, self.sp_neg, self.sp_blank):
            holder._a.setMaximum(n_cols)
            holder._b.setMaximum(n_cols)
        # 板宽变化时自动套用该板型的默认对照列；用户后续改动保留
        if self._applied_ncols != n_cols:
            pos, neg, ctrl = L.default_control_cols(n_cols)
            self._set_range(self.sp_pos, pos)
            self._set_range(self.sp_neg, neg)
            self._set_range(self.sp_blank, [])
            for ed, cols in ((self.ed_pos_wells, pos), (self.ed_neg_wells, neg),
                             (self.ed_ctrl_cols, ctrl)):
                ed.blockSignals(True)
                ed.setText(",".join(str(c) for c in cols))
                ed.blockSignals(False)
            self._applied_ncols = n_cols
        self._rebuild()
