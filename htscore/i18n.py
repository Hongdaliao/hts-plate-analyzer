# -*- coding: utf-8 -*-
# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""报告中英对照：把生成好的中文 HTML 翻成英文（术语用标准 HTS 说法）。

做法：对最终 HTML 文本做「最长优先」的短语替换 + 少量数字模式正则。
只替换报告自己写的中文标签；化合物名、项目名等数据不含中文，不受影响。
"""
from __future__ import annotations

import json
import re
from typing import List, Tuple

# 中文 → 英文（长短语在前，避免被短词抢先替换）
PAIRS: List[Tuple[str, str]] = [

    ("抑制率（相对阴性）", "Inhibition (vs negative control)"),
    ("激活率（相对阴性）", "Activation (vs negative control)"),
    # ---- 页面/标签 ----
    ("高通量筛选汇总报告", "High-throughput screening summary"),
    ("高通量筛选结果简报", "High-throughput screening summary"),
    ("板报告", "Plate report"),
    ("QC 总览", "QC overview"),
    ("板间可比性", "Plate comparability"),
    ("命中汇总", "Hit summary"),
    ("命中聚类", "Hit clustering"),
    ("命中结构", "Hit structures"),
    ("化学空间 PCA", "Chemical space (PCA)"),
    ("孔位热图", "Well heatmap"),
    ("片段富集", "Fragment enrichment"),
    ("质控", "QC"),
    ("分布", "Distribution"),
    # ---- 指标名 ----
    ("信号中位数", "Signal median"),
    ("原始读数分布", "Raw readout distribution"),
    ("原始读数", "Raw readout"),
    ("原始信号", "Raw signal"),
    ("抑制率 %", "Inhibition %"),
    ("激活率 %", "Activation %"),
    ("抑制率", "Inhibition %"),
    ("激活率", "Activation %"),
    ("激活剂", "Activator"),
    ("抑制剂", "Inhibitor"),
    ("激动剂", "Agonist"),
    ("稳健 z", "Robust z"),
    ("命中率", "Hit rate"),
    ("命中数", "Hit count"),
    ("命中化合物", "Hit compounds"),
    ("命中 / 背景", "Hits / background"),
    ("化合物孔", "Compound wells"),
    ("总化合物孔", "Total compound wells"),
    ("库板", "Library plate"),
    ("板数", "Plates"),
    ("孔数", "Wells"),
    ("化合物序号（按化合物库板号从小到大）",
     "Compound index (ordered by library plate number)"),
    ("化合物序号", "Compound index"),
    ("全部化合物孔：", "All compound wells: "),
    ("全部化合物孔", "All compound wells"),
    ("超出显示范围", "Out of display range"),
    ("已压到边界", "clamped to axis limit"),
    ("压到边界", "clamped to axis limit"),
    ("信号升高（激活/激动）", "signal up (activation)"),
    ("信号降低（抑制）", "signal down (inhibition)"),
    ("越高越强", "higher = stronger"),
    ("信号/背景比 S/B", "Signal-to-background S/B"),
    ("警戒 20%", "limit 20%"),
    ("合格线 0.5", "pass line 0.5"),
    ("阴性对照 CV", "Negative-control CV"),
    ("阴性 CV", "Negative CV"),
    ("每块板 Z′ 因子", "Z-prime factor per plate"),
    ("每块板命中数", "Hit count per plate"),
    ("各板信号中位数（批次漂移）", "Signal median per plate (batch drift)"),
    ("各板原始读数分布", "Raw readouts per plate"),
    ("各板 z-score 分布", "z-score per plate"),
    ("各板 B-score 分布（行列校正后残差）", "B-score per plate (row/col-corrected)"),
    ("分布（已按板内对照归一化）", "distribution (plate-normalized)"),
    ("化合物孔读数分布", "Compound-well readouts"),
    ("双", "dual"),
    ("双向", "dual-direction"),
    ("双向：抑制（z<0）+ 激活（z>0）", "dual: inhibition (z<0) + activation (z>0)"),
    ("双向（z 口径）", "dual-direction (z-based)"),
    ("：抑制剂 z-score", ": inhibitor z-score"),
    (" 或 激动剂 z-score", " or activator z-score"),
    # ---- 图例 / 提示 ----
    ("富集倍数（命中占比 / 背景占比）", "Fold enrichment (hit rate / background rate)"),
    ("富集倍数", "Fold enrichment"),
    ("富集", "Enrichment"),
    ("命中占比", "hit rate"),
    ("背景占比", "background rate"),
    ("命中", "Hits"),
    ("背景", "background"),
    ("家族大小（颜色 = 族内平均 Tanimoto 相似度）",
     "Family size (color = mean intra-family Tanimoto)"),
    ("族内平均相似度", "Mean intra-family similarity"),
    ("族内相似度", "Intra-family similarity"),
    ("最大家族", "Largest family"),
    ("家族数", "Families"),
    ("家族", "Family"),
    ("单例家族占比", "Singleton fraction"),
    ("解释方差：", "Explained variance: "),
    ("|z-score| 越大偏离越强", "larger |z-score| = stronger deviation"),
    ("|z-score| 从大到小", "by |z-score| descending"),
    ("从高到低", "high to low"),
    ("参考 2", "Ref. 2"),
    ("按列扫描（同列=同一列孔位）", "scan by column"),
    ("组装单板报告与汇总报告。", ""),
    ("阈值-命中数曲线", "Threshold vs hit count"),
    ("阈值", "Threshold"),
    ("命中规则", "Hit rule"),
    ("孔位热图", "Well heatmap"),
    ("板热图", "Plate heatmap"),
    ("分子量", "MW"),
    ("氢键供体数", "HBD"),
    ("氢键受体数", "HBA"),
    ("环数", "Rings"),
    ("命中富集的", "Enriched in hits: "),
    ("高频规则：", "Frequent rules: "),
    ("命中/片段结构的 2D 网格 + 3D 交互查看器 + SDF 下载。",
     "2D grid of hit/fragment structures, 3D viewer and SDF download."),
    ("命中结构", "Hit structures"),
    ("排序，共 ", " sorted; "),
    ("条，可点表头排序 / 搜索框过滤）</h3>", " rows; click headers to sort, use search box)</h3>"),
    ("等信息。</div></div>", " and more.</div></div>"),
    ("上：原始读数，看批次漂移；中、下：按板内对照归一化后，看是否已消除板间差异。",
     "Top: raw readouts (batch drift); middle/bottom: plate-normalized (batch effect removed)."),
    ("高于/低于", "above/below"),
    # ---- 统计/质控文字 ----
    ("Z′ ≥ 0.5 的板", "Plates with Z-prime >= 0.5"),
    ("Z′ 中位数", "Z-prime median"),
    ("Z′", "Z-prime"),
    ("命中规则 ｜", "Hit rule |"),
    ("个 3D 结构（SDF，可用 PyMOL/Chimera 打开）",
     " 3D structures (SDF, open with PyMOL/Chimera)"),
    ("个单例命中，这里只画前 ", " singleton hits, showing first "),
    ("个命中含 PAINS/BRENK/NIH 告警，其中 PAINS ",
     " hits carry PAINS/BRENK/NIH alerts, PAINS "),
    ("个孔超出显示范围（", " wells out of display range ("),
    ("），已压到边界，悬停可看真值", "), clamped to the axis limit; hover for true value"),
    ("另有", "additional"),
    ("个，代表 ★", " families; representative ★"),
    ("个，各自成族，骨架互不相似）</h3>", " families with distinct scaffolds)</h3>"),
    ("个，未截断；SMARTS 形式，* 为连接点）</h3>",
     " fragments, untruncated; SMARTS with * as attachment)</h3>"),
    ("个，背景抽样 ", " , background sampled "),
    ("个；全部结构见「命中结构」页。</div>", " ; see the Hit structures tab for all.</div>"),
    ("个。", "."),
    ("个</div>", "</div>"),
    ("（成员较多，仅画前 ", " (large family, first "),
    ("（按富集倍数排序）", "(sorted by fold enrichment)"),
    ("（越高越强） ｜ 判定规则：", "(higher = stronger) | rule: "),
    ("（颜色=化合物库板号，x=化合物序号）", " (color = library plate, x = compound index)"),
    ("，族内平均相似度 ", ", mean intra-family similarity "),
    ("，可点表头排序", ", click headers to sort"),
    ("块板 ｜ 命中规则：", " plates | hit rule: "),
    ("｜ 化合物孔 ", " | compound wells "),
    ("｜ 命中 ", " | hits "),
    ("｜ 效应量：", " | effect: "),
    ("｜ 族内平均相似度 ", " | mean intra-family similarity "),
    (" × 板", " x plates"),
    ("个 ｜ ", " | "),
    (" 个。", "."),
    (" 个</div>", "</div>"),
    (" 个", " wells"),
    (" 条。", " rows."),
    (" 个单例命中", " singleton hits"),
    ("孔 %{y}%{x}<br>%{z:.3f}<extra></extra>", "well %{y}%{x}<br>%{z:.3f}<extra></extra>"),
    ("孔 %{x}<br>", "well %{x}<br>"),
    ("真值 %{customdata[", "true %{customdata["),
    ("%{x}<br>%{y} 个<extra></extra>", "%{x}<br>%{y} wells<extra></extra>"),
    ("板 %{customdata[0]}（库板 %{customdata[1]}）<br>孔 %{customdata[2]}<br>",
     "plate %{customdata[0]} (library %{customdata[1]})<br>well %{customdata[2]}<br>"),
    ("超出显示范围：板 ", "Out of display range: plate "),
    ("https", "https"),
    # ---- 面板/按钮 ----
    ("隐藏调图控件", "Hide chart controls"),
    ("显示调图控件", "Show chart controls"),
    ("导出 PDF", "Export PDF"),
    ("自动范围", "Auto range"),
    ("存 PNG", "Save PNG"),
    ("点大小", "Point size"),
    ("透明度", "Opacity"),
    ("显示压边点", "Show clamped points"),
    ("应用", "Apply"),
    ("滚轮缩放 · 拖动平移 · 双击复位", "scroll = zoom · drag = pan · double-click = reset"),
    ("纵轴指标", "Y metric"),
    ("可切换纵轴指标；下方控件可调范围 / 阈值线 / 点样式",
     "Switch the Y metric; controls below adjust range / threshold lines / point style"),
    ("每个点是一个化合物孔：x 为化合物序号（按化合物库配对板号的数字顺序，板内按行/列），颜色区分库板（右侧 colorbar）；虚线为当前命中规则的阈值；超出显示范围的极端点用紫色三角压到上下边界（悬停可看真值），避免主数据被压扁。右上按钮可切换 纵轴指标 = z-score / 抑制率 / 激活率 / 原始读数。",
     "Each point is a compound well: x = compound index (ordered by library plate number, then row/column), color = library plate (colorbar on the right); dashed lines are the current hit-rule thresholds; extreme values beyond the display range are clamped to the axis limits as purple triangles (hover for the true value). The buttons above switch the Y metric: z-score / inhibition / activation / raw readout."),
    ("Z′ = 0.49 < 0.5，该板数据质量不足", "Z-prime = 0.49 < 0.5, plate quality insufficient"),
    ("该板数据质量不足", "plate quality insufficient"),
    ("动态范围偏小", "small dynamic range"),
    ("未找到 Positive 对照孔", "no Positive control wells"),
    ("未找到 Negative 对照孔", "no Negative control wells"),
]

# 数字模式（先匹配正则，再走短语表）
REGEX: List[Tuple[str, str]] = [
    (r"命中 (\d[\d,]*) 个", r"\1 hits"),
    (r"(\d[\d,]*) 个孔", r"\1 wells"),
    (r"(\d[\d,]*) 块板", r"\1 plates"),
    (r"(\d+) 个命中", r"\1 hits"),
    (r"(\d+) 条记录", r"\1 rows"),
    (r"命中 (\d+) / 背景 (\d+)", r"hits \1 / background \2"),
    (r"(\d[\d,]*) 个化合物孔", r"\1 compound wells"),
    (r"Z′ = ([-\d.]+)", r"Z-prime = \1"),
]

# 长句/补充对照（完整句子放这里，保证在短词之前整句替换）
EXTRA: List[Tuple[str, str]] = [
    ("每个点是一个化合物孔：x 为化合物序号（按<b>化合物库配对板号的数字顺序</b>，"
     "板内按行/列），颜色区分库板（右侧 colorbar）；虚线为<b>当前命中规则</b>的阈值；"
     "超出显示范围的极端点用紫色三角压到上下边界（悬停可看真值），"
     "避免主数据被压扁。右上按钮可切换 纵轴指标 = z-score / 抑制率 / 激活率 / 原始读数。",
     "Each point is a compound well: x = compound index (ordered by library plate number, "
     "then row/column), color = library plate (colorbar right); dashed lines are the current "
     "hit-rule thresholds; extreme values outside the display range are clamped to the axis "
     "limits as purple triangles (hover for the true value) so the main cloud stays readable. "
     "Buttons above switch the Y metric: z-score / inhibition % / activation % / raw readout."),
    ("可切换纵轴指标；下方控件可调范围 / 阈值线 / 点样式",
     "Switch the Y metric; controls below adjust range / threshold lines / point style"),
    ("上：原始读数，看批次漂移；中、下：按板内对照归一化后，看是否已消除板间差异。",
     "Top: raw readouts (batch drift); middle/bottom: plate-normalized (batch effect removed)."),
    ("未能聚类：命中数过少、", "Clustering skipped: too few hits, "),
    ("缺少 SMILES，或未启用聚类。", "missing SMILES, or clustering not enabled."),
    ("背景为全库随机抽样（上限可调）。若命中点聚成簇，说明骨架集中、",
     "Background sampled randomly from the full library (cap adjustable). Clustered hits "
     "suggest a focused scaffold, "),
    ("值得追；若均匀铺开，说明命中彼此无关，可能是个别化合物的偶然信号。",
     "worth following up; a uniform spread means the hits are unrelated and may be "
     "chance signals from individual compounds."),
    ("按板实际行列（96 / 384 / 1536）。用于识别边缘效应、加样错误、",
     "Actual rows/columns of the plate (96 / 384 / 1536); helps spot edge effects, pipetting errors, "),
    ("某行/列系统性偏差。", "and row/column systematic bias."),
    ("富集倍数 = 命中组片段占比 / 全库背景占比。",
     "Fold enrichment = fragment share among hits / background share. "),
    ("只看绝对频次会被「库里本来就多」的片段误导，这里按富集度排序。",
     "Absolute counts are biased by fragments that are common in the library, so ranking "
     "is by enrichment. "),
    ("背景为全库随机抽样 ", "background: random library sample "),
    ("rdkit 内联 SVG，离线可见，可直接截图。",
     "Inline rdkit SVG, visible offline, ready to screenshot."),
    ("2D 结构（按", "2D structures ("),
    (" 个，未截断）", " entries, untruncated)"),
    ("排序，共", " sorted; "),

    ("命中方向：", "Hit direction: "),
    ("命中化合物明细（", "Hit compounds ("),
    (" 条，可点表头排序 / 搜索框过滤）", " rows; sortable, with search box)"),
    ("逐板QC表", "Per-plate QC table"),
    ("y 范围", "Y range"),
    ("x 范围", "X range"),
    ("改线1", "Set line1"),
    ("改线2", "Set line2"),
    ("线1", "Line1"),
    ("线2", "Line2"),
    ("过滤…", "Filter…"),
    ("如：HTS 初筛结果简报", "e.g. HTS primary screen – brief"),
    ("一句话结论 / 关键数字 / 后续计划", "one-line conclusion / key numbers / next steps"),
    ("标题（中文）", "Title (Chinese)"),
    ("提要（中文，可多行）", "Summary (Chinese, multi-line)"),
    ("取消", "Cancel"),
    ("导出 PDF（按你当前调好的图）", "Export PDF (current chart settings)"),
    ("勾选要放进 PDF 的模块；图按你刚才调好的范围/指标截图，表格按当前排序。",
     "Select sections to include; charts use your current range/metric, tables keep "
     "their current sorting."),
    ("生成后自动下载 PDF（自绘页面，不含浏览器页眉/页脚/网址）；",
     "The PDF is generated and downloaded directly (no browser header/footer/URL); "),
    ("若浏览器拦截下载，请允许本站点下载。",
     "if the browser blocks it, allow downloads for this page."),
    ("下载 PDF（中文）", "Download PDF (Chinese)"),
    ("下载 PDF（English）", "Download PDF (English)"),
    ("PDF 已生成（", "PDF ready ("),
    (" 页，", " pages, "),
    ("若没有自动下载，点这里保存：", "If the download did not start, save it here: "),
    ("保存 ", "Save "),
    ("正在准备…", "Preparing…"),
    ("正在截图 ", "Capturing chart "),
    ("正在整页渲染 ", "Rendering page "),
    ("PDF 已生成", "PDF ready"),
    ("（该图未能导出）", "(chart not exported)"),
    ("请至少勾选一个模块", "Select at least one section"),
    ("筛选结果简报", "screening summary"),
    ("抑制（z<0）+ 激活（z>0）", "inhibition (z<0) + activation (z>0)"),
    ("效应量", "effect size"),
    ("绝对值", "abs"),
    ("或", "or"),
    ("且", "and"),
    ("方向：", "direction: "),
    ("命中数过少", "too few hits"),
    ("筛选报告索引", "Report index"),
    ("汇总报告（可交互）", "Summary report (interactive)"),
    ("块板）", " plates)"),
    ("信号/背景比 S/B", "Signal-to-background S/B"),
    ("信号/背景比", "Signal-to-background ratio"),
    ("信号/背景", "Signal-to-background"),
    ("背景比", "background ratio"),
    ("信号", "Signal"),
    ("阳性对照", "Positive control"),
    ("阴性对照", "Negative control"),
    ("分析设置", "Analysis settings"),
    ("本次未启用", "not enabled in this run: "),
    ("片段富集分析", "fragment enrichment"),
    ("行/列", "row/column"),
    ("校正", "correction"),
    ("模式", "mode"),
    ("分析", "analysis"),
]


def _ordered():
    pairs = [(a, b) for a, b in (PAIRS + EXTRA) if a and a != b]
    pairs.sort(key=lambda kv: -len(kv[0]))
    return pairs


_ORDERED = _ordered()


def translate_text(s: str) -> str:
    """把一段中文翻成英文（用于标题、规则描述等纯文本）。"""
    if not s or not re.search(r"[\u4e00-\u9fff]", s):
        return s
    out = s
    for a, b in _ORDERED:
        if a in out:
            out = out.replace(a, b)
    for pat, rep in REGEX:
        out = re.sub(pat, rep, out)
    # 兜底：英文版里仍含中文的说明块整块删掉，避免中英混排
    def _drop_cn_block(m):
        return "" if re.search(r"[\u4e00-\u9fff]", m.group(0)) else m.group(0)
    out = re.sub(r'<div class="note"[^>]*>.*?</div>', _drop_cn_block, out,
                 flags=re.S)
    out = re.sub(r'<div class="warnbox"[^>]*>.*?</div>', _drop_cn_block, out,
                 flags=re.S)
    return out


def _json_esc(s: str) -> str:
    """把字符串转成 plotly JSON 里的转义形式（只保留 ASCII 转义）。"""
    try:
        return json.dumps(s, ensure_ascii=True)[1:-1]
    except Exception:  # noqa: BLE001
        return s


def translate_html(html: str) -> str:
    """把生成的报告 HTML 整体翻成英文（只替换报告自身的中文标签）。

    plotly 会把中文写进 JSON 时转义成 \\uXXXX，所以除了原文替换，
    还要替换「转义形式」。逐字解码成真字符是错的：遇到代理对（\\ud8xx）
    会生成非法字符，写文件时直接抛 UnicodeEncodeError。
    """
    out = html
    for a, b in _ORDERED:
        if a in out:
            out = out.replace(a, b)
    esc_pairs = [(_json_esc(a), _json_esc(b)) for a, b in _ORDERED]
    for a, b in esc_pairs:
        if a and a != b and a in out:
            out = out.replace(a, b)
    for pat, rep in REGEX:
        out = re.sub(pat, rep, out)
    return out

def cjk_left(html: str) -> int:
    """统计残留中文，用于自检。"""
    return len(re.findall(r"[\u4e00-\u9fff]", html))
