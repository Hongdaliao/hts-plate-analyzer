# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""④ 分析规则：归一化方式、命中方向与阈值。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QRadioButton, QSlider, QVBoxLayout,
                               QWidget)

import pandas as pd

from htscore import hits as H
from htscore import terms as TM

from .. import theme
from ..widgets import Card, label, section
from . import Page

MODES = [
    ("zscore", "z-score", "以样本均值为中心的标准化偏离，最通用"),
    ("bscore", "B-score（行列校正）", "先扣掉行/列系统偏差，再算偏离，适合边缘效应明显的板"),
    ("inhibition", "效应量 %", "按抑制率 / 激活率阈值直接判定"),
    ("mad", "稳健 z（MAD）", "用中位数与 MAD，抗离群值；需配合稳健统计"),
    ("custom", "自定义表达式", "用布尔表达式组合多个指标"),
    ("both", "双向（抑制剂 + 激动剂）", "一次运行同时抓两端：抑制率高的记为抑制剂命中，z 高的记为激动剂命中"),
]


class RulesPage(Page):
    INDEX = 3

    def __init__(self, win):
        super().__init__(win, "分析规则",
                         "先定命中方向，再选阈值模式。方向决定报告里用「抑制率」还是「激活率」，"
                         "也决定 z-score 的判定符号，改方向时请重新核对下方规则描述。")

        # ---------------- 归一化
        norm = Card()
        norm.add(section("归一化与统计口径"))
        row = QHBoxLayout()
        row.setSpacing(20)
        self.ck_robust = QCheckBox("用中位数 / MAD 稳健统计")
        self.ck_robust.setToolTip("样本中心用中位数、尺度用稳健标准差；对离群孔更不敏感")
        self.ck_bscore = QCheckBox("计算 B-score 行列校正")
        self.ck_bscore.setChecked(True)
        self.ck_bscore.setToolTip("关闭后 b_score 列为空，B-score 阈值模式不可用")
        self.ck_robust.toggled.connect(self._sync)
        self.ck_bscore.toggled.connect(self._sync)
        row.addWidget(self.ck_robust)
        row.addWidget(self.ck_bscore)
        row.addStretch(1)
        norm.body().addLayout(row)
        norm.body().addWidget(label(
            "活性% = 100 ×（读数 − 阳性均值）/（阴性均值 − 阳性均值）；抑制率 = 100 − 活性%，"
            "阳性对照 100%、阴性对照 0%。z-score 以样品孔为中心。", "Faint", wrap=True))
        self.add(norm)

        # ---------------- 方向
        dcard = Card()
        dcard.add(section("命中方向"))
        drow = QHBoxLayout()
        drow.setSpacing(24)
        self.dir_group = QButtonGroup(self)
        self.rb_down = QRadioButton("信号降低（抑制）")
        self.rb_down.setToolTip("找抑制剂：读数比样品孔显著偏低")
        self.rb_up = QRadioButton("信号升高（激活 / 激动）")
        self.rb_up.setToolTip("找激动剂：读数比样品孔显著偏高，报告用激活率")
        self.rb_down.setChecked(True)
        self.dir_group.addButton(self.rb_down, 0)
        self.dir_group.addButton(self.rb_up, 1)
        self.dir_group.idClicked.connect(lambda _: self._sync())
        drow.addWidget(self.rb_down)
        drow.addWidget(self.rb_up)
        drow.addStretch(1)
        dcard.body().addLayout(drow)
        self.add(dcard)

        # ---------------- 阈值
        tcard = Card()
        tcard.add(section("阈值模式"))
        grid = QHBoxLayout()
        grid.setSpacing(16)
        lc = QVBoxLayout()
        lc.setSpacing(5)
        lc.addWidget(label("模式", "SectionTitle"))
        self.cb_mode = QComboBox()
        theme.style_combo(self.cb_mode)
        self.cb_mode.setMinimumWidth(200)
        for _, title, hint in MODES:
            self.cb_mode.addItem(title)
        self.cb_mode.setToolTip("选择一个判定口径")
        lc.addWidget(self.cb_mode)
        grid.addLayout(lc, 0)

        sc = QVBoxLayout()
        sc.setSpacing(5)
        self.lb_cut_title = label("阈值", "SectionTitle")
        sc.addWidget(self.lb_cut_title)
        srow = QHBoxLayout()
        srow.setSpacing(10)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setMinimum(0)
        self.slider.setMaximum(100)
        self.slider.setValue(50)
        self.slider.setMinimumWidth(240)
        self.spin = QDoubleSpinBox()
        self.spin.setDecimals(2)
        self.spin.setFixedWidth(96)
        self.spin.setKeyboardTracking(False)
        srow.addWidget(self.slider, 1)
        srow.addWidget(self.spin)
        sc.addLayout(srow)
        self.lb_cut_hint = label("", "Hint", wrap=True)
        sc.addWidget(self.lb_cut_hint)
        grid.addLayout(sc, 1)
        tcard.body().addLayout(grid)

        tcard.body().addWidget(label("当前规则", "SectionTitle"))
        self.lb_rule = label("", "RuleDesc")
        tcard.body().addWidget(self.lb_rule)

        self.custom_wrap = QWidget()
        cw = QVBoxLayout(self.custom_wrap)
        cw.setContentsMargins(0, 6, 0, 0)
        cw.setSpacing(4)
        cw.addWidget(label("命中条件（布尔表达式）", "SectionTitle"))
        self.ed_expr = QLineEdit()
        cw.addWidget(self.ed_expr)
        self.lb_expr_check = label("", "Hint", wrap=True)
        cw.addWidget(self.lb_expr_check)
        cw.addWidget(label(
            "可用变量：value、activity_pct、inhibition_pct、z_score、robust_z、"
            "b_score。用 &（且）、|（或）、~（非）组合条件，例如 "
            "(inhibition_pct >= 60) & (z_score <= -2)；不要用 and / or。",
            "Faint", wrap=True))
        tcard.body().addWidget(self.custom_wrap)
        self.custom_wrap.setVisible(False)

        # 双向模式：两端各一个阈值
        self.both_wrap = QWidget()
        bw = QGridLayout(self.both_wrap)
        bw.setContentsMargins(0, 6, 0, 0)
        bw.setHorizontalSpacing(14)
        bw.setVerticalSpacing(6)
        bw.addWidget(label("抑制剂端：抑制率 ≥", "SectionTitle"), 0, 0)
        bw.addWidget(label("激动剂端：z-score ≥", "SectionTitle"), 0, 1)
        self.sp_both_inh = QDoubleSpinBox()
        self.sp_both_inh.setRange(0.0, 100.0)
        self.sp_both_inh.setDecimals(0)
        self.sp_both_inh.setSingleStep(5.0)
        self.sp_both_inh.setValue(50.0)
        self.sp_both_inh.setSuffix(" %")
        self.sp_both_inh.setFixedWidth(120)
        self.sp_both_inh.setToolTip("抑制率 ≥ 该值的孔判为「抑制剂命中」（信号降低）")
        self.sp_both_inh.valueChanged.connect(self._sync)
        self.sp_both_ago = QDoubleSpinBox()
        self.sp_both_ago.setRange(0.5, 20.0)
        self.sp_both_ago.setDecimals(2)
        self.sp_both_ago.setSingleStep(0.25)
        self.sp_both_ago.setValue(2.5)
        self.sp_both_ago.setFixedWidth(120)
        self.sp_both_ago.setToolTip("z-score ≥ 该值的孔判为「激动剂命中」（信号升高）")
        self.sp_both_ago.valueChanged.connect(self._sync)
        bw.addWidget(self.sp_both_inh, 1, 0)
        bw.addWidget(self.sp_both_ago, 1, 1)
        bw.setColumnStretch(0, 1)
        bw.setColumnStretch(1, 1)
        self.ck_zboth = QCheckBox("双侧都用 z-score 判定（抑制剂端取 z ≤ −激动端阈值）")
        self.ck_zboth.setToolTip("勾选后：z-score ≥ 激动端阈值记为激动剂命中，"
                                 "z-score ≤ −激动端阈值记为抑制剂命中")
        self.ck_zboth.stateChanged.connect(self._sync)
        bw.addWidget(self.ck_zboth, 2, 0, 1, 2)
        bw.addWidget(label("一次运行同时判定两端，命中结果带「方向」列（抑制剂 / 激动剂）；"
                           "报告按 |z-score| 排序，两端分别计数。", "Faint", wrap=True),
                     2, 0, 1, 2)
        tcard.body().addWidget(self.both_wrap)
        self.both_wrap.setVisible(False)
        self.add(tcard)

        # 连接
        self.cb_mode.currentIndexChanged.connect(self._on_mode)
        self.slider.valueChanged.connect(self._on_slider)
        self.spin.valueChanged.connect(self._on_spin)
        self.ed_expr.textChanged.connect(self._sync)

        self._spec = None       # (lo, hi, step, decimals, 单位)
        self._set_mode(0)

        # ---------------- 高级：自定义公式
        adv = Card()
        adv.add(section("自定义公式（可选）",
                        "在指标计算后追加一列，可在自定义命中表达式里引用。留空则不加。"))
        frow = QHBoxLayout()
        frow.setSpacing(10)
        c1 = QVBoxLayout()
        c1.setSpacing(4)
        c1.addWidget(label("新列名", "SectionTitle"))
        self.ed_fname = QLineEdit("metric_1")
        c1.addWidget(self.ed_fname)
        frow.addLayout(c1, 0)
        c2 = QVBoxLayout()
        c2.setSpacing(4)
        c2.addWidget(label("表达式", "SectionTitle"))
        self.ed_fexpr = QLineEdit()
        self.ed_fexpr.setPlaceholderText("(neg_mean - value) / (neg_mean - pos_mean) * 100")
        c2.addWidget(self.ed_fexpr)
        frow.addLayout(c2, 1)
        adv.body().addLayout(frow)
        self.add(adv)
        self.add_stretch()

    # ------------------------------------------------------------ 模式
    def _on_mode(self, idx: int):
        self._set_mode(idx)
        self._sync()

    def _set_mode(self, idx: int):
        self.custom_wrap.setVisible(idx == 4)
        self.both_wrap.setVisible(idx == 5)
        # 双向模式的「方向」由两端阈值决定，方向单选按钮此时无意义
        for rb in (self.rb_down, self.rb_up):
            rb.setEnabled(idx != 5)
        # (最小, 最大, 步长, 小数位, 标题, 提示, 默认显示值)
        specs = {
            0: (-6.0, -0.5, 0.25, 2, "z-score 阈值", "样品孔 z 值低于该值判为命中", -3.0),
            1: (-6.0, -0.5, 0.25, 2, "B-score 阈值", "行列校正后的偏离低于该值判为命中", -3.0),
            2: (10.0, 95.0, 2.5, 1, "效应阈值 %", "", 50.0),
            3: (1.0, 8.0, 0.25, 2, "MAD 倍数 k", "偏离超过 k 倍稳健尺度判为命中", 3.0),
            4: (0.0, 1.0, 0.01, 2, "（自定义表达式不使用数值阈值）", "", 0.0),
            5: (0.0, 1.0, 0.01, 2, "（双向模式请用下方两个阈值）", "", 0.0),
        }
        lo, hi, step, dec, title, hint, val = specs[idx]
        self._spec = (lo, hi, step, dec, title, hint, val)
        self.slider.blockSignals(True)
        self.spin.blockSignals(True)
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(dec)
        self.spin.setValue(val)
        self.slider.setMinimum(0)
        self.slider.setMaximum(int(round((hi - lo) / step)))
        self.slider.setValue(int(round((val - lo) / step)))
        self.slider.blockSignals(False)
        self.spin.blockSignals(False)
        self.slider.setEnabled(idx < 4)
        self.spin.setEnabled(idx < 4)
        self.lb_cut_title.setText(title)

        up = self.rb_up.isChecked()
        eff = TM.effect_label("up" if up else "down")
        if idx == 2:
            self.lb_cut_hint.setText(
                f"{eff}达到该百分比即判为命中；{eff}越高表示作用越强。")
        elif idx == 5:
            self.lb_cut_hint.setText(
                "一次运行同时判定两端：抑制率达标记为「抑制剂命中」，z 达标记为「激动剂命中」。")
        else:
            self.lb_cut_hint.setText(hint + ("" if not up or idx >= 4 else
                                             "（激动方向会自动取相反符号判定）"))
        if idx == 4:
            default = ("(activity_pct >= 130) & (z_score >= 2)" if up else
                       "(inhibition_pct >= 60) & (z_score <= -2)")
            if not self.ed_expr.text():
                self.ed_expr.setText(default)

    def _on_slider(self, v: int):
        if not self._spec:
            return
        lo, _, step, _, _, _, _ = self._spec
        self.spin.blockSignals(True)
        self.spin.setValue(lo + v * step)
        self.spin.blockSignals(False)
        self._sync()

    def _on_spin(self, val: float):
        if not self._spec:
            return
        lo, _, step, _, _, _, _ = self._spec
        self.slider.blockSignals(True)
        self.slider.setValue(int(round((val - lo) / step)))
        self.slider.blockSignals(False)
        self._sync()

    # ------------------------------------------------------------ 规则对象
    def rule(self) -> H.HitRule:
        direction = "up" if self.rb_up.isChecked() else "down"
        idx = self.cb_mode.currentIndex()
        cut = float(self.spin.value())
        if idx == 5:
            z = float(self.sp_both_ago.value())
            if getattr(self, "ck_zboth", None) is not None and self.ck_zboth.isChecked():
                return H.HitRule(mode="zboth", direction="both",
                                 zscore_cut=-z, both_ago_z=z)
            return H.HitRule(mode="both", direction="both",
                             both_inh_cut=float(self.sp_both_inh.value()),
                             both_ago_z=z)
        if idx == 0:
            return H.HitRule(mode="zscore", zscore_cut=cut, direction=direction)
        if idx == 1:
            return H.HitRule(mode="bscore", bscore_cut=cut, direction=direction)
        if idx == 2:
            # up 时判定实为 inhibition_pct <= 100 - cut，等价于 激活率 >= cut
            return H.HitRule(mode="inhibition", direction=direction,
                             inhibition_cut=(100.0 - cut) if direction == "up" else cut)
        if idx == 3:
            return H.HitRule(mode="mad", mad_k=cut, direction=direction)
        return H.HitRule(mode="custom", custom_expr=self.ed_expr.text().strip(),
                         direction=direction)

    def _check_expr(self):
        """即时校验自定义表达式，避免跑到第⑤步才报语法错。"""
        txt = self.ed_expr.text().strip()
        if not txt:
            self.lb_expr_check.setText(
                "请填写命中条件，例如 (inhibition_pct >= 60) & (z_score <= -2)")
            self.lb_expr_check.setStyleSheet(f"font-size:12px;color:{theme.WARN};")
            return
        try:
            import numpy as _np
            env = {c: pd.Series([1.0, 2.0, 3.0, 4.0]) for c in
                   ("value", "activity_pct", "inhibition_pct", "z_score",
                    "robust_z", "b_score")}
            mask = H.eval_custom_expr(txt, env, 4)
            self.lb_expr_check.setText(
                f"表达式可解析（示例数据 4 孔命中 {int(_np.asarray(mask).sum())} 个）")
            self.lb_expr_check.setStyleSheet(f"font-size:12px;color:{theme.OK};")
        except Exception as exc:  # noqa: BLE001
            self.lb_expr_check.setText(f"表达式有误：{exc}")
            self.lb_expr_check.setStyleSheet(f"font-size:12px;color:{theme.DANGER};")

    def _sync(self, *_):
        idx = self.cb_mode.currentIndex()
        bscore_on = self.ck_bscore.isChecked()
        if idx == 4:
            self._check_expr()
        else:
            self.lb_expr_check.setText("")
        if idx == 1 and not bscore_on:
            self.lb_rule.setText("B-score 阈值模式需要在「归一化」里勾选计算 B-score")
            self.lb_rule.setStyleSheet(
                f"font-size:13px;color:{theme.DANGER};background:{theme.DANGER_SOFT};"
                f"border-radius:4px;padding:6px 10px;")
        else:
            r = self.rule()
            self.lb_rule.setStyleSheet("")
            self.lb_rule.setObjectName("RuleDesc")
            self.lb_rule.setStyleSheet(
                f"font-family:{theme.MONO};font-size:13px;color:#14508F;font-weight:600;"
                f"background:{theme.ACCENT_SOFT};border:1px solid #A7CBF5;"
                f"border-radius:4px;padding:6px 10px;")
            self.lb_rule.setText(r.describe())

        s = self.session
        s.robust = self.ck_robust.isChecked()
        s.do_bscore = bscore_on
        s.hit_rule = self.rule()
        fname = self.ed_fname.text().strip()
        fexpr = self.ed_fexpr.text().strip()
        s.formulas = [(fname, fexpr)] if (fname and fexpr) else []
        self.changed.emit()

    def on_enter(self):
        self._sync()
