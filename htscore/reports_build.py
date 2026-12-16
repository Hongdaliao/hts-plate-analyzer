# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""组装单板报告与汇总报告。"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from . import chemspace as CS
from . import fragments as frag
from . import i18n
from . import report as R
from . import structures as ST
from . import terms as TM


# ---------------------------------------------------------------- 工具


def _kpi(label: str, value: str, cls: str = "") -> str:
    return f'<div class="kpi {cls}"><div class="k">{label}</div><div class="v">{value}</div></div>'


def matrix_of(df: pd.DataFrame, metric: str) -> pd.DataFrame:
    m = df.pivot_table(index="row", columns="col", values=metric, aggfunc="mean")
    m = m.reindex(sorted(m.index))
    m = m[sorted(m.columns)]
    return m


def _qc_class(z: float) -> str:
    if not np.isfinite(z):
        return ""
    return "ok" if z >= 0.5 else ("warn" if z >= 0 else "bad")


def _pct(x) -> str:
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.1f}%"


def _num(x, nd=2) -> str:
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{nd}f}"


def _smi(s) -> str:
    return "" if s is None or not isinstance(s, str) else s


def hit_items(hits_df: pd.DataFrame, max_2d: int = 0, max_3d: int = 0,
              direction: str = "down"):
    """把命中表整理成结构卡片数据。

    返回 (items_3d, df_2d)：
      items_3d 用于 3D 查看器和 SDF 导出（构象生成耗时，可单独限流）
      df_2d    用于 2D 结构网格
    均按效应量（抑制率 / 激活率）从高到低排序。
    max_2d / max_3d <= 0 表示不限量（默认展示全部命中）。
    """
    if hits_df is None or not len(hits_df) or "smiles" not in hits_df.columns:
        return [], hits_df.iloc[0:0] if hits_df is not None else pd.DataFrame()
    T = TM.dir_terms(direction)
    d = hits_df.copy()
    # 单方向：抑制率 / 激活率从高到低；双向：|z-score| 从大到小
    sc = T.get("sort_col") or T["effect_col"]
    if sc in d.columns:
        d = d.sort_values(sc, ascending=False, na_position="last")
    d = d[d["smiles"].astype(str).str.len() > 3]
    if not len(d):
        return [], d

    def sub(r):
        bits = []
        if "plate_id" in d.columns:
            bits.append(f"板 {r.get('plate_id', '')}")
        if "well" in d.columns:
            bits.append(f"孔 {r.get('well', '')}")
        if T.get("both") and "hit_direction" in d.columns:
            bits.append(str(r.get("hit_direction") or ""))
        if T["effect_col"] in d.columns:
            bits.append(_eff_tag(r, T, 1))
        if "z_score" in d.columns and not T.get("both"):
            v = r.get("z_score")
            bits.append(f"z {v:.2f}" if np.isfinite(v) else "z —")
        return " ｜ ".join(bits)

    n3, n2 = int(max_3d), int(max_2d)
    sel = d if n3 <= 0 else d.head(n3)
    items = [{
        "smiles": str(r.get("smiles", "")),
        "title": str(r.get("compound_id") or r.get("name") or r.get("well") or ""),
        "subtitle": sub(r),
    } for _, r in sel.iterrows()]
    return items, (d if n2 <= 0 else d.head(n2))


def _eff_tag(r, T: dict, nd: int = 1) -> str:
    """单条记录的效应量文案，如「抑制率 78.3%」/「激活率 132.0%」/「z-score -3.19」。"""
    v = r.get(T["effect_col"], np.nan)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return f"{T['effect']} —"
    if not np.isfinite(v):
        return f"{T['effect']} —"
    if T.get("fmt") == "num":
        return f"{T['effect']} {v:.{nd + 1}f}"
    return f"{T['effect']} {v:.{nd}f}%"


def grid_items(df_2d: pd.DataFrame, direction: str = "down") -> List[dict]:
    """2D 网格用；命中分子不高亮，片段结构可传 highlight。"""
    T = TM.dir_terms(direction)
    out = []
    for _, r in df_2d.iterrows():
        tag = _eff_tag(r, T, 0).split(" ")[-1]
        alerts = str(r.get("pains_alerts", "") or "")
        title = str(r.get("compound_id") or r.get("name") or r.get("well") or "")
        if r.get("n_alerts"):
            title = "⚠ " + title
        sub = f"{r.get('plate_id', '')} {r.get('well', '')} ｜ {T['effect']} {tag}"
        if alerts:
            sub += f" ｜ ⚠ {alerts}"
        out.append({
            "smiles": str(r.get("smiles", "")),
            "title": title,
            "subtitle": sub,
        })
    return out


