# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""③ 化合物库配对。"""
from __future__ import annotations

import os
import re

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from htscore import compound_map as cm

from .. import theme
from ..plate_view import STATUS_COLORS
from ..widgets import Card, DataTable, Stat, label, section, stat_row
from . import Page

ROLE_FIELDS = [
    ("plate", "库板名列", "区分不同库板；缺了会串号"),
    ("well", "孔位列", "必需，用于与板数据对齐"),
    ("compound_id", "化合物编号列", "报告里标注命中用"),
    ("smiles", "SMILES 列", "决定能否出结构、聚类、片段富集"),
]


class LibraryPage(Page):
    INDEX = 2

    def __init__(self, win):
        super().__init__(win, "化合物库配对",
                         "读入库表后，把每块检测板对应到一块库板，命中结果才能带上化合物编号与结构。"
                         "没有库文件也能继续跑，只是报告里不会有结构类页面。")
        self._manual = {}

        # ---------------- 文件
        src = Card()
        src.add(section("库文件"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.ed_path = QLineEdit()
        self.ed_path.setPlaceholderText("点「浏览…」选择化合物库 CSV / Excel，或直接粘贴路径")
        self.ed_path.returnPressed.connect(self.load_library)
        btn = QPushButton("浏览…")
        btn.clicked.connect(self._choose)
        self.btn_load = QPushButton("读取并识别列")
        self.btn_load.setProperty("variant", "primary")
        self.btn_load.setStyleSheet(theme.PRIMARY_BTN)
        self.btn_load.clicked.connect(self.load_library)
        row.addWidget(self.ed_path, 1)
        row.addWidget(btn)
        row.addWidget(self.btn_load)
        src.body().addLayout(row)
        self.lb_file = label("", "Hint", wrap=True)
        src.body().addWidget(self.lb_file)
        self.add(src)

        # ---------------- 列映射
        self.card_map = Card()
        self.card_map.add(section("列映射", "已自动识别常见别名，识别不准就在这里改。"))
        grid = QHBoxLayout()
        grid.setSpacing(12)
        self.cb = {}
        for key, title, hint in ROLE_FIELDS:
            box = QVBoxLayout()
            box.setSpacing(4)
            box.addWidget(label(title, "SectionTitle"))
            cb = QComboBox()
            theme.style_combo(cb)
            cb.setMinimumWidth(150)
            cb.setToolTip(hint)
            cb.currentIndexChanged.connect(self._remap)
            box.addWidget(cb)
            self.cb[key] = cb
            grid.addLayout(box, 1)
        self.card_map.body().addLayout(grid)
        self.lb_libinfo = label("", "Hint", wrap=True)
        self.card_map.body().addWidget(self.lb_libinfo)
        self.card_map.setVisible(False)
        self.add(self.card_map)

        # ---------------- 库统计
        self.stat_wrap = stat_row([
            ("库记录数", "—", "accent"),
            ("库板数", "—", "default"),
            ("含 SMILES", "—", "default"),
            ("检测板配对", "—", "default"),
        ])
        self.add(self.stat_wrap)

        # ---------------- 配对
        pair = Card()
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(section("板文件 ↔ 库板 配对"))
        head.addStretch(1)
        self.lb_pair = label("", "Hint")
        head.addWidget(self.lb_pair)
        pair.body().addLayout(head)

        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.btn_order = QPushButton("按序号一一对应")
        self.btn_order.setToolTip("检测板与库板各按名称排序后依次对应，最快也最常用")
        self.btn_order.clicked.connect(lambda: self._suggest("order"))
        self.btn_num = QPushButton("按文件名数字匹配")
        self.btn_num.setToolTip("从板文件名里抽数字去匹配库板编号")
        self.btn_num.clicked.connect(lambda: self._suggest("number"))
        self.btn_import = QPushButton("导入配对表…")
        self.btn_import.setToolTip("用现成的对照表：前两列分别为「检测板 / 板号」与「库板名」，"
                                   "支持 CSV 与 Excel，表头可有可无")
        self.btn_import.clicked.connect(self._import_mapping)
        btn_none = QPushButton("全部清空")
        btn_none.clicked.connect(self._clear_mapping)
        btn_csv = QPushButton("导出配对表…")
        btn_csv.clicked.connect(self._export_mapping)
        tools.addWidget(self.btn_order)
        tools.addWidget(self.btn_num)
        tools.addWidget(self.btn_import)
        tools.addWidget(btn_none)
        tools.addStretch(1)
        tools.addWidget(btn_csv)
        pair.body().addLayout(tools)
        hint = label("导入的对照表取前两列：第一列写检测板名或板号，第二列写库板名；"
                     "未被对照表覆盖的板保持原状，不会清空。",
                     "Faint", wrap=True)
        hint.setVisible(False)
        self.lb_import_hint = hint
        pair.body().addWidget(hint)

        self.tbl = QTableWidget(0, 3)
        self.tbl.setHorizontalHeaderLabels(["检测板", "库板（可编辑下拉）", "状态"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.setAlternatingRowColors(False)
        self.tbl.setMinimumHeight(260)
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Fixed)
        self.tbl.setColumnWidth(2, 110)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        pair.body().addWidget(self.tbl, 1)
        pair.body().addWidget(label(
            "配错或漏配都会导致化合物信息对不上；「未配」的板仍会出报告，只是命中不带动化合物信息。",
            "Faint", wrap=True))
        self.add(pair)
        self.add_stretch()

        self.card_pair = pair

    # ------------------------------------------------------------ 读取
    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择化合物库文件", self.ed_path.text() or "",
            "表格文件 (*.csv *.xlsx *.xls)")
        if path:
            self.ed_path.setText(path)
            self.load_library()

    def load_library(self, path: str | None = None):
        """读取库文件。传 path 时直接用它并回填输入框（便于脚本调用）。"""
        if path:
            self.ed_path.setText(path)
        path = self.ed_path.text().strip()
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "文件不存在",
                                f"找不到化合物库文件：\n{path or '（未指定）'}")
            return
        try:
            raw = pd.read_csv(path) if path.lower().endswith(".csv") else pd.read_excel(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "读取失败", f"{exc}")
            return
        s = self.session
        s.lib_path = path
        s.lib_raw = raw
        guess = cm.guess_columns(raw)
        cols = [str(c) for c in raw.columns]

        self.card_map.setVisible(True)
        for key, title, _ in ROLE_FIELDS:
            cb = self.cb[key]
            cb.blockSignals(True)
            cb.clear()
            optional = key in ("compound_id", "smiles", "plate")
            if optional:
                cb.addItem("— 不指定 —", None)
            for c in cols:
                cb.addItem(c, c)
            target = guess.get(key)
            idx = cb.findData(target) if target in cols else 0
            cb.setCurrentIndex(max(0, idx))
            cb.blockSignals(False)
        self.lb_file.setText(
            f"读到 {len(raw):,} 行，{len(cols)} 列：{'、'.join(cols[:10])}"
            + ("…" if len(cols) > 10 else ""))
        self._remap(auto_suggest=True)

    def _colmap(self) -> dict:
        return {k: cb.currentData() for k, cb in self.cb.items()}

    def _remap(self, auto_suggest: bool = False):
        s = self.session
        if s.lib_raw is None:
            return
        s.lib_colmap = self._colmap()
        if not s.lib_colmap.get("well"):
            self.lb_libinfo.setText("缺少孔位列，无法把库记录对到孔上。")
            return
        try:
            lib = s.load_library()
        except Exception as exc:  # noqa: BLE001
            self.lb_libinfo.setText(f"解析失败：{exc}")
            return
        has_smi = ("smiles" in lib.columns and
                   len(lib["smiles"].dropna().loc[lambda x: x.astype(str).str.len() > 0]))
        self.lb_libinfo.setText(
            f"库内 {len(s.lib_plates)} 块板，{len(lib):,} 条记录，"
            f"{int(has_smi):,} 条带 SMILES。")
        chips = self.stat_wrap.findChildren(Stat)
        if len(chips) >= 3:
            chips[0].set_value(f"{len(lib):,}", "accent")
            chips[1].set_value(f"{len(s.lib_plates)}")
            chips[2].set_value(f"{int(has_smi):,}", "ok" if has_smi else "warn")
        # 刚读完库时自动推荐一次配对：空配对会让第 5 步在「板↔库」合并处直接崩
        if (auto_suggest and s.plate_ids and s.lib_plates
                and not self._manual and not s.mapping):
            self._suggest("order")
            self.win.set_status("已按顺序自动推荐板↔库配对，请核对下表")
        self._build_table()
        self.changed.emit()

    # ------------------------------------------------------------ 配对表
    def _lib_options(self) -> list:
        lp = list(self.session.lib_plates)
        # 允许手填：把已手工填入但不在库列表里的值也保留为选项
        for v in self._manual.values():
            if v and v not in lp:
                lp.append(v)
        return lp

    def _build_table(self):
        s = self.session
        pids = s.plate_ids
        opts = self._lib_options()
        self.tbl.blockSignals(True)
        self.tbl.setRowCount(len(pids))
        for i, pid in enumerate(pids):
            it = QTableWidgetItem(pid)
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.tbl.setItem(i, 0, it)

            combo = QComboBox()
            theme.style_combo(combo)
            combo.addItem("— 未配 —", "")
            for o in opts:
                combo.addItem(o, o)
            current = self._manual.get(pid, s.mapping.get(pid, ""))
            j = combo.findData(current)
            combo.setCurrentIndex(j if j >= 0 else 0)
            combo.currentIndexChanged.connect(
                lambda _i, k=pid, c=combo: self._set_pair(k, c.currentData()))
            self.tbl.setCellWidget(i, 1, combo)

            st = QTableWidgetItem("—")
            st.setFlags(st.flags() & ~Qt.ItemIsEditable)
            self.tbl.setItem(i, 2, st)
        self.tbl.blockSignals(False)
        self._refresh_status()

    def _set_pair(self, pid: str, lib_plate: str):
        if lib_plate:
            self._manual[pid] = lib_plate
        else:
            self._manual.pop(pid, None)
        self.session.mapping = dict(self._manual)
        self._refresh_status()
        self.changed.emit()

    def _refresh_status(self):
        s = self.session
        pids = s.plate_ids
        used = {}
        for pid, v in self._manual.items():
            if v:
                used.setdefault(v, 0)
                used[v] += 1
        for i, pid in enumerate(pids):
            v = self._manual.get(pid, "")
            item = self.tbl.item(i, 2)
            if not item:
                continue
            if not v:
                item.setText("未配")
                item.setForeground(Qt.GlobalColor.gray)
            elif used.get(v, 0) > 1:
                item.setText("重复")
                item.setForeground(Qt.GlobalColor.darkYellow)
                item.setToolTip("同一个库板被多块检测板占用")
            else:
                item.setText("已配对")
                item.setForeground(Qt.GlobalColor.darkGreen)
                item.setToolTip("")
        n = len([1 for v in self._manual.values() if v])
        self.lb_pair.setText(f"已配对 {n} / {len(pids)}")
        chips = self.stat_wrap.findChildren(Stat)
        if len(chips) >= 4:
            chips[3].set_value(f"{n}/{len(pids)}",
                               "ok" if n == len(pids) else ("warn" if n else "default"))

    def _suggest(self, how: str):
        s = self.session
        if not s.lib_plates:
            QMessageBox.information(self, "还没有库板", "请先读取化合物库。")
            return
        self._manual = dict(s.suggest_mapping(how))
        self._build_table()

    def _clear_mapping(self):
        self._manual = {}
        self.session.mapping = {}
        self._build_table()
        self.changed.emit()

    def _import_mapping(self):
        """弹文件选择框后导入对照表。"""
        s = self.session
        if not s.plates:
            QMessageBox.information(self, "还没有板", "请先在第 1 步导入板数据。")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "选择配对对照表", "",
            "表格文件 (*.csv *.xlsx *.xls);;CSV (*.csv);;Excel (*.xlsx *.xls);;所有文件 (*.*)")
        if path:
            self._apply_mapping_table(path)

    def _apply_mapping_table(self, path: str) -> int:
        """读取对照表（CSV / Excel）并应用到配对表，返回成功配对条数。

        取前两列：第一列检测板名或板号，第二列库板名。
        """
        s = self.session
        try:
            table = cm.load_mapping_table(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导入失败",
                                 f"无法读取该对照表：{exc}\n\n"
                                 "要求：至少两列，第一列检测板名/板号，第二列库板名。")
            return 0
        if not table:
            QMessageBox.warning(self, "没有有效行", "对照表里没有读到可配对的两列数据。")
            return 0

        pids = set(s.plate_ids)
        matched, unknown = {}, []
        for pid, libp in table.items():
            # 允许对照表里写板号（如 4853）或完整文件名（如 ADP-GLO_4853）
            target = None
            if pid in pids:
                target = pid
            else:
                for p in pids:
                    if pid and (pid in p or re.search(rf"\b{re.escape(pid)}\b", p)):
                        target = p
                        break
            if target:
                matched[target] = libp
            else:
                unknown.append(pid)

        if not matched:
            QMessageBox.warning(
                self, "没有匹配上",
                f"对照表里 {len(table)} 条记录都没有对上当前 {len(pids)} 块检测板。\n"
                "请确认第一列写的是板文件名或文件名里的板号。")
            return 0

        self._manual.update(matched)
        s.mapping = dict(self._manual)
        self._build_table()
        self.changed.emit()
        self.lb_import_hint.setVisible(True)
        self.win.set_status(f"已导入对照表：{len(matched)} 条配对")
        if unknown:
            self.lb_import_hint.setText(
                f"已导入 {len(matched)} 条；另有 {len(unknown)} 条在检测板里找不到对应项："
                + "、".join(unknown[:6]) + ("…" if len(unknown) > 6 else ""))
        else:
            self.lb_import_hint.setText(
                f"已从 {os.path.basename(path)} 导入 {len(matched)} 条配对")
        return len(matched)

    def _export_mapping(self):
        if not self.session.mapping:
            QMessageBox.information(self, "提示", "当前没有配对可导出。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出配对表", "plate_library_mapping.csv", "CSV (*.csv)")
        if not path:
            return
        pd.DataFrame([{"板文件": k, "库板": v}
                      for k, v in self.session.mapping.items()]).to_csv(
            path, index=False, encoding="utf-8-sig")
        self.win.set_status(f"配对表已导出：{path}")

    # ------------------------------------------------------------ 生命周期
    def on_enter(self):
        s = self.session
        if s.plates:
            self.card_pair.setVisible(True)
            if not self._manual and s.mapping:
                self._manual = dict(s.mapping)
            if s.lib is not None:
                self._build_table()
            else:
                # 还没有库：只列出检测板，提示去读库
                self.tbl.blockSignals(True)
                self.tbl.setRowCount(0)
                self.tbl.setRowCount(len(s.plate_ids))
                for i, pid in enumerate(s.plate_ids):
                    it = QTableWidgetItem(pid)
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                    self.tbl.setItem(i, 0, it)
                    self.tbl.setItem(i, 2, QTableWidgetItem("待读库"))
                self.tbl.blockSignals(False)
                self.lb_pair.setText(f"{len(s.plate_ids)} 块检测板，等待读取化合物库")
        else:
            self.card_pair.setVisible(False)
