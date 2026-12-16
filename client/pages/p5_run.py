# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""⑤ 运行与报告。"""
from __future__ import annotations

import os
import time

import pandas as pd
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from htscore import hits as H
from htscore import layout as L
from htscore import pipeline as PL

from .. import theme
from ..widgets import Card, DataTable, Stat, label, section, stat_row
from ..workers import PreviewJob, RunJob
from . import Page

DEFAULT_OUT_HINT = r"例如 D:\data\hts_output"


class RunPage(Page):
    INDEX = 4

    def __init__(self, win):
        super().__init__(win, "运行与报告",
                         "确认输出目录与报告选项后开始运行。运行中可随时取消，"
                         "已写出的部分文件会保留在输出目录里。")
        self._run_job = None
        self._prev_job = None
        self._t0 = 0.0
        self._res = None

        # ---------------- 输出
        out = Card()
        out.add(section("输出"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.ed_out = QLineEdit()
        self.ed_out.setPlaceholderText(DEFAULT_OUT_HINT)
        self.ed_out.textChanged.connect(self._guard)
        btn = QPushButton("选择…")
        btn.clicked.connect(self._choose_out)
        row.addWidget(self.ed_out, 1)
        row.addWidget(btn)
        out.body().addLayout(row)
        self.lb_out = label("未指定输出目录（点「选择…」挑一个空文件夹）", "Hint")
        out.body().addWidget(self.lb_out)

        opts = QHBoxLayout()
        opts.setSpacing(20)
        self.ck_zip = QCheckBox("额外打包成 zip（便于发送）")
        self.ck_zip.setChecked(True)
        self.ck_self = QCheckBox("汇总报告内嵌 plotly.js（单文件可直接发，约 +4 MB）")
        self.ck_self.setChecked(True)
        self.ck_excel = QCheckBox("输出 Excel 结果表（LHD 风格 + 计算公式说明页）")
        self.ck_excel.setChecked(True)
        opts.addWidget(self.ck_zip)
        opts.addWidget(self.ck_self)
        opts.addWidget(self.ck_excel)
        opts.addStretch(1)
        out.body().addLayout(opts)
        self.add(out)

        # ---------------- 报告内容
        adv = Card()
        adv.add(section("报告内容与耗时",
                        "数量填 0 = 展示全部。3D 构象最耗时（约 0.1–1 秒/个），"
                        "命中很多时可先关掉快速看结果。"))
        g = QGridLayout()
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(8)
        self.ck_3d = QCheckBox("生成 3D 构象（ETKDG + MMFF）")
        self.ck_3d.setChecked(True)
        self.ck_pca = QCheckBox("计算化学空间 PCA")
        self.ck_pca.setChecked(True)
        self.ck_pains = QCheckBox("PAINS / BRENK / NIH 假阳性告警")
        self.ck_pains.setChecked(True)
        self.ck_cluster = QCheckBox("命中结构聚类（骨架家族）")
        self.ck_cluster.setChecked(True)
        g.addWidget(self.ck_3d, 0, 0)
        g.addWidget(self.ck_pca, 1, 0)
        g.addWidget(self.ck_pains, 0, 1)
        g.addWidget(self.ck_cluster, 1, 1)

        spin_box = QHBoxLayout()
        spin_box.setSpacing(8)
        spin_box.addWidget(label("2D 结构条数", "Hint"))
        self.sp_2d = self._spin(0, 2000, 0, 10)
        spin_box.addWidget(self.sp_2d)
        spin_box.addSpacing(10)
        spin_box.addWidget(label("3D 构象条数", "Hint"))
        self.sp_3d = self._spin(0, 2000, 0, 10)
        spin_box.addWidget(self.sp_3d)
        spin_box.addStretch(1)
        g.addLayout(spin_box, 2, 0, 1, 2)

        spin2 = QHBoxLayout()
        spin2.setSpacing(8)
        spin2.addWidget(label("PCA 背景抽样", "Hint"))
        self.sp_pcabg = self._spin(500, 30000, 6000, 500)
        spin2.addWidget(self.sp_pcabg)
        spin2.addSpacing(10)
        spin2.addWidget(label("片段富集背景抽样", "Hint"))
        self.sp_enrbg = self._spin(0, 40000, 6000, 500)
        spin2.addWidget(self.sp_enrbg)
        spin2.addSpacing(10)
        spin2.addWidget(label("片段页结构数", "Hint"))
        self.sp_frag = self._spin(-1, 500, 0, 1)
        self.sp_frag.setToolTip("0 = 画出全部骨架/片段结构；-1 = 不画结构；其他数字 = 只画前 N 个")
        spin2.addWidget(self.sp_frag)
        spin2.addStretch(1)
        g.addLayout(spin2, 3, 0, 1, 2)

        # --- 片段富集分析（Murcko / BRICS）
        frag_row = QHBoxLayout()
        frag_row.setSpacing(10)
        self.ck_frag = QCheckBox("片段富集分析（命中结构 vs 全库背景）")
        self.ck_frag.setChecked(True)
        self.ck_frag.setToolTip("命中分子的骨架/片段相对全库是否富集；关掉可省时间")
        frag_row.addWidget(self.ck_frag)
        frag_row.addSpacing(6)
        frag_row.addWidget(label("片段类型", "Hint"))
        self.cb_fragmode = QComboBox()
        theme.style_combo(self.cb_fragmode)
        for text, key in (("Murcko + BRICS", "both"), ("仅 Murcko 骨架", "murcko"),
                          ("仅 BRICS 片段", "brics")):
            self.cb_fragmode.addItem(text, key)
        frag_row.addWidget(self.cb_fragmode)
        frag_row.addSpacing(6)
        frag_row.addWidget(label("最少命中次数", "Hint"))
        self.sp_fragmin = self._spin(1, 20, 2, 1)
        self.sp_fragmin.setToolTip("片段至少出现在这么多个命中分子里才统计；命中很少时会自动放宽到 1")
        frag_row.addWidget(self.sp_fragmin)
        frag_row.addStretch(1)
        g.addLayout(frag_row, 4, 0, 1, 2)

        # --- 报告语言
        lang_row = QHBoxLayout()
        lang_row.setSpacing(8)
        lang_row.addWidget(label("报告语言", "Hint"))
        self.cb_lang = QComboBox()
        theme.style_combo(self.cb_lang)
        for text, key in (("中文（默认）", "zh"), ("English", "en"),
                          ("中英两套（各生成一份）", "both")):
            self.cb_lang.addItem(text, key)
        self.cb_lang.setToolTip(
            "English 版报告里标签页、图表标题与坐标轴、表格表头全为英文，"
            "从那页导出 PDF 即全英文；中英两套会同时生成 *_EN.html")
        lang_row.addWidget(self.cb_lang)
        lang_row.addSpacing(10)
        lang_row.addWidget(label("（English 报告的文件名为 summary_EN.html / plate_*_EN.html）", "Hint"))
        lang_row.addStretch(1)
        g.addLayout(lang_row, 5, 0, 1, 2),
        # --- QC 表告警列
        qcw_row = QHBoxLayout()
        qcw_row.setSpacing(8)
        self.ck_qcwarn = QCheckBox("QC 表包含「告警」列（Z′/S-B/CV 异常提示）")
        self.ck_qcwarn.setChecked(False)
        self.ck_qcwarn.setToolTip("勾选后逐板质控表会多一列文字告警；不勾则该列不生成")
        qcw_row.addWidget(self.ck_qcwarn)
        qcw_row.addStretch(1)
        g.addLayout(qcw_row, 6, 0, 1, 2)

        cl = QHBoxLayout()
        cl.setSpacing(8)
        cl.addWidget(label("聚类距离阈值", "Hint"))
        self.cb_cut = QComboBox()
        theme.style_combo(self.cb_cut)
        for v in (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6, 0.7):
            self.cb_cut.addItem(f"{v:.2f}", v)
        self.cb_cut.setCurrentIndex(4)
        cl.addWidget(self.cb_cut)
        cl.addStretch(1)
        g.addLayout(cl, 7, 0, 1, 2)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        adv.body().addLayout(g)
        self.add(adv)

        # ---------------- 运行控制
        ctl = Card()
        head = QHBoxLayout()
        head.setSpacing(12)
        self.btn_preview = QPushButton("先试算命中数")
        self.btn_preview.setToolTip("只做指标与判定，不写报告，通常几秒")
        self.btn_preview.clicked.connect(self.preview)
        self.btn_run = QPushButton("开始运行并生成报告")
        self.btn_run.setProperty("variant", "primary")
        self.btn_run.setStyleSheet(theme.PRIMARY_BTN)
        self.btn_run.clicked.connect(self.start_run)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setProperty("variant", "danger")
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_cancel.setVisible(False)
        head.addWidget(self.btn_preview)
        head.addWidget(self.btn_run)
        head.addWidget(self.btn_cancel)
        head.addStretch(1)
        self.lb_state = label("", "Hint")
        head.addWidget(self.lb_state)
        ctl.body().addLayout(head)

        self.prog = QProgressBar()
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(8)
        self.prog.setRange(0, 1000)
        self.prog.setValue(0)
        ctl.body().addWidget(self.prog)

        self.lb_step = label("等待开始", "Hint")
        ctl.body().addWidget(self.lb_step)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(112)
        self.log.setStyleSheet(
            f"font-family:{theme.MONO};font-size:11px;color:{theme.TEXT_MUTED};"
            f"background:{theme.BG};border:1px solid {theme.BORDER};border-radius:6px;"
            f"padding:6px;")
        ctl.body().addWidget(self.log)
        self.add(ctl)

        # ---------------- 结果
        self.res_card = Card()
        self.res_card.add(section("运行结果"))
        self.res_stats = stat_row([
            ("命中", "—", "accent"),
            ("命中率", "—", "default"),
            ("板报告", "—", "default"),
            ("3D 构象", "—", "default"),
            ("用时", "—", "default"),
        ])
        self.res_card.add(self.res_stats)

        brow = QHBoxLayout()
        brow.setSpacing(8)
        self.btn_open = QPushButton("打开汇总报告")
        self.btn_open.setProperty("variant", "primary")
        self.btn_open.setStyleSheet(theme.PRIMARY_BTN)
        self.btn_open.clicked.connect(self.open_summary)
        self.btn_dir = QPushButton("打开输出目录")
        self.btn_dir.clicked.connect(self.open_dir)
        self.btn_hits = QPushButton("打开命中表 (CSV)")
        self.btn_hits.clicked.connect(lambda: self._open_file("hits.csv"))
        self.btn_zip = QPushButton("打开打包 zip")
        self.btn_zip.clicked.connect(self._open_zip)
        for b in (self.btn_open, self.btn_dir, self.btn_hits, self.btn_zip):
            b.setEnabled(False)
            brow.addWidget(b)
        brow.addStretch(1)
        self.res_card.body().addLayout(brow)

        trow = QHBoxLayout()
        self.cb_table = QComboBox()
        theme.style_combo(self.cb_table)
        self.cb_table.addItems(["各板质控（qc_summary）", "命中列表（hits）"])
        self.cb_table.currentIndexChanged.connect(self._refresh_table)
        trow.addWidget(self.cb_table)
        trow.addStretch(1)
        self.lb_rule_res = label("", "Hint")
        trow.addWidget(self.lb_rule_res)
        self.res_card.body().addLayout(trow)

        self.tbl = DataTable(max_rows=20000)
        self.tbl.setMinimumHeight(240)
        self.res_card.body().addWidget(self.tbl, 1)
        self.res_card.setVisible(False)
        self.add(self.res_card)
        self.add_stretch()

        self._guard()

    # ------------------------------------------------------------ 构件
    @staticmethod
    def _spin(lo, hi, val, step) -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setValue(val)
        sp.setSingleStep(step)
        sp.setFixedWidth(90)
        return sp

    @staticmethod
    def _next_free(base: str) -> str:
        p = base
        i = 1
        while os.path.isdir(p) and os.listdir(p):
            p = f"{base}_{i}"
            i += 1
        return p

    def _choose_out(self):
        start = self.ed_out.text().strip() or os.path.expanduser("~")
        d = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if d:
            # 在选中的目录下建一层 hts_output，避免报告散落在任意文件夹根目录
            target = d if os.path.basename(d) == "hts_output" else os.path.join(d, "hts_output")
            self.ed_out.setText(self._next_free(target))

    def _guard(self):
        s = self.session
        s.outdir = self.ed_out.text().strip()
        ok = bool(s.outdir)
        if not ok:
            self.lb_out.setText("未指定输出目录（点「选择…」挑一个空文件夹）")
            self.lb_out.setStyleSheet(f"color:{theme.WARN};font-size:12px;")
        elif os.path.isdir(s.outdir) and os.listdir(s.outdir):
            self.lb_out.setText("该目录已存在且不为空，运行时同名文件会被覆盖")
            self.lb_out.setStyleSheet(f"color:{theme.WARN};font-size:12px;")
        else:
            self.lb_out.setText(f"报告将写入：{s.outdir}")
            self.lb_out.setStyleSheet(f"color:{theme.TEXT_MUTED};font-size:12px;")
        self.btn_run.setEnabled(ok and not self.is_busy())
        self.btn_preview.setEnabled(bool(s.plates) and not self.is_busy())

    # ------------------------------------------------------------ 配置
    def _cfg(self) -> PL.RunConfig:
        s = self.session
        s.make_zip = self.ck_zip.isChecked()
        s.excel_export = self.ck_excel.isChecked()
        s.self_contained = self.ck_self.isChecked()
        s.do_3d = self.ck_3d.isChecked()
        s.do_pca = self.ck_pca.isChecked()
        s.do_pains = self.ck_pains.isChecked()
        s.do_cluster = self.ck_cluster.isChecked()
        s.max_2d = int(self.sp_2d.value())
        s.max_3d = int(self.sp_3d.value())
        s.pca_bg = int(self.sp_pcabg.value())
        s.enrich_bg = int(self.sp_enrbg.value())
        s.frag_struct = int(self.sp_frag.value())
        s.do_frag = self.ck_frag.isChecked()
        s.frag_modes = str(self.cb_fragmode.currentData() or "both")
        s.frag_min_hit = int(self.sp_fragmin.value())
        s.report_lang = str(self.cb_lang.currentData() or "zh")
        s.qc_show_warnings = self.ck_qcwarn.isChecked()
        s.cluster_cutoff = float(self.cb_cut.currentData())
        return PL.RunConfig(
            layout_mode=s.layout_mode,
            layout_cfg=s.layout_cfg,
            library_path=s.lib_path if s.lib is not None else None,
            library_colmap=s.lib_colmap if s.lib is not None else None,
            mapping=s.mapping if s.lib is not None else {},
            formulas=list(s.formulas),
            robust=s.robust,
            hit_rule=s.hit_rule,
            outdir=s.outdir,
            make_zip=s.make_zip,
            excel_export=getattr(s, "excel_export", True),
            self_contained_summary=s.self_contained,
            do_3d=s.do_3d, do_pca=s.do_pca,
            max_2d=s.max_2d, max_3d=s.max_3d, pca_bg=s.pca_bg,
            frag_struct=s.frag_struct, enrich_bg=s.enrich_bg,
            do_frag=s.do_frag, frag_modes=s.frag_modes, frag_min_hit=s.frag_min_hit,
        report_lang=getattr(s, "report_lang", "zh"),
        qc_show_warnings=getattr(s, "qc_show_warnings", False),
            do_bscore=s.do_bscore, do_pains=s.do_pains,
            do_cluster=s.do_cluster, cluster_cutoff=s.cluster_cutoff,
        )

    def _precheck(self) -> bool:
        s = self.session
        if not s.plates:
            QMessageBox.warning(self, "没有数据", "请先在第一步导入板数据。")
            return False
        try:
            s.status_map()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "布局未配置好",
                                f"{exc}\n\n请回到第 2 步检查对照孔位。")
            return False
        if not s.outdir:
            QMessageBox.warning(self, "缺少输出目录", "请先指定输出目录。")
            return False
        if s.lib_path and not s.mapping:
            ans = QMessageBox.question(
                self, "化合物库没有配对",
                "化合物库已加载，但没有一块检测板配对到库板。\n"
                "继续的话，报告里不会有化合物编号与结构图。\n\n是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                return False
        return True

    # ------------------------------------------------------------ 试算
    def preview(self):
        if not self._precheck():
            return
        cfg = self._cfg()
        # 试算不需要报告内容
        cfg.do_3d = False
        self._set_busy(True, "试算中…")
        self.prog.setValue(0)
        self.lb_step.setText("试算命中数…")
        self.log.clear()
        self._log(f"规则：{cfg.hit_rule.describe()}")

        self._prev_job = PreviewJob(cfg, self.session.plates, self)
        self._prev_job.progressed.connect(self._on_prog)
        self._prev_job.finished_ok.connect(self._on_preview_done)
        self._prev_job.failed.connect(self._on_fail)
        self._prev_job.start()

    def _on_preview_done(self, df: pd.DataFrame, sweep: pd.DataFrame):
        self._set_busy(False)
        self.prog.setValue(1000)
        self.lb_step.setText("试算完成（未生成报告）")
        s = self.session
        nh = int(df["is_hit"].sum())
        ns = int((df["status"] == "Sample").sum())
        self._log(f"样品孔 {ns:,}　命中 {nh:,}　"
                  f"命中率 {100 * nh / max(1, ns):.2f}%")
        per = (df.groupby("plate_id")["is_hit"].sum()
               .sort_values(ascending=False).head(5))
        if len(per):
            self._log("命中最多的板：" + "　".join(
                f"{k} ({int(v)})" for k, v in per.items()))
        # 去运行页看结果表
        qc = []
        from htscore import metrics as M
        for pid, g in df.groupby("plate_id", sort=False):
            row = M.metrics_to_row(M.plate_metrics(g, str(pid), "value"))
            row["n_hits"] = int(g["is_hit"].sum())
            qc.append(row)
        self._res = {"qc_df": pd.DataFrame(qc),
                     "hits_df": df[df["is_hit"]].copy(),
                     "hit_rule": s.hit_rule, "preview": True,
                     "outdir": s.outdir}
        self.cb_table.setCurrentIndex(0)
        self._refresh_table()
        self.res_card.setVisible(True)
        chips = self.res_stats.findChildren(Stat)
        if len(chips) >= 5:
            chips[0].set_value(f"{nh:,}", "accent")
            chips[1].set_value(f"{100 * nh / max(1, ns):.2f}%")
            chips[2].set_value("—")
            chips[3].set_value("—")
            chips[4].set_value("试算")
        self.btn_open.setEnabled(False)
        self.btn_dir.setEnabled(True)
        self.btn_hits.setEnabled(False)
        self.btn_zip.setEnabled(False)
        self.win.set_status(f"试算完成：{nh:,} 个命中")

    # ------------------------------------------------------------ 运行
    def start_run(self):
        if not self._precheck():
            return
        cfg = self._cfg()
        outdir = cfg.outdir
        if os.path.isdir(outdir) and os.listdir(outdir):
            r = QMessageBox.question(
                self, "输出目录非空",
                f"目录已存在且不为空：\n{outdir}\n\n继续会在其中覆盖同名报告文件。是否继续？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        self._set_busy(True, "运行中…")
        self.prog.setValue(0)
        self.log.clear()
        self._t0 = time.time()
        self.lb_step.setText("准备中…")
        self._log(f"开始运行　{len(self.session.plates)} 块板")
        self._log(f"规则：{cfg.hit_rule.describe()}")
        self._log(f"输出：{outdir}")

        self._run_job = RunJob(cfg, [p.source_path for p in self.session.plates], self)
        self._run_job.progressed.connect(self._on_prog)
        self._run_job.finished_ok.connect(self._on_run_done)
        self._run_job.failed.connect(self._on_fail)
        self._run_job.start()

    def _on_prog(self, frac: float, msg: str):
        self.prog.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        if msg:
            self.lb_step.setText(msg)

    def _on_run_done(self, res: dict):
        self._res = res
        elapsed = time.time() - self._t0
        self._set_busy(False)
        self.prog.setValue(1000)
        self.lb_step.setText(f"完成，用时 {elapsed:.1f} 秒")
        self._log(f"完成，用时 {elapsed:.1f} 秒")
        self.session.result = res
        self.session.outdir = res.get("outdir", self.session.outdir)

        hits_df = res.get("hits_df")
        all_df = res.get("all_df")
        nh = len(hits_df) if hits_df is not None else 0
        ns = int((all_df["status"] == "Sample").sum()) if all_df is not None else 0
        chips = self.res_stats.findChildren(Stat)
        if len(chips) >= 5:
            chips[0].set_value(f"{nh:,}", "accent")
            chips[1].set_value(f"{100 * nh / max(1, ns):.2f}%")
            chips[2].set_value(f"{len(res.get('plate_htmls') or [])}")
            chips[3].set_value(f"{res.get('n_3d', 0):,}")
            chips[4].set_value(f"{elapsed:.0f}s")
        self.lb_rule_res.setText(self.session.hit_rule.describe())
        self.res_card.setVisible(True)
        for b in (self.btn_open, self.btn_dir, self.btn_hits):
            b.setEnabled(True)
        self.btn_zip.setEnabled(bool(res.get("zip")))
        self.cb_table.setCurrentIndex(0)
        self._refresh_table()
        self.win.refresh_steps()
        self.win.set_status(f"完成：{nh:,} 个命中，{len(res.get('plate_htmls') or [])} 份板报告")

    def _on_fail(self, msg: str, tb: str):
        self._set_busy(False)
        self.prog.setValue(0)
        self.lb_step.setText("运行失败")
        self._log("运行失败：" + msg)
        self._log(tb[-1200:])
        QMessageBox.critical(self, "运行失败", msg)

    def cancel(self):
        job = self._run_job if (self._run_job and self._run_job.isRunning()) else self._prev_job
        if job is None:
            return
        if isinstance(job, PreviewJob):
            job.cancel()
            self._set_busy(False)
            self.lb_step.setText("试算已取消")
            return
        r = QMessageBox.question(
            self, "取消运行",
            "报告生成过程中取消，可能留下不完整的文件。确定取消吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r == QMessageBox.Yes:
            job.terminate()
            job.wait(3000)
            self._set_busy(False)
            self.lb_step.setText("已取消")
            self._log("已由用户取消")

    def _set_busy(self, busy: bool, text: str = ""):
        self._busy = busy
        self.btn_run.setEnabled(not busy and bool(self.session.outdir))
        self.btn_preview.setEnabled(not busy and bool(self.session.plates))
        self.btn_cancel.setVisible(busy)
        self.btn_cancel.setEnabled(busy)
        if text:
            self.lb_state.setText(text)
        elif not busy:
            self.lb_state.setText("")

    def is_busy(self) -> bool:
        return bool(getattr(self, "_busy", False) and (
            (self._run_job and self._run_job.isRunning()) or
            (self._prev_job and self._prev_job.isRunning())))

    def _log(self, text: str):
        self.log.appendPlainText(text)

    # ------------------------------------------------------------ 结果
    def _refresh_table(self):
        res = self._res
        if not res:
            return
        if self.cb_table.currentIndex() == 0:
            df = res.get("qc_df")
            if df is not None and len(df) and "plate_id" in df.columns:
                from htscore import plate_parser as P
                df = df.sort_values("plate_id",
                                    key=lambda s: s.map(P.plate_id_sort_key))
            self.tbl.set_df(df if df is not None else pd.DataFrame())
        else:
            df = res.get("hits_df")
            if df is not None and len(df):
                keep = [c for c in ("plate_id", "well", "compound_id", "name",
                                    "value", "activity_pct", "inhibition_pct",
                                    "z_score", "b_score") if c in df.columns]
                hide = [c for c in df.columns if c.lower() in ("smiles", "structure")]
                show = [c for c in keep if c not in hide]
                df = df[show]
            self.tbl.set_df(df if df is not None else pd.DataFrame())
        self.tbl.resizeColumnsToContents()

    def _open_file(self, name: str):
        res = self._res or {}
        outdir = res.get("outdir", self.session.outdir)
        path = os.path.join(outdir, name)
        if os.path.isfile(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.information(self, "文件不存在", path)

    def _open_zip(self):
        res = self._res or {}
        z = res.get("zip")
        if z and os.path.isfile(z):
            QDesktopServices.openUrl(QUrl.fromLocalFile(z))

    def open_summary(self):
        res = self._res or {}
        path = res.get("summary_html")
        if path and os.path.isfile(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.information(self, "还没有报告", "请先运行一次完整分析。")

    def open_dir(self):
        res = self._res or {}
        d = res.get("outdir") or self.session.outdir
        if d and os.path.isdir(d):
            os.startfile(d)  # noqa: S606

    def on_enter(self):
        self._guard()
        if self.session.result and not self.res_card.isVisible():
            self.res_card.setVisible(True)