def structure_tab(items: List[dict], df_2d: pd.DataFrame, do_3d: bool = True,
                  div_id: str = "v3d", sdf_name: str = "hits_3d.sdf",
                  sdf_text: Optional[str] = None,
                  direction: str = "down") -> str:
    """命中/片段结构的 2D 网格 + 3D 交互查看器 + SDF 下载。"""
    T = TM.dir_terms(direction)
    if not len(df_2d):
        return ('<div class="card"><div class="note">没有带 SMILES 的条目，'
                '无法展示结构。请确认化合物库已正确配对。</div></div>')

    grid = ST.structure_grid(grid_items(df_2d, direction), cols=4, width=280, height=200)
    parts = ['<div class="card"><h3 style="margin:0 0 4px;font-size:14px">'
             f'2D 结构（按{T["effect"]}排序，共 {len(df_2d)} 个，未截断）</h3>'
             '<div class="note" style="margin-bottom:6px">rdkit 内联 SVG，离线可见，可直接截图。</div>'
             f'{grid}</div>']

    if do_3d and items:
        parts.append(ST.viewer3d_html(items, div_id))
        sdf = sdf_text if sdf_text else ST.sdf_of(items)
        if sdf:
            parts.append('<div class="card">' +
                         R.download_btn(sdf, sdf_name,
                                        f"下载 {len(items)} 个 3D 结构（SDF，可用 PyMOL/Chimera 打开）",
                                        "chemical/x-mdl-sdfile") +
                         '<div class="note">SDF 内含 ETKDG 生成的三维坐标，'
                         f'属性行写入了{T["effect"]}等信息。</div></div>')
    elif not items:
        parts.append('<div class="note">没有可用于 3D 展示的分子。</div>')
    return "".join(parts)


# 家族结构的展示上限：命中多时家族会非常多，不设上限页面会被拉到几万像素长
FAM_MAX_BLOCKS = 8        # 最多单独成块的「多成员家族」数（按成员数降序）
FAM_MAX_MEMBERS = 12      # 每个家族最多画出的成员数
FAM_MAX_SINGLE = 48       # 单例命中合并块里最多画出的结构数
FAM_MAX_TOTAL = 96        # 本页结构图总量上限


def _member_cards(members: pd.DataFrame, cr: pd.Series, T: dict) -> List[dict]:
    """一个家族的结构卡片数据，代表（质心）排在最前。"""
    ms = members.copy()
    if "compound_id" in ms.columns:
        ms = ms.sort_values(
            "compound_id",
            key=lambda s: (s.astype(str) != str(cr.get("centroid", ""))).astype(int))
    return [{
        "smiles": str(r.get("smiles", "")),
        "title": f"{'★ ' if str(r.get('compound_id')) == str(cr['centroid']) else ''}"
                 f"{r.get('compound_id') or r.get('well', '')}",
        "subtitle": f"{r.get('plate_id', '')} {r.get('well', '')} ｜ " + _eff_tag(r, T, 0),
    } for _, r in ms.iterrows()]


def _family_blocks(hits: pd.DataFrame, clusters: pd.DataFrame,
                   T: dict) -> List[str]:
    """家族结构块：多成员家族优先单独成块，单例合并成一块。

    以前每个家族都独占一整块卡片；命中全是单例时会生成上百个只放 1 张图的块，
    页面被拉到几万像素，图根本看不到。
    """
    blocks: List[str] = []
    budget = FAM_MAX_TOTAL

    multi = clusters[clusters["n_members"] >= 2].sort_values(
        "n_members", ascending=False)
    for _, cr in multi.head(FAM_MAX_BLOCKS).iterrows():
        if budget <= 0:
            break
        members = hits[hits["cluster_id"] == cr["cluster_id"]]
        if not len(members):
            continue
        shown = members.head(min(FAM_MAX_MEMBERS, budget))
        cards = _member_cards(shown, cr, T)
        tail = (f"（成员较多，仅画前 {len(cards)} 个）" if len(members) > len(cards)
                else "")
        blocks.append(
            '<div class="card"><h3 style="margin:0 0 4px;font-size:14px">'
            f'家族 {int(cr["cluster_id"])}（{int(cr["n_members"])} 个，代表 ★{cr["centroid"]}，'
            f'族内平均相似度 {cr["mean_sim"]:.2f}）{tail}</h3>'
            f'{ST.structure_grid(cards, cols=4, width=250, height=180)}</div>')
        budget -= len(cards)

    single_ids = set(clusters[clusters["n_members"] < 2]["cluster_id"])
    singles = hits[hits["cluster_id"].isin(single_ids)] if single_ids else hits.iloc[0:0]
    n_single = len(singles)
    if n_single and budget > 0:
        take = min(FAM_MAX_SINGLE, budget, n_single)
        cards = [{
            "smiles": str(r.get("smiles", "")),
            "title": str(r.get("compound_id") or r.get("well", "")),
            "subtitle": f"{r.get('plate_id', '')} {r.get('well', '')} ｜ "
                        + _eff_tag(r, T, 0),
        } for _, r in singles.head(take).iterrows()]
        more = (f'<div class="note">共 {n_single} 个单例命中，这里只画前 {take} 个；'
                f'全部结构见「命中结构」页。</div>' if n_single > take else "")
        blocks.append(
            '<div class="card"><h3 style="margin:0 0 4px;font-size:14px">'
            f'单例命中（{n_single} 个，各自成族，骨架互不相似）</h3>'
            f'{ST.structure_grid(cards, cols=6, width=200, height=150)}{more}</div>')
    return blocks


