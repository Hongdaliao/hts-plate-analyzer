# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""结果 Excel 导出（LHD 风格，但列名统一 + 内置公式说明页）。

列名口径（与报告、工作簿一致）：
    Signal Normalize to DMSO   = 100 × Lum / 阴性均值
    Inhibition % (vs controls) = 100 × (阴性均值 − Lum) / (阴性均值 − 阳性均值)
    Activity % (vs controls)   = 100 − Inhibition %
    Z-score (vs DMSO)          = (Lum − 阴性均值) / 阴性SD
    Z-score (vs sample wells)  = (Lum − 样品均值) / 样品SD

输出的「计算公式」页除了文字公式，还带一段**可复算的 Excel 公式**（引用同页参数单元格），
打开文件即可看到每个指标是怎么算出来的。
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Dict, Optional

import numpy as np
import pandas as pd

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    OPENPYXL_OK = True
except Exception:  # noqa: BLE001
    OPENPYXL_OK = False

COL_ALL = [
    ("Number", 7), ("Plate", 14), ("Well", 8), ("Status", 11), ("Lum", 12),
    ("Signal Normalize to DMSO", 14), ("Inhibition % (vs controls)", 14),
    ("Activity % (vs controls)", 14), ("Z-score (vs DMSO)", 14),
    ("Z-score (vs sample wells)", 15), ("Results", 11),
    ("Compound ID", 20), ("Compound name", 22), ("SMILES", 46),
    ("Molecular Weight", 12),
]

HDR_FILL = PatternFill("solid", fgColor="1F4E8C")
HDR_FONT = Font(color="FFFFFF", bold=True, size=10)
SUB_FILL = PatternFill("solid", fgColor="EEF2F8")
TITLE_FONT = Font(bold=True, size=12, color="1F4E8C")
THIN = Side(style="thin", color="D9DEE7")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _plate_stats(df: pd.DataFrame) -> Dict[str, dict]:
    """逐板算对照/样品参数。"""
    out: Dict[str, dict] = {}
    for pid, g in df.groupby("plate_id", sort=False):
        def stat(status):
            v = g.loc[g["status"] == status, "value"].dropna()
            if not len(v):
                return dict(n=0, mean=np.nan, sd=np.nan)
            return dict(n=int(len(v)), mean=float(v.mean()),
                        sd=float(v.std(ddof=1)) if len(v) > 1 else np.nan)
        neg, pos, smp = stat("Negative"), stat("Positive"), stat("Sample")
        k = (neg["mean"] / (neg["mean"] - pos["mean"])
             if pos["n"] and neg["n"] and not np.isclose(neg["mean"] - pos["mean"], 0)
             else np.nan)
        a = (neg["mean"] / neg["sd"]
             if neg["n"] and neg["sd"] and not np.isclose(neg["sd"], 0) else np.nan)
        m = (smp["sd"] / neg["sd"]
             if smp["n"] and neg["sd"] and not np.isclose(neg["sd"], 0) else np.nan)
        b = ((smp["mean"] - neg["mean"]) / neg["sd"]
             if smp["n"] and neg["sd"] and not np.isclose(neg["sd"], 0) else np.nan)
        out[str(pid)] = dict(neg=neg, pos=pos, smp=smp, k=k, a=a, m=m, b=b)
    return out


def _metric_values(df: pd.DataFrame, stats: Dict[str, dict]) -> pd.DataFrame:
    d = df.copy()
    lums = d["value"].to_numpy(dtype="float")
    norm, inh, act, z_neg, z_smp = (np.full(len(d), np.nan) for _ in range(5))
    pids = d["plate_id"].astype(str).to_numpy()
    for i, (pid, x) in enumerate(zip(pids, lums)):
        st = stats.get(pid)
        if not st:
            continue
        neg, pos, smp = st["neg"], st["pos"], st["smp"]
        if neg["mean"] and not np.isclose(neg["mean"], 0):
            norm[i] = 100.0 * x / neg["mean"]
        denom = neg["mean"] - pos["mean"]
        if denom and not np.isclose(denom, 0):
            act[i] = 100.0 * (x - pos["mean"]) / denom
            inh[i] = 100.0 - act[i]
        if neg["sd"] and not np.isclose(neg["sd"], 0):
            z_neg[i] = (x - neg["mean"]) / neg["sd"]
        if smp["sd"] and not np.isclose(smp["sd"], 0):
            z_smp[i] = (x - smp["mean"]) / smp["sd"]
    d["norm"] = norm
    d["inh"] = inh
    d["act"] = act
    d["z_neg"] = z_neg
    d["z_smp"] = z_smp
    return d