def _cluster_tab(hits: pd.DataFrame, clusters: Optional[pd.DataFrame],
                  direction: str = "down") -> str:
    T = TM.dir_terms(direction)
    if clusters is None or not len(clusters):
        return ('<div class="card"><div class="note">未能聚类：命中数过少、'
                '缺少 SMILES，或未启用聚类。</div></div>')
    kpis = "".join([
        _kpi("命中数", str(int(len(hits)))),
        _kpi("家族数", str(len(clusters))),
        _kpi("最大家族", f"{int(clusters['n_members'].max())} 个"),
        _kpi("单例家族占比", _pct(100 * (clusters['n_members'] == 1).mean())),
    ])
    top = clusters.head(15).iloc[::-1]
    f_size = go.Figure(go.Bar(
        x=[f"家族 {k}" for k in top["cluster_id"]], y=list(top["n_members"]),
        marker=dict(color=top["mean_sim"].astype(float), colorscale="Viridis", showscale=True,
                    colorbar=dict(thickness=12, title="族内相似度")),
        text=[f"代表 {c} ｜ 族内平均相似度 {float(s):.2f}"
              for c, s in zip(top["centroid"], top["mean_sim"])],
        hovertemplate="%{x}<br>%{text}<br>命中 %{y} 个<extra></extra>"))
    f_size.update_layout(title=dict(text="家族大小（颜色 = 族内平均 Tanimoto 相似度）",
                                    x=0.01, font=dict(size=15)),
                         yaxis_title="命中数", height=400,
                         margin=dict(l=55, r=20, t=42, b=45),
                         template="plotly_white")
    # 家族结构（放在表格前面，避免被长表格挡住）
    fam_html = _family_blocks(hits, clusters, T) or [
        '<div class="card"><div class="note">家族过大或结构缺失，未画出成员结构。</div></div>']
    pct_single = 100 * (clusters["n_members"] == 1).mean()
    hint = ('<div class="note" style="margin-bottom:10px">本次命中<b>全部是单例家族</b>，'
            '骨架互不相似：这类散命中优先排查假阳性，做 SAR 的价值低；'
            '结构图见下方合并块与「命中结构」页。</div>'
            if pct_single >= 100 else "")
    cl_cols = [c for c in ("cluster_id", "n_members", "centroid", "mean_sim", "members")
               if c in clusters.columns]
    return (f'<div class="kpis">{kpis}</div>'
            '<div class="note" style="margin-bottom:10px">Butina 聚类（Morgan ECFP4 指纹，'
            'Tanimoto 距离 &lt; 0.4 归为同一家族）。命中集中到少数大家族 = 骨架 sérieux，'
            '值得做 SAR；全是单例 = 散命中，优先排除假阳性。★ 为家族代表（质心）。</div>'
            f'{hint}'
            f'<div class="card">{R._fig_html(f_size, "cl_size")}</div>'
            + "".join(fam_html) +
            '<div class="card"><h3 style="margin:0 0 8px;font-size:14px">家族明细</h3>'
            f'{R.sortable_table(clusters[cl_cols], "t_cl")}</div>')


# ---------------------------------------------------------------- 单板报告


def per_plate_report(pdf: pd.DataFrame, metrics_row: dict, rule_desc: str,
                     outpath: str, js_rel: str, max_2d: int = 0,
                     max_3d: int = 0, do_3d: bool = True,
                     direction: str = "down", h2c_rel: str = "",
                     lang: str = "zh",
                     brief: Optional[dict] = None,
                     pptx_rel: str = "") -> str:
    if lang == "en":
        rule_desc = i18n.translate_text(rule_desc)
    pid = str(pdf["plate_id"].iloc[0])
    z = metrics_row.get("Z_prime", float("nan"))
    n_hits = int(pdf["is_hit"].sum()) if "is_hit" in pdf else 0
    T = TM.dir_terms(direction)
    both = bool(T.get("both"))
    n_inh = n_ago = 0
    if both and "hit_direction" in pdf.columns:
        n_inh = int((pdf["hit_direction"] == "抑制剂").sum())
        n_ago = int((pdf["hit_direction"] == "激动剂").sum())

    kpis_list = [
        _kpi("Z′", _num(z), _qc_class(z)),
        _kpi("S/B", _num(metrics_row.get("S_over_B"))),
        _kpi("阴性 CV", _pct(metrics_row.get("neg_cv_pct"))),
        _kpi("信号中位数", f"{metrics_row.get('signal_median', float('nan')):.0f}"
             if np.isfinite(metrics_row.get("signal_median", float("nan"))) else "—"),
        _kpi("化合物孔", str(int(metrics_row.get("n_sample", 0)))),
        _kpi("命中数", str(n_hits)),
    ]
    if both:
        kpis_list += [_kpi("↳ 抑制剂", str(n_inh)),
                      _kpi("↳ 激动剂", str(n_ago))]
    kpis = "".join(kpis_list)

    warn_html = ""
    w = metrics_row.get("warnings", "")
    if w:
        cls = "badbox" if "Z'" in w or "未找到" in w else "warnbox"
        warn_html = f'<div class="{cls}">{w}</div>'

    # 热图
    hm_raw = R.heatmap_fig(matrix_of(pdf, "value"), "原始读数", zmid=None,
                           colorscale="Viridis")
    hm_z = R.heatmap_fig(matrix_of(pdf, "z_score"), "z-score（对照孔留空）",
                         zmid=0, colorscale="RdBu")
    T = TM.dir_terms(direction)
    eff, ecol = T["effect"], T["effect_col"]
    unit = "" if T.get("fmt") == "num" else " %"
    hm_inh = R.heatmap_fig(matrix_of(pdf, ecol), f"{eff}{unit}",
                           zmid=T["zmid"], colorscale="RdBu")

    # 分布
    smp = pdf[pdf["status"] == "Sample"]
    hist_v = R.hist_fig(smp["value"].dropna(), "化合物孔读数分布", "原始信号")
    hist_i = R.hist_fig(smp[ecol].dropna(), f"化合物孔{eff}分布", f"{eff}{unit}")

    # 孔序散点
    pdf2 = pdf.copy()
    pdf2["grp"] = np.where(pdf2.get("is_hit", False), "Hit",
                           np.where(pdf2["status"] == "Sample", "Sample", pdf2["status"]))
    sc = R.scatter_fig(pdf2.sort_values(["row", "col"]), "col", "value", "grp",
                       "按列扫描（同列=同一列孔位）",
                       hover_cols=["well", "compound_id", ecol])

    hits_tbl = ""
    hit_df = pdf[pdf.get("is_hit", False)]
    if len(hit_df):
        cols = [c for c in ("well", "compound_id", "name", "value", ecol, "hit_direction",
                            "z_score", "b_score", "cluster_id", "pains_alerts", "smiles")
                if c in hit_df.columns]
        hits_tbl = R.sortable_table(hit_df[cols], "t_hits")
    else:
        hits_tbl = '<div class="note">本板无命中。</div>'

    items, df2d = hit_items(hit_df, max_2d, max_3d, direction)
    str_html = (structure_tab(items, df2d, do_3d, "pv3d",
                              f"hits_{pid}_3d.sdf", direction=direction)
                if len(df2d) else
                '<div class="card"><div class="note">本板无命中，无结构可展示。</div></div>')

    tabs = [
        ("t_qc", "质控", f'<div class="kpis">{kpis}</div>{warn_html}'),
        ("t_hm", "板热图",
         '<div class="grid g2">'
         f'<div class="card">{R._fig_html(hm_raw, "hm_raw")}</div>'
         f'<div class="card">{R._fig_html(hm_z, "hm_z")}</div>'
         f'<div class="card">{R._fig_html(hm_inh, "hm_i")}</div>'
         "</div>"),
        ("t_dist", "分布",
         '<div class="grid g2">'
         f'<div class="card">{R._fig_html(hist_v, "h_v")}</div>'
         f'<div class="card">{R._fig_html(hist_i, "h_i")}</div>'
         f'<div class="card">{R._fig_html(sc, "sc")}</div>'
         "</div>"),
        ("t_hits", f"命中 ({n_hits})",
         f'<div class="card"><div class="note">判定规则：{rule_desc}</div>{hits_tbl}</div>'),
        ("t_str", "命中结构", str_html),
    ]

    head_js = ST.threedmol_js() if (do_3d and ST.has_3dmol()) else ""
    html = R.page(f"板 {pid} 报告",
                  f"命中规则 {rule_desc} ｜ {T['dir_label']} ｜ "
                  f"化合物孔 {int(metrics_row.get('n_sample', 0))} 个 ｜ {R.APP_VERSION}",
                  tabs, js_rel, extra_css=ST.STR_CSS, head_js=head_js,
                  meta_attrs={"plates": 1, "version": R.APP_VERSION,
                              "rule": rule_desc}, h2c_rel=h2c_rel,
                  brief_json=(json.dumps(brief, ensure_ascii=False)
                              if brief else ""),
                  pptx_rel=pptx_rel)
    if lang == "en":
        html = i18n.translate_html(html)
    with open(outpath, "w", encoding="utf-8") as fh:
        fh.write(html)
    return outpath


# ---------------------------------------------------------------- 汇总报告


def _num_tail(s) -> int:
    """取字符串里最后一组数字：'DES12' -> 12，'lum 384_5040_Plate1' -> 1。"""
    nums = re.findall(r"\d+", str(s))
    return int(nums[-1]) if nums else 0


def plate_scatter_order(plate_ids, mapping: Optional[dict] = None) -> List[str]:
    """散点图的板顺序：按「化合物库配对板号」的数字从小到大；无配对时用板号。"""
    mapping = mapping or {}

    def key(pid):
        lib = mapping.get(str(pid))
        s = str(lib) if lib else str(pid)
        return (_num_tail(s), str(s), _num_tail(pid), str(pid))

    return sorted([str(p) for p in plate_ids], key=key)