def _write_header(ws, row: int, cols):
    for j, (name, width) in enumerate(cols, start=1):
        c = ws.cell(row=row, column=j, value=name)
        c.fill, c.font, c.border = HDR_FILL, HDR_FONT, BOX
        c.alignment = Alignment(horizontal="center", vertical="center",
                                wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = width
    ws.row_dimensions[row].height = 30
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def _write_rows(ws, start_row: int, rows):
    for i, r in enumerate(rows):
        for j, v in enumerate(r, start=1):
            c = ws.cell(row=start_row + i, column=j, value=v)
            c.border = BOX
            if isinstance(v, float):
                c.number_format = "0.000"


def write_workbook(all_df: pd.DataFrame, qc_df: Optional[pd.DataFrame], outpath: str,
                   rule_desc: str = "", version: str = "",
                   title: str = "HTS 筛选结果") -> str:
    """生成结果工作簿；返回文件路径（openpyxl 不可用时返回 ""）。"""
    if not OPENPYXL_OK:
        return ""
    stats = _plate_stats(all_df)
    d = _metric_values(all_df, stats)
    d["Results"] = np.where(d.get("is_hit", False).astype(bool), "Hit",
                            d["status"])

    def rows_of(sub: pd.DataFrame):
        out = []
        for i, (_, r) in enumerate(sub.iterrows(), start=1):
            out.append([
                i, str(r["plate_id"]), str(r["well"]), str(r["status"]),
                float(r["value"]) if pd.notna(r["value"]) else None,
                round(float(r["norm"]), 3) if pd.notna(r["norm"]) else None,
                round(float(r["inh"]), 3) if pd.notna(r["inh"]) else None,
                round(float(r["act"]), 3) if pd.notna(r["act"]) else None,
                round(float(r["z_neg"]), 4) if pd.notna(r["z_neg"]) else None,
                round(float(r["z_smp"]), 4) if pd.notna(r["z_smp"]) else None,
                str(r["Results"]),
                str(r.get("compound_id") or ""), str(r.get("name") or ""),
                str(r.get("smiles") or ""),
                (round(float(r["mw"]), 3) if "mw" in sub.columns
                 and pd.notna(r.get("mw")) else None),
            ])
        return out

    hits = d[d["Results"] == "Hit"]

    wb = Workbook()
    # ---------- all_result ----------
    ws = wb.active
    ws.title = "all_result_Summary"
    _write_header(ws, 1, COL_ALL)
    _write_rows(ws, 2, rows_of(d))
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COL_ALL))}{len(d) + 1}"

    # ---------- Hits Summary ----------
    ws2 = wb.create_sheet("Hits Summary")
    _write_header(ws2, 1, COL_ALL)
    _write_rows(ws2, 2, rows_of(hits))
    if len(hits):
        ws2.auto_filter.ref = f"A1:{get_column_letter(len(COL_ALL))}{len(hits) + 1}"

    # ---------- QC ----------
    ws3 = wb.create_sheet("QC_Summary")
    qcols = [("Plate", 16), ("Feature", 13), ("Status", 11), ("Size", 8),
             ("Mean", 12), ("SD", 12), ("Variance", 14), ("Z Factor", 11),
             ("Assay Window", 13), ("CV_Pos", 10), ("CV_Neg", 10), ("Note", 34)]
    _write_header(ws3, 1, qcols)
    qc_rows = []
    for pid, st in stats.items():
        neg, pos, smp = st["neg"], st["pos"], st["smp"]
        zf = (1 - 3 * (pos["sd"] + neg["sd"]) / abs(neg["mean"] - pos["mean"])
              if min(neg["sd"], pos["sd"]) and abs(neg["mean"] - pos["mean"]) > 0
              else np.nan)
        win = (neg["mean"] / pos["mean"] if pos["mean"] else np.nan)
        cvp = 100 * pos["sd"] / pos["mean"] if pos["mean"] else np.nan
        cvn = 100 * neg["sd"] / neg["mean"] if neg["mean"] else np.nan
        for sname, s in (("Sample", smp), ("Positive", pos), ("Negative", neg)):
            qc_rows.append([str(pid), "Luminescence", sname, s["n"],
                            round(s["mean"], 3) if pd.notna(s["mean"]) else None,
                            round(s["sd"], 3) if pd.notna(s["sd"]) else None,
                            round(s["sd"] ** 2, 3) if pd.notna(s["sd"]) else None,
                            round(float(zf), 4) if pd.notna(zf) else None,
                            round(float(win), 4) if pd.notna(win) else None,
                            round(float(cvp), 3) if pd.notna(cvp) else None,
                            round(float(cvn), 3) if pd.notna(cvn) else None,
                            ""])
    _write_rows(ws3, 2, qc_rows)

    # ---------- 计算公式 ----------
    ws4 = wb.create_sheet("计算公式")
    ws4.column_dimensions["A"].width = 24
    ws4.column_dimensions["B"].width = 52
    ws4.column_dimensions["C"].width = 52
    ws4.column_dimensions["D"].width = 46
    r = 1
    ws4.cell(row=r, column=1, value=title + " · 计算公式说明").font = TITLE_FONT
    r += 1
    ws4.cell(row=r, column=1,
             value=f"生成时间：{datetime.now():%Y-%m-%d %H:%M}　客户端版本：{version}"
                   f"　命中规则：{rule_desc}")
    r += 2

    ws4.cell(row=r, column=1, value="一、各指标公式").font = Font(bold=True, size=11)
    r += 1
    head = ["指标（列名）", "公式", "等价关系（可互算）", "用途 / 是否跨板可比"]
    for j, h in enumerate(head, start=1):
        c = ws4.cell(row=r, column=j, value=h)
        c.fill, c.font, c.border = HDR_FILL, HDR_FONT, BOX
    r += 1
    formulas = [
        ("Signal Normalize to DMSO",
         "100 × Lum / 阴性对照(DMSO)均值",
         "= 100 − 抑制率(仅阴性口径)",
         "直观百分比：100% = DMSO 水平；可跨板比较"),
        ("Inhibition % (vs controls)",
         "100 × (阴性均值 − Lum) / (阴性均值 − 阳性均值)",
         "= k × (100 − Signal Normalize)；k = 阴性均值/(阴性均值−阳性均值)",
         "报告判命中阈值（30% / 50%）；与阳性对照绑定"),
        ("Activity % (vs controls)",
         "100 × (Lum − 阳性均值) / (阴性均值 − 阳性均值)",
         "= 100 − Inhibition %",
         "阴性对照=100、阳性对照=0 的活性刻度"),
        ("Z-score (vs DMSO)",
         "(Lum − 阴性均值) / 阴性SD",
         "= a × (Signal Normalize/100 − 1)；a = 阴性均值/阴性SD",
         "标准筛选 z：Z≤−3 抑制 / Z≥3 激活；可跨板比较"),
        ("Z-score (vs sample wells)",
         "(Lum − 样品均值) / 样品SD",
         "= m × Z(vs DMSO) + b；m = 样品SD/阴性SD，b = (样品均值−阴性均值)/阴性SD",
         "仅板内排序/找离群；SD 会被强命中撑大，不可跨板"),
        ("Results",
         "按命中规则判定（本文件：" + (rule_desc or "见报告") + "）",
         "Hit / Positive / Negative / Sample",
         "命中结果列"),
        ("Z Factor（QC 页）",
         "1 − 3×(阳性SD + 阴性SD)/|阴性均值 − 阳性均值|",
         "≥0.5 为合格",
         "板级质控：越大分离越好"),
        ("Assay Window（QC 页）",
         "阴性均值 / 阳性均值",
         "S/B，一般 ≥2",
         "信号窗口"),
    ]
    for row in formulas:
        for j, v in enumerate(row, start=1):
            c = ws4.cell(row=r, column=j, value=v)
            c.border = BOX
            c.alignment = Alignment(wrap_text=True, vertical="top")
        ws4.row_dimensions[r].height = 34
        r += 1

    r += 1
    ws4.cell(row=r, column=1, value="二、本文件使用的参数（逐板）").font = Font(bold=True, size=11)
    r += 1
    ph = ["Plate", "n(阴性)", "阴性均值", "阴性SD", "n(阳性)", "阳性均值", "阳性SD",
          "n(样品)", "样品均值", "样品SD", "k", "a", "m", "b"]
    for j, h in enumerate(ph, start=1):
        c = ws4.cell(row=r, column=j, value=h)
        c.fill, c.font, c.border = HDR_FILL, HDR_FONT, BOX
        c.alignment = Alignment(horizontal="center", wrap_text=True)
        ws4.column_dimensions[get_column_letter(j)].width = max(
            ws4.column_dimensions[get_column_letter(j)].width or 0, 12)
    r += 1
    param_rows = {}
    for pid, st in stats.items():
        neg, pos, smp = st["neg"], st["pos"], st["smp"]
        vals = [str(pid), neg["n"], round(neg["mean"], 3), round(neg["sd"], 3),
                pos["n"], round(pos["mean"], 3), round(pos["sd"], 3),
                smp["n"], round(smp["mean"], 3), round(smp["sd"], 3),
                round(st["k"], 6), round(st["a"], 6), round(st["m"], 6),
                round(st["b"], 6)]
        param_rows[pid] = r
        for j, v in enumerate(vals, start=1):
            c = ws4.cell(row=r, column=j, value=v)
            c.border = BOX
            if isinstance(v, float):
                c.number_format = "0.000"
        r += 1

    r += 1
    ws4.cell(row=r, column=1, value="三、复算示例（下面 C/D/E/F 列是真正的 Excel 公式）").font = Font(bold=True, size=11)
    r += 1
    eh = ["孔位", "Lum", "Signal Normalize to DMSO", "Inhibition %", "Z-score (vs DMSO)",
          "Z-score (vs sample wells)", "与数据页偏差(应≈0)"]
    for j, h in enumerate(eh, start=1):
        c = ws4.cell(row=r, column=j, value=h)
        c.fill, c.font, c.border = HDR_FILL, HDR_FONT, BOX
        c.alignment = Alignment(horizontal="center", wrap_text=True)
    r += 1
    sample = d[(d["status"] == "Sample")].head(5)
    if len(sample):
        pid0 = str(sample.iloc[0]["plate_id"])
        p0 = param_rows.get(pid0, r - 1)
        for k, (_, rr) in enumerate(sample.iterrows()):
            ws4.cell(row=r, column=1, value=str(rr["well"])).border = BOX
            c = ws4.cell(row=r, column=2, value=float(rr["value"]))
            c.border = BOX
            ws4.cell(row=r, column=3,
                     value=f"=100*B{r}/$C${p0}").number_format = "0.000"
            ws4.cell(row=r, column=4,
                     value=f"=100*($C${p0}-B{r})/($C${p0}-$F${p0})").number_format = "0.000"
            ws4.cell(row=r, column=5,
                     value=f"=(B{r}-$C${p0})/$D${p0}").number_format = "0.0000"
            ws4.cell(row=r, column=6,
                     value=f"=(B{r}-$I${p0})/$J${p0}").number_format = "0.0000"
            ws4.cell(row=r, column=7,
                     value=f"=ROUND(C{r}-{round(float(rr['norm']), 6)},6)")
            for j in range(3, 8):
                ws4.cell(row=r, column=j).border = BOX
            r += 1
        ws4.cell(row=r + 1, column=1,
                 value="说明：C/D/E/F 列公式引用「二、本文件使用的参数」里该板的参数单元格；"
                       "G 列 = 公式结果 − 数据页里存的数值，应≈0。")

    # ---------- 指标说明 ----------
    ws5 = wb.create_sheet("指标说明")
    ws5.column_dimensions["A"].width = 28
    ws5.column_dimensions["B"].width = 96
    ws5.cell(row=1, column=1, value="列名 ↔ 用途速查").font = TITLE_FONT
    quick = [
        ("Lum", "仪器原始读数（本表一切换算的源头）"),
        ("Signal Normalize to DMSO", "100×Lum/阴性均值；100% = 与 DMSO 同水平，可跨板比较"),
        ("Inhibition % (vs controls)", "相对 阳性/阴性 对照的抑制率；报告判命中用的就是它（30% 或 50%）"),
        ("Activity % (vs controls)", "100 − 抑制率；阴性=100、阳性=0"),
        ("Z-score (vs DMSO)", "以阴性对照为基准的标准 z：Z≤−3 抑制、Z≥3 激活；建议用它做判定"),
        ("Z-score (vs sample wells)", "以本板 320 个样品孔为基准的 z：只适合板内排序，别用来跨板/跨天比较"),
        ("Results", "该孔按本文件命中规则判定的结果（Hit / Positive / Negative / Sample）"),
        ("Compound ID / name / SMILES / MW", "由化合物库映射表并入；未映射的孔留空"),
    ]
    for i, (a, b) in enumerate(quick, start=2):
        ca = ws5.cell(row=i, column=1, value=a)
        ca.font = Font(bold=True)
        ca.alignment = Alignment(vertical="top", wrap_text=True)
        ws5.cell(row=i, column=2, value=b).alignment = Alignment(
            vertical="top", wrap_text=True)
        ws5.row_dimensions[i].height = 26

    os.makedirs(os.path.dirname(os.path.abspath(outpath)) or ".", exist_ok=True)
    wb.save(outpath)
    return outpath