def summary_report(all_df: pd.DataFrame, qc_df: pd.DataFrame,
                   rule_desc: str, outpath: str, js_rel: str,
                   enrich_murcko: Optional[pd.DataFrame] = None,
                   enrich_brics: Optional[pd.DataFrame] = None,
                   sweep: Optional[pd.DataFrame] = None,
                   self_contained: bool = False,
                   chemspace: Optional[dict] = None,
                   max_2d: int = 0, max_3d: int = 0,
                   do_3d: bool = True, frag_struct: int = 0,
                   sdf_text: Optional[str] = None,
                   direction: str = "down", enrich_bg_info: str = "",
                   pains_sum: Optional[dict] = None,
                   clusters: Optional[pd.DataFrame] = None,
                   norm_note: str = "",
                   effect_hlines: Optional[List[dict]] = None,
                   frag_enabled: bool = True,
                   h2c_rel: str = "", lang: str = "zh",
                   qc_show_warnings: bool = False,
                   brief: Optional[dict] = None,
                   pptx_rel: str = "",
                   mapping: Optional[dict] = None,
                   scatter_spec: Optional[dict] = None) -> str:
    if lang == "en":
        rule_desc = i18n.translate_text(rule_desc)
        if norm_note:
            norm_note = i18n.translate_text(norm_note)
    plates = list(qc_df["plate_id"])
    hits = all_df[all_df.get("is_hit", False)] if "is_hit" in all_df else all_df.iloc[0:0]
    T = TM.dir_terms(direction)
    eff, ecol = T["effect"], T["effect_col"]

    # --- KPI
    z_ok = int((qc_df["Z_prime"] >= 0.5).sum())
    both = bool(T.get("both"))
    n_inh = n_ago = 0
    if both and "hit_direction" in hits.columns:
        n_inh = int((hits["hit_direction"] == "抑制剂").sum())
        n_ago = int((hits["hit_direction"] == "激动剂").sum())
    kpis_list = [
        _kpi("板数", str(len(qc_df))),
        _kpi("总化合物孔", f"{len(all_df[all_df['status']=='Sample']):,}"),
        _kpi("命中数", f"{len(hits):,}"),
        _kpi("命中率", _pct(100 * len(hits) / max(1, len(all_df[all_df["status"] == "Sample"])))),
        _kpi("Z′ ≥ 0.5 的板", f"{z_ok}/{len(qc_df)}",
             "ok" if z_ok == len(qc_df) else "warn"),
        _kpi("Z′ 中位数", _num(qc_df["Z_prime"].median())),
    ]
    if both:
        kpis_list += [_kpi("↳ 抑制剂", f"{n_inh:,}"),
                      _kpi("↳ 激动剂", f"{n_ago:,}")]
    kpis = "".join(kpis_list)

    # --- Tab1 QC
    zcolors = ["#" + ("2e7d32" if (np.isfinite(v) and v >= 0.5) else
                      ("ef6c00" if (np.isfinite(v) and v >= 0) else "c62828"))
               for v in qc_df["Z_prime"]]
    f_z = R.bar_fig(qc_df["plate_id"], qc_df["Z_prime"], "每块板 Z′ 因子",
                    "Z′", hline=0.5, hlabel="合格线 0.5", colors=zcolors)
    f_sb = R.bar_fig(qc_df["plate_id"], qc_df["S_over_B"], "信号/背景比 S/B", "S/B",
                     hline=2.0, hlabel="参考 2", colors=["#1565c0"] * len(qc_df))
    f_cv = R.bar_fig(qc_df["plate_id"], qc_df["neg_cv_pct"], "阴性对照 CV", "CV %",
                     hline=20.0, hlabel="警戒 20%", colors=["#6a1b9a"] * len(qc_df))
    f_sig = go.Figure(go.Scatter(x=list(qc_df["plate_id"]), y=list(qc_df["signal_median"]),
                                 mode="lines+markers", line=dict(color="#00838f")))
    f_sig.update_layout(title=dict(text="各板信号中位数（批次漂移）", x=0.01, font=dict(size=15)),
                        yaxis_title="信号中位数", height=380,
                        margin=dict(l=60, r=20, t=42, b=90),
                        xaxis=dict(tickangle=-70, tickfont=dict(size=8)),
                        template="plotly_white")

    qc_cols = [c for c in ("plate_id", "n_sample", "Z_prime", "SSMD", "S_over_B",
                           "pos_mean", "neg_mean", "neg_cv_pct", "signal_median",
                           "warnings") if c in qc_df.columns]
    if not qc_show_warnings and "warnings" in qc_cols:
        qc_cols.remove("warnings")
    tab_qc = (f'<div class="kpis">{kpis}</div>'
              '<div class="grid g2">'
              f'<div class="card">{R._fig_html(f_z, "q_z")}</div>'
              f'<div class="card">{R._fig_html(f_sb, "q_sb")}</div>'
              f'<div class="card">{R._fig_html(f_cv, "q_cv")}</div>'
              f'<div class="card">{R._fig_html(f_sig, "q_sig")}</div>'
              '</div>'
              '<div class="card"><h3 style="margin:0 0 8px;font-size:14px">逐板质控表</h3>'
              f'{R.sortable_table(qc_df[qc_cols], "t_qc")}</div>')

    # --- Tab2 板间可比性
    f_box_raw = R.box_fig(all_df, "value", plates, "各板原始读数分布", "原始信号")
    unit2 = "" if T.get("fmt") == "num" else " %"
    f_box_inh = R.box_fig(all_df, ecol, plates,
                          f"各板{eff}分布（已按板内对照归一化）", f"{eff}{unit2}")
    f_box_z = R.box_fig(all_df, "z_score", plates, "各板 z-score 分布", "z-score")
    # 全部化合物孔散点：按化合物库板号排序、颜色区分库板；y 指标可在报告里切换
    order = plate_scatter_order(plates, mapping)
    label_map = {str(p): str((mapping or {}).get(str(p)) or R._short_pid(p))
                 for p in plates}
    spec = dict(scatter_spec or {})
    s_col = spec.get("col") or ecol
    if s_col not in all_df.columns:
        s_col = ecol
    lines_by = dict(spec.get("lines_by_metric") or {})
    if not lines_by and effect_hlines:
        lines_by[s_col] = effect_hlines

    _TITLES = {"z_score": "z-score", "b_score": "B-score", "robust_z": "稳健 z",
               "inhibition_pct": "抑制率 %", "activity_pct": "激活率 %",
               "value": "原始读数"}
    metric_order = [s_col] + [k for k in ("z_score", "inhibition_pct",
                                          "activity_pct", "value")
                              if k != s_col]
    seen = set()
    metric_defs = []
    for k in metric_order:
        if k in seen or k not in all_df.columns or k not in _TITLES:
            continue
        seen.add(k)
        metric_defs.append({"key": k, "title": _TITLES[k],
                            "hlines": lines_by.get(k) or []})

    pane_html, pane_titles = [], []
    for i, m in enumerate(metric_defs):
        fig = R.allwells_scatter_fig(all_df, m["key"], m["title"], order,
                                     hlines=m["hlines"], label_map=label_map,
                                     compact=(i > 0))
        if not len(fig.data):
            continue
        pane_titles.append(m["title"])
        pane_html.append(R._fig_html(fig, f"c_all{i}"))

    cmp_cards = (f'<div class="card">{R._fig_html(f_box_raw, "c_raw")}</div>'
                 f'<div class="card">{R._fig_html(f_box_inh, "c_inh")}</div>'
                 f'<div class="card">{R._fig_html(f_box_z, "c_z")}</div>')
    allwells_card = ""
    if pane_html:
        btns = "".join(
            f'<button class="hts-figbtn{" on" if j == 0 else ""}" data-figbtn="allw" '
            f'onclick="htsShowFig(\'allw\',{j})">{R._esc(t)}</button>'
            for j, t in enumerate(pane_titles))
        panes = "".join(
            f'<div class="hts-fig" data-figgroup="allw" style="display:{"block" if j == 0 else "none"}">{h}</div>'
            for j, h in enumerate(pane_html))
        allwells_card = (
            '<div class="card"><div class="hts-figbar">'
            '<span class="hts-lb" style="margin-right:4px">纵轴指标</span>'
            + btns +
            '<span class="hts-tip" style="margin-left:auto">'
            '可切换纵轴指标；下方控件可调范围 / 阈值线 / 点样式</span></div>'
            + panes +
            '<div class="note">每个点是一个化合物孔：x 为化合物序号'
            '（按<b>化合物库配对板号的数字顺序</b>，板内按行/列），'
            '颜色区分库板（右侧 colorbar）；虚线为<b>当前命中规则</b>的阈值；'
            '超出显示范围的极端点用紫色三角压到上下边界（悬停可看真值），'
            '避免主数据被压扁。右上按钮可切换 纵轴指标 = z-score / 抑制率 / 激活率 / 原始读数。</div></div>')
    cmp_note = ('上：原始读数，看批次漂移；中、下：按板内对照归一化后，看是否已消除板间差异。')
    if "b_score" in all_df.columns:
        f_box_b = R.box_fig(all_df, "b_score", plates, "各板 B-score 分布（行列校正后残差）", "B-score")
        cmp_cards += f'<div class="card">{R._fig_html(f_box_b, "c_b")}</div>'
        cmp_note += (' B-score 在 z-score 基础上再做行/列中位数校正，'
                     '对边缘效应和某行/列整体漂移更稳健；命中判定可在「分析设置」里切换为 B-score 模式。')
    tab_cmp = (f'<div class="note" style="margin-bottom:10px">{cmp_note}</div>'
               + allwells_card
               + f'<div class="grid g2">{cmp_cards}</div>')

    # --- Tab3 命中汇总
    per_plate_hits = (all_df[all_df["status"] == "Sample"]
                      .groupby("plate_id")["is_hit"].sum().reindex(plates).fillna(0))
    f_hits_bar = R.bar_fig(per_plate_hits.index, per_plate_hits.values,
                           "每块板命中数", "命中数", colors=["#c62828"] * len(plates))
    f_hits_hist = R.hist_fig(hits[ecol].dropna() if len(hits) else [],
                             f"命中化合物{eff}分布", f"{eff} %")
    f_scatter = R.scatter_fig(all_df[all_df["status"] == "Sample"],
                              "plate_id", ecol,
                              "is_hit" if "is_hit" in all_df else "status",
                              f"全部化合物孔：{eff} × 板",
                              height=470,
                              hover_cols=["well", "compound_id"]) \
        if len(all_df) else go.Figure()
    f_scatter.update_layout(legend_title_text="命中")

    hit_cols = [c for c in ("plate_id", "well", "compound_id", "name", "lib_plate",
                            "value", ecol, "z_score", "b_score",
                            "cluster_id", "pains_alerts", "smiles")
                if c in hits.columns]
    pains_html = ""
    if pains_sum and pains_sum.get("n_total"):
        p = pains_sum
        cls = "badbox" if p["n_pains"] > 0 else (
            "warnbox" if p["n_alerted"] else "note")
        top_rules = "、".join(f"{k}（{v}）" for k, v in p["rule_counts"][:5])
        pains_html = (f'<div class="{cls}">假阳性告警：{p["n_alerted"]}/{p["n_total"]} 个命中'
                      f'含 PAINS/BRENK/NIH 告警，其中 PAINS {p["n_pains"]} 个。'
                      + (f'高频规则：{top_rules}。' if top_rules else '')
                      + '告警 ≠ 一定是假阳性，但复筛前应优先复核。</div>')
    sweep_html = ""
    if sweep is not None and len(sweep):
        sweep_html = f'<div class="card">{R._fig_html(R.sweep_fig(sweep, "阈值-命中数曲线", "阈值"), "sw")}</div>'
    dir_note = ('<div class="note" style="margin-bottom:10px">'
                f'命中方向：{T["dir_label"]} ｜ 效应量：{eff}（越高越强）'
                f' ｜ 判定规则：{rule_desc}</div>')
    tab_hits = (dir_note + pains_html +
                '<div class="grid g2">'
                f'<div class="card">{R._fig_html(f_hits_bar, "h_bar")}</div>'
                f'<div class="card">{R._fig_html(f_hits_hist, "h_hist")}</div>'
                '</div>'
                f'<div class="card">{R._fig_html(f_scatter, "h_sc")}</div>'
                f'{sweep_html}'
                '<div class="card"><h3 style="margin:0 0 8px;font-size:14px">'
                f'命中化合物明细（{len(hits)} 条，可点表头排序 / 搜索框过滤）</h3>'
                f'{R.sortable_table(hits[hit_cols], "t_hits") if len(hits) else "<div class=note>无命中</div>"}'
                '</div>')

    # --- Tab: 命中聚类（骨架家族）
    tab_cluster = _cluster_tab(hits, clusters, direction)

    # --- Tab: 命中结构（2D 网格 + 3D 交互 + SDF）
    items, df2d = hit_items(hits, max_2d, max_3d, direction)
    tab_str = structure_tab(items, df2d, do_3d, "sv3d", "hits_3d.sdf",
                            sdf_text=sdf_text, direction=direction)

    # --- Tab: 化学空间 PCA
    pca_html, pca_js = CS.chemspace_html(chemspace, "pca", effect_label=eff)
    tab_pca = (pca_html +
               '<div class="note" style="margin-bottom:10px">'
               '背景为全库随机抽样（上限可调）。若命中点聚成簇，说明骨架集中、'
               '值得追；若均匀铺开，说明命中彼此无关，可能是个别化合物的偶然信号。</div>')

    # --- Tab4 热图矩阵（JS 驱动切换）
    mats = {}
    for pid in plates:
        g = all_df[all_df["plate_id"] == pid]
        mm = matrix_of(g, "z_score")
        mats[str(pid)] = {
            "rows": [str(i) for i in mm.index],
            "cols": [str(c) for c in mm.columns],
            "z": [[None if not np.isfinite(v) else round(float(v), 3) for v in row]
                  for row in mm.values],
            "inh": [[None if not np.isfinite(v) else round(float(v), 2) for v in row]
                    for row in matrix_of(g, ecol).values],
            "raw": [[None if not np.isfinite(v) else round(float(v), 1) for v in row]
                    for row in matrix_of(g, "value").values],
        }
    opts = "".join(f'<option value="{R._esc(str(p))}">{R._esc(str(p))}</option>' for p in plates)
    extra_js = f"""
const MATS = {json.dumps(mats, ensure_ascii=False)};
const ZMID_INH = {T["zmid"]};
const LABEL_INH = '{eff} %';
const HM_META = {json.dumps({str(p): {"z": metrics_row_of(qc_df, p)} for p in plates}, ensure_ascii=False)};
const CLIENT_HEAT=[[0,'#1F4E8C'],[0.5,'#F5F6F8'],[1,'#C0392B']];
function hmRange(z){{
  const f=[]; z.forEach(r=>r.forEach(v=>{{ if(v!==null&&isFinite(v)) f.push(v); }}));
  f.sort((a,b)=>a-b);
  if(!f.length) return [null,null,null];
  const q=(pp)=>{{ const i=(f.length-1)*pp, lo=Math.floor(i), hi=Math.ceil(i);
    return f[lo]+(f[hi]-f[lo])*(i-lo); }};
  const mid=q(0.5), span=Math.max(q(0.99)-mid, mid-q(0.01))||1;
  return [mid, mid-span, mid+span];
}}
function drawHM(){{
  const p=document.getElementById('hm_plate').value;
  const m=document.getElementById('hm_metric').value;
  const d=MATS[p];
  const rg=hmRange(d[m]);
  const trace={{z:d[m],x:d.cols,y:d.rows,type:'heatmap',
    colorscale:CLIENT_HEAT, zmid:rg[0], zmin:rg[1], zmax:rg[2],
    xgap:1.2, ygap:1.2, hoverongaps:false,
    colorbar:{{thickness:10,len:0.78,outlinewidth:0,tickfont:{{size:8}},tickformat:'.2g'}},
    hovertemplate:'孔 %{{y}}%{{x}}<br>%{{z}}<extra></extra>'}};
  Plotly.react('hm_div',[trace],{{
    title:{{text:'板 '+p+' ｜ '+(m==='z'?'z-score':(m==='raw'?'原始读数':LABEL_INH)),x:0.012,y:0.97,font:{{size:15}}}},
    margin:{{l:48,r:10,t:44,b:26}},height:470,plot_bgcolor:'white',paper_bgcolor:'white',
    yaxis:{{autorange:'reversed',tickfont:{{size:9}},showgrid:false,zeroline:false,ticks:'',showline:false}},
    xaxis:{{tickfont:{{size:8}},dtick:1,showgrid:false,zeroline:false,ticks:'',showline:false}},
    template:'plotly_white'
  }},{{responsive:true,displaylogo:false}});
  const meta=HM_META[p];
  document.getElementById('hm_meta').innerHTML =
    'Z′ = '+meta.z.zp+' ｜ S/B = '+meta.z.sb+' ｜ 命中 '+meta.z.nh+' 个';
}}
document.addEventListener('DOMContentLoaded',()=>{{
  document.getElementById('hm_plate').onchange=drawHM;
  document.getElementById('hm_metric').onchange=drawHM;
  drawHM();
}});
"""
    tab_hm = (f'<div class="card">'
              f'<select class="sel" id="hm_plate">{opts}</select>'
              f'<select class="sel" id="hm_metric">'
              f'<option value="z">z-score</option>'
              f'<option value="inh">{eff} %</option>'
              f'<option value="raw">原始读数</option></select>'
              f'<div id="hm_meta" class="note"></div>'
              f'<div id="hm_div"></div>'
              f'<div class="note">按板实际行列（96 / 384 / 1536）。用于识别边缘效应、加样错误、'
              f'某行/列系统性偏差。</div></div>')

    # --- Tab5 片段富集
    frag_html = []
    if not frag_enabled:
        frag_html = ['<div class="note">本次未启用片段富集分析（第 ⑤ 步「片段富集分析」可勾选启用，'
                     '并可选 Murcko / BRICS / 两者与最少命中次数）。</div>']
    elif frag.RDKIT_OK:
        for name, d in (("Murcko 骨架", enrich_murcko), ("BRICS 片段", enrich_brics)):
            if d is None or not len(d):
                continue
            frag_html.append(
                f'<div class="card">{R._fig_html(R.enrich_bar_fig(d, f"命中富集的 {name}（按富集倍数排序）"), "f_" + name)}</div>')
            cols = ["fragment", "hit_count", "hit_rate_pct", "bg_count",
                    "bg_rate_pct", "enrichment"]
            frag_html.append('<div class="card">' +
                             R.sortable_table(d[cols], "t_" + name) + '</div>')
            if int(frag_struct) >= 0 and ST.RDKIT_OK:
                top = d if int(frag_struct) == 0 else d.head(int(frag_struct))
                cards = [{
                    "smiles": str(r["fragment"]),
                    "title": f"×{r['enrichment']:.1f} 富集",
                    "subtitle": f"命中 {int(r['hit_count'])} / 背景 {int(r['bg_count'])}",
                } for _, r in top.iterrows()]
                frag_html.append(
                    '<div class="card"><h3 style="margin:0 0 4px;font-size:14px">'
                    f'{name} 结构（按富集度排序，共 {len(top)} 个，未截断；SMARTS 形式，* 为连接点）</h3>'
                    f'{ST.structure_grid(cards, cols=6, width=220, height=170)}</div>')
            else:
                frag_html.append(
                    '<div class="card"><div class="note">本次未生成'
                    f'{name}结构图：把「片段页结构数」设为 0（= 全部）即可显示，'
                    '-1 表示不画结构。</div></div>')
        if not frag_html:
            frag_html = ['<div class="note">命中数过少或缺少 SMILES，无法做片段分析。</div>']
    else:
        frag_html = ['<div class="warnbox">未安装 rdkit，跳过片段分析。</div>']
    tab_frag = ('<div class="note" style="margin-bottom:10px">'
                '富集倍数 = 命中组片段占比 / 全库背景占比。'
                '只看绝对频次会被「库里本来就多」的片段误导，这里按富集度排序。'
                + (f'背景为全库随机抽样 {enrich_bg_info} 条。' if enrich_bg_info else '')
                + '</div>'
                + "".join(frag_html))

    tabs = [("p_qc", "QC 总览", tab_qc),
            ("p_cmp", "板间可比性", tab_cmp),
            ("p_hits", "命中汇总", tab_hits),
            ("p_cls", "命中聚类", tab_cluster),
            ("p_str", "命中结构", tab_str),
            ("p_pca", "化学空间 PCA", tab_pca),
            ("p_hm", "孔位热图", tab_hm),
            ("p_frag", "片段富集", tab_frag)]

    all_js = extra_js + "\n" + pca_js
    js_arg = js_rel
    head_js = ST.threedmol_js() if (do_3d and ST.has_3dmol()) else ""
    html = R.page("高通量筛选汇总报告",
                  f"{len(qc_df)} 块板 ｜ 命中规则：{rule_desc} ｜ {T['dir_label']} ｜ {R.APP_VERSION}",
                  tabs, js_arg, extra_js=all_js,
                  extra_css=ST.STR_CSS, head_js=head_js,
                  meta_attrs={"plates": len(qc_df), "version": R.APP_VERSION,
                              "rule": rule_desc}, h2c_rel=h2c_rel,
                  brief_json=(json.dumps(brief, ensure_ascii=False)
                              if brief else ""),
                  pptx_rel=pptx_rel)

    if self_contained:
        html = R.self_contain(html, js_rel)
    if lang == "en":
        html = i18n.translate_html(html)

    if lang == "en":
        html = i18n.translate_html(html)
    with open(outpath, "w", encoding="utf-8") as fh:
        fh.write(html)
    return outpath


def metrics_row_of(qc_df: pd.DataFrame, pid) -> dict:
    r = qc_df[qc_df["plate_id"] == pid]
    if not len(r):
        return {"zp": "—", "sb": "—", "nh": 0}
    r = r.iloc[0]
    z = r.get("Z_prime", float("nan"))
    sb = r.get("S_over_B", float("nan"))
    return {"zp": _num(z), "sb": _num(sb), "nh": int(r.get("n_hits", 0))}
