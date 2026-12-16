# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""批处理流水线：解析 → 布局 → 合并化合物 → 计算指标 → 判命中 → 出报告。"""
from __future__ import annotations

import os
import shutil
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from . import bscore as BS
from . import chemspace as CS
from . import cluster as CL
from . import compound_map as cm
from . import fragments as frag
from . import hits as H
from . import layout as L
from . import metrics as M
from . import pains as PN
from . import plate_parser as P
from . import reports_build as RB
from . import report as R
from . import structures as ST
from . import terms as TM


@dataclass
class RunConfig:
    # 板布局
    layout_mode: str = "colrule"          # colrule | welllist | file | autoctrl
    layout_cfg: dict = field(default_factory=lambda: {
        "pos_cols": [1, 2], "neg_cols": [23, 24], "blank_cols": []})
    # 化合物库
    library_path: Optional[str] = None
    library_colmap: Optional[dict] = None
    mapping: Dict[str, str] = field(default_factory=dict)
    # 自定义公式 [(列名, 表达式)]
    formulas: List[tuple] = field(default_factory=list)
    robust: bool = False
    # 命中
    hit_rule: H.HitRule = field(default_factory=H.HitRule)
    # 输出
    outdir: str = ""
    make_zip: bool = False
    self_contained_summary: bool = False
    report_lang: str = "zh"   # zh | en | both
    excel_export: bool = True   # 输出 Excel 结果表（含公式说明页）
    qc_show_warnings: bool = False   # QC 表是否带「告警」列
    # v2：结构展示 / 化学空间（数量上限 0 = 不限制，展示全部）
    do_3d: bool = True
    do_pca: bool = True
    max_2d: int = 0           # 2D 结构网格条数，0 = 全部命中
    max_3d: int = 0           # 3D 构象条数，0 = 全部命中（构象生成耗时）
    pca_bg: int = 6000        # PCA 背景抽样上限
    frag_struct: int = 0      # 片段页结构数，0 = 全部，-1 = 不画结构
    enrich_bg: int = 6000     # 片段富集的背景抽样上限（BRICS 分解较慢）
    # 片段富集分析
    do_frag: bool = True          # 是否做片段富集分析（Murcko / BRICS）
    frag_modes: str = "both"      # both | murcko | brics
    frag_min_hit: int = 2         # 片段最少命中次数（低于此值的片段不统计）
    # v3：B-score / PAINS / 聚类
    do_bscore: bool = True    # 是否计算 b_score 列（供 B-score 命中模式使用）
    do_pains: bool = True     # 是否对命中跑 PAINS/BRENK/NIH 告警
    do_cluster: bool = True   # 是否对命中做 Butina 聚类
    cluster_cutoff: float = 0.4   # Tanimoto 距离阈值（越小家族越严）


def load_plates(paths: List[str]) -> List[P.Plate]:
    return [P.parse_plate_file(p) for p in paths]


_LEGACY_LAYOUT_CFG = {"pos_cols": [1, 2], "neg_cols": [23, 24], "blank_cols": []}


def _layout_cfg_for(pl: P.Plate, cfg: RunConfig) -> dict:
    """未显式配置布局时，按当前板的尺寸推导默认对照列（96/384/1536 通用）。"""
    lc = cfg.layout_cfg or {}
    is_legacy_default = (lc == _LEGACY_LAYOUT_CFG or
                         (cfg.layout_mode == "autoctrl" and not lc.get("ctrl_cols")))
    if is_legacy_default and cfg.layout_mode in ("colrule", "autoctrl"):
        return L.default_layout_cfg(pl.n_rows, pl.n_cols)
    return lc


def build_tidy(plates: List[P.Plate], cfg: RunConfig) -> pd.DataFrame:
    frames = []
    for pl in plates:
        t = pl.to_tidy()
        n_rows, n_cols = pl.n_rows, pl.n_cols
        lcfg = _layout_cfg_for(pl, cfg)
        if cfg.layout_mode == "autoctrl":
            # 逐板判定：用该板自己的样品中位值决定对照列里哪些是阳性 / 阴性
            smap = L.status_from_autoctrl(pl.matrix, lcfg)
        else:
            smap = L.build_status_map(cfg.layout_mode, n_rows, n_cols, lcfg)
        t = L.attach_status(t, smap)
        frames.append(t)
    return pd.concat(frames, ignore_index=True)


def compute(tidy: pd.DataFrame, cfg: RunConfig) -> pd.DataFrame:
    out = []
    for pid, g in tidy.groupby("plate_id", sort=False):
        g = g.copy()
        ctrl = M.compute_controls(g, "value")
        g = M.add_normalized(g, "value",
                             pos_mean=ctrl.get("positive_mean"),
                             neg_mean=ctrl.get("negative_mean"),
                             robust=cfg.robust)
        g = H.add_robust_z(g, "value")
        if cfg.do_bscore:
            g = BS.add_bscore(g, "value")
        for name, expr in cfg.formulas:
            try:
                g = M.apply_custom_formula(g, name, expr)
            except Exception:  # noqa: BLE001
                g[name] = np.nan
        out.append(g)
    df = pd.concat(out, ignore_index=True)

    if cfg.library_path:
        try:
            lib = cm.load_library(cfg.library_path, cfg.library_colmap)
        except Exception:  # noqa: BLE001
            lib = None
        df = cm.merge_compounds(df, lib, cfg.mapping)
    else:
        for c in ("lib_plate", "compound_id", "smiles", "name", "lib_name", "secname"):
            df[c] = ""

    df = H.call_hits(df, cfg.hit_rule, "value")
    if getattr(cfg.hit_rule, "mode", "") in ("both", "zboth") \
            and "z_score" in df.columns:
        # 双向模式：报告按 |z| 排序（两端偏离越强越靠前）
        df["z_abs"] = df["z_score"].abs()
    return df


def _build_brief(df, qc_df, hits_df, cfg, direction, rule_desc, outdir) -> dict:
    """模板式摘要页所需数据（只给汇总数字，不列逐样本值）。"""
    import datetime as _dt

    sample = df[df["status"] == "Sample"] if "status" in df.columns else df
    n_sample = int(len(sample))
    n_hits = int(len(hits_df))
    # 板型由数据推导：96 / 384 / 1536 / 其它自定义规格
    wells_per_plate = (int(df.groupby("plate_id")["well"].nunique().max())
                       if len(df) else 0)
    z = pd.to_numeric(qc_df.get("Z_prime"), errors="coerce")
    sb = pd.to_numeric(qc_df.get("S_over_B"), errors="coerce")
    cv = pd.to_numeric(qc_df.get("neg_cv_pct"), errors="coerce")
    pos = pd.to_numeric(qc_df.get("pos_mean"), errors="coerce")
    neg = pd.to_numeric(qc_df.get("neg_mean"), errors="coerce")
    neg_sd = pd.to_numeric(qc_df.get("neg_sd"), errors="coerce")
    z_ok = int((z >= 0.5).sum())
    inter_cv = (float(neg.std(ddof=1) / neg.mean() * 100)
                if len(neg.dropna()) > 2 and neg.mean() else None)
    sn = ((neg - pos) / neg_sd).replace([float("inf"), -float("inf")], pd.NA).dropna()
    grade = {"strong": None, "medium": None, "weak": None}
    eff_col = "activity_pct" if direction == "up" else "inhibition_pct"
    if direction == "both" and getattr(cfg.hit_rule, "mode", "") == "zboth":
        eff_col = "z_score"
    if getattr(cfg.hit_rule, "mode", "") == "negonly":
        eff_col = "inhibition_neg_pct"
    grade_note = ""
    grade_note_en = ""
    try:
        if eff_col in hits_df.columns and len(hits_df):
            v = pd.to_numeric(hits_df[eff_col], errors="coerce").dropna()
            try:
                cut = float(getattr(cfg.hit_rule, "inhibition_cut", 50.0))
            except Exception:  # noqa: BLE001
                cut = 50.0
            if getattr(cfg.hit_rule, "mode", "") == "zboth":
                cut = abs(float(getattr(cfg.hit_rule, "both_ago_z", 3.0)))
                v = v.abs()
                grade = {
                    "strong": int((v >= cut + 3).sum()),
                    "medium": int(((v >= cut + 1.5) & (v < cut + 3)).sum()),
                    "weak": int(((v >= cut) & (v < cut + 1.5)).sum())}
                grade_note = (f"分级口径：|z-score| ≥ {cut + 3:g} 为「强」、"
                              f"{cut + 1.5:g}~{cut + 3:g} 为「中」、"
                              f"{cut:g}~{cut + 1.5:g} 为「弱」。")
                grade_note_en = (f"Grading by |z-score|: >= {cut + 3:g} strong; "
                                 f"{cut + 1.5:g}-{cut + 3:g} medium; "
                                 f"{cut:g}-{cut + 1.5:g} weak.")
            else:
                if getattr(cfg.hit_rule, "mode", "") == "both":
                    cut = 50.0
                grade = {"strong": int((v >= cut + 30).sum()),
                         "medium": int(((v >= cut + 15) & (v < cut + 30)).sum()),
                         "weak": int(((v >= cut) & (v < cut + 15)).sum())}
    except Exception:  # noqa: BLE001
        pass
    hpp = (hits_df.groupby("plate_id").size()
           if "plate_id" in hits_df.columns else pd.Series(dtype=int))
    n_excl = int((df["status"] == "Excluded").sum()) if "status" in df.columns else 0
    layout_map = {"autoctrl": "按板自动判定（中位值）", "colrule": "列规则",
                  "welllist": "孔位清单", "file": "布局文件"}
    n_wells = (int(qc_df["n_sample"].max())
               if "n_sample" in qc_df.columns and len(qc_df) else 0)
    now = _dt.date.today()
    return {
        "report_no": "HTS-" + now.strftime("%Y%m%d") + "-01",
        "project": (os.path.basename(str(outdir).rstrip("\\/")) or "-"),
        "assay": (f"{wells_per_plate} 孔板检测（脱敏）" if wells_per_plate
                  else "孔板检测（脱敏）"),
        "version": "V1.0 / " + now.strftime("%Y-%m-%d"),
        "scope": "初筛单阶段",
        "date": now.strftime("%Y-%m-%d"),
        "plates": int(len(qc_df)),
        "n_wells_total": int(len(df)),
        "n_sample": n_sample,
        "n_wells_per_plate": n_wells,
        "layout": layout_map.get(getattr(cfg, "layout_mode", ""),
                                 str(getattr(cfg, "layout_mode", ""))),
        "norm": "按板内对照归一化（阳性对照=0，阴性对照=100）"
                + ("，稳健统计（中位数/MAD）" if getattr(cfg, "robust", False) else ""),
        "ctrl": "阳性对照 / 阴性对照（按板内布局，每板 %d 个样本孔）" % n_wells,
        "threshold": rule_desc,
        "basis": "方案既定阈值",
        "hits": n_hits,
        "hits_calc": n_hits,
        "hit_rate": round(100.0 * n_hits / max(1, n_sample), 2),
        "rescreen": n_hits,
        "z_ok": z_ok,
        "z_median": (round(float(z.median()), 3) if z.notna().any() else None),
        "z_range": ([round(float(z.min()), 2), round(float(z.max()), 2)]
                    if z.notna().any() else None),
        "sb_median": (round(float(sb.median()), 2) if sb.notna().any() else None),
        "sn_median": (round(float(sn.median()), 1) if len(sn) else None),
        "neg_cv_median": (round(float(cv.median()), 1) if cv.notna().any() else None),
        "inter_cv": (round(inter_cv, 1) if inter_cv is not None else None),
        "grade_note": grade_note,
        "grade_note_en": grade_note_en,
        "grade_strong": grade["strong"],
        "grade_medium": grade["medium"],
        "grade_weak": grade["weak"],
        "grade_miss": max(0, n_sample - n_hits),
        "grade_invalid": n_excl,
        "per_plate_max": int(hpp.max()) if len(hpp) else 0,
        "per_plate_min": int(hpp.min()) if len(hpp) else 0,
        "excl_wells": n_excl,
        "direction": ("抑制 + 激活" if direction == "both"
                      else ("激活（信号升高）" if direction == "up" else "抑制（信号降低）")),
        # ---- 英文版字段 ----
        "assay_en": (f"{wells_per_plate}-well assay (desensitized)" if wells_per_plate
                     else "Plate assay (desensitized)"),
        "scope_en": "Primary screen (single stage)",
        "layout_en": {"autoctrl": "Auto per-plate detection (median)",
                      "colrule": "Column rule",
                      "welllist": "Well list",
                      "file": "Layout file"}.get(
            getattr(cfg, "layout_mode", ""), str(getattr(cfg, "layout_mode", ""))),
        "norm_en": ("Plate-wise control normalization "
                    "(positive control = 0, negative control = 100)"
                    + (", robust statistics (median/MAD)"
                       if getattr(cfg, "robust", False) else "")),
        "ctrl_en": ("Positive / negative controls per plate; "
                    "%d sample wells per plate" % n_wells),
        "basis_en": "Protocol-defined threshold",
        "anomaly_en": ("%d wells excluded (rule per protocol); "
                       "full audit trail kept" % n_excl),
        "direction_en": ("inhibition + activation" if direction == "both"
                         else ("activation (signal up)" if direction == "up"
                               else "inhibition (signal down)")),
        "threshold_en": str(rule_desc),
    }


def run(cfg: RunConfig, paths: List[str],
        progress=None) -> dict:
    """完整跑一遍，返回 {all_df, qc_df, hits_df, outdir, summary_html, plate_htmls}"""
    outdir = cfg.outdir
    os.makedirs(outdir, exist_ok=True)

    if progress:
        progress(0.05, "解析板文件…")
    plates = load_plates(paths)

    if progress:
        progress(0.2, "应用板布局…")
    tidy = build_tidy(plates, cfg)

    if progress:
        progress(0.35, "计算指标…")
    df = compute(tidy, cfg)

    # 逐板质控
    qc_rows, per_plate = [], {}
    for pid, g in df.groupby("plate_id", sort=False):
        m = M.plate_metrics(g, str(pid), "value")
        row = M.metrics_to_row(m)
        row["n_hits"] = int(g["is_hit"].sum())
        qc_rows.append(row)
        per_plate[str(pid)] = g
    qc_df = pd.DataFrame(qc_rows)
    qc_df["plate_id"] = qc_df["plate_id"].astype(str)
    # 保持与文件一致的直观顺序
    qc_df = qc_df.sort_values("plate_id", key=lambda s: s.map(lambda x: P.plate_id_sort_key(x)))
    qc_df = qc_df.reset_index(drop=True)
    plate_order = list(qc_df["plate_id"])

    if progress:
        progress(0.55, "生成片段富集分析…")
    hits_df = df[df["is_hit"]].copy()
    em = eb = None
    bg_smiles = []
    bg_all = (df[df["status"] == "Sample"].get("smiles", pd.Series(dtype=str))
              .dropna().tolist())
    if cfg.do_frag and frag.RDKIT_OK:
        hit_smiles = hits_df.get("smiles", pd.Series(dtype=str)).dropna().tolist()
        # BRICS 分解约 5 ms/分子，全库两万条要 90 s+，抽样后背景频率估计几乎不变
        cap = int(cfg.enrich_bg or 0)
        bg_smiles = bg_all
        if cap and len(bg_all) > cap:
            bg_smiles = list(pd.Series(bg_all).sample(cap, random_state=42))
        if progress and len(bg_smiles) < len(bg_all):
            progress(0.55, f"生成片段富集分析（背景抽样 {len(bg_smiles)}/{len(bg_all)}）…")
        modes = str(cfg.frag_modes or "both").strip().lower()
        mh = max(1, int(cfg.frag_min_hit or 1))

        def _run_frag(kind: str):
            try:
                return frag.enrichment(hit_smiles, bg_smiles, kind, min_hit_count=mh)
            except TypeError:     # 老版本 fragments 没有 min_hit_count 参数
                return frag.enrichment(hit_smiles, bg_smiles, kind)

        if modes in ("both", "murcko", "m"):
            em = _run_frag("murcko")
        if modes in ("both", "brics", "b"):
            eb = _run_frag("brics")
        # 命中很少时放宽最小计数，避免结果为空
        if mh > 1:
            if modes in ("both", "murcko", "m") and (em is None or not len(em)):
                em = frag.enrichment(hit_smiles, bg_smiles, "murcko", min_hit_count=1)
            if modes in ("both", "brics", "b") and (eb is None or not len(eb)):
                eb = frag.enrichment(hit_smiles, bg_smiles, "brics", min_hit_count=1)

    sweep = H.threshold_sweep(df, cfg.hit_rule, "value")

    # v3: PAINS 告警（只对命中做，20k 背景没必要）
    pains_sum = None
    if cfg.do_pains and PN.RDKIT_OK and len(hits_df):
        try:
            hits_df = PN.annotate(hits_df)
            pains_sum = PN.summarize(hits_df)
        except Exception:  # noqa: BLE001
            pains_sum = None

    # v3: 命中聚类
    clusters = None
    if cfg.do_cluster and CL.RDKIT_OK and len(hits_df):
        try:
            hits_df, clusters = CL.label_hits(hits_df, cfg.cluster_cutoff)
        except Exception:  # noqa: BLE001
            clusters = None

    # 告警/家族标签回写主表，供单板报告与导出使用
    for c in ("pains_alerts", "n_alerts", "cluster_id"):
        if c in hits_df.columns:
            df.loc[hits_df.index, c] = hits_df[c]

    if progress:
        progress(0.58, "生成 3D 构象…")
    direction = ("both" if getattr(cfg.hit_rule, "mode", "") in ("both", "zboth")
                 else getattr(cfg.hit_rule, "direction", "down"))
    # 「全部化合物孔」散点图：y 轴指标与阈值线都跟随当前命中规则
    _r = cfg.hit_rule
    _mode = getattr(_r, "mode", "")
    scatter_spec: dict = {}
    # 各指标视图的阈值线（散点图里可切换 y 指标，线也要跟着换）
    lines_by: dict = {"z_score": [], "inhibition_pct": [], "activity_pct": [], "value": []}
    if _mode == "zboth":
        _zc = abs(float(_r.both_ago_z))
        lines_by["z_score"] = [
            {"y": _zc, "label": f"激动 z≥{_zc:g}", "color": "#c62828"},
            {"y": -_zc, "label": f"抑制 z≤-{_zc:g}", "color": "#1565c0"}]
        scatter_spec = {"col": "z_score", "title": "z-score",
                        "hlines": lines_by["z_score"]}
    elif _mode == "both":
        lines_by["z_score"] = [
            {"y": float(_r.both_ago_z),
             "label": f"激动剂 z≥{_r.both_ago_z:g}", "color": "#c62828"},
            {"y": -float(_r.both_ago_z),
             "label": f"抑制剂 z≤-{_r.both_ago_z:g}", "color": "#1565c0"}]
        lines_by["inhibition_pct"] = [
            {"y": float(_r.both_inh_cut),
             "label": f"抑制剂命中线 {_r.both_inh_cut:g}%", "color": "#c62828"}]
        scatter_spec = {"col": "z_score", "title": "z-score",
                        "hlines": lines_by["z_score"]}
    elif _mode in ("zscore", "bscore"):
        col = "z_score" if _mode == "zscore" else "b_score"
        cut = float(_r.zscore_cut if _mode == "zscore" else _r.bscore_cut)
        y_cut = -cut if direction == "up" else cut
        h = [{"y": y_cut, "label": f"命中线 {y_cut:g}", "color": "#c62828"}]
        lines_by[col] = h
        scatter_spec = {"col": col,
                        "title": "z-score" if _mode == "zscore" else "B-score",
                        "hlines": h}
    elif _mode == "mad":
        k = float(_r.mad_k)
        y_cut = k if direction == "up" else -k
        h = [{"y": y_cut, "label": f"命中线 {y_cut:g}", "color": "#c62828"}]
        lines_by["robust_z"] = h
        scatter_spec = {"col": "robust_z", "title": "稳健 z（MAD）", "hlines": h}
    elif _mode == "inhibition":
        if direction == "up":
            y_cut = 100.0 - float(_r.inhibition_cut)
            h = [{"y": y_cut, "label": f"激活率命中线 {y_cut:g}%", "color": "#c62828"}]
            lines_by["activity_pct"] = h
            lines_by["inhibition_pct"] = [
                {"y": float(_r.inhibition_cut),
                 "label": f"抑制率阈值 {_r.inhibition_cut:g}%", "color": "#90a4ae"}]
            scatter_spec = {"col": "activity_pct", "title": "激活率 %", "hlines": h}
        else:
            y_cut = float(_r.inhibition_cut)
            h = [{"y": y_cut, "label": f"命中线 {y_cut:g}%", "color": "#c62828"}]
            lines_by["inhibition_pct"] = h
            scatter_spec = {"col": "inhibition_pct", "title": "抑制率 %", "hlines": h}
    else:   # 自定义表达式：无法可靠反推阈值，只画参考 0 线
        scatter_spec = {"col": "inhibition_pct", "title": "抑制率 %", "hlines": []}
    # 激活率视图始终给一条「阴性对照 = 100%」参考线
    if not any(abs(float(h.get("y", 0)) - 100.0) < 1e-9
               for h in lines_by.get("activity_pct", [])):
        lines_by.setdefault("activity_pct", []).append(
            {"y": 100.0, "label": "阴性对照 100%", "color": "#90a4ae"})
    scatter_spec["lines_by_metric"] = lines_by
    effect_hlines = scatter_spec.get("hlines", [])
    items, _ = (RB.hit_items(hits_df, cfg.max_2d, cfg.max_3d, direction)
                if cfg.do_3d else ([], None))
    n3d = len(items)

    sdf_text = None
    if cfg.do_3d:
        sdf_text = ST.sdf_of(items) if items else ""

    if progress:
        progress(0.62, "计算化学空间 PCA…")
    chemspace = None
    if cfg.do_pca and CS.RDKIT_OK and len(hits_df):
        bg = df[df["status"] == "Sample"]
        try:
            chemspace = CS.build_chemspace(hits_df, bg, max_bg=int(cfg.pca_bg),
                                            effect_col=TM.effect_col(direction))
        except Exception:  # noqa: BLE001
            chemspace = None

    if progress:
        progress(0.7, "写报告…")
    js_rel = R.ensure_plotly_js(outdir)
    h2c_rel = R.ensure_html2canvas(outdir)
    pptx_rel = R.ensure_pptx_js(outdir)

    brief = _build_brief(df, qc_df, hits_df, cfg, direction,
                        cfg.hit_rule.describe(), outdir)
    plate_htmls = []
    summary = os.path.join(outdir, "summary.html")
    plate_htmls_en = []
    summary_en = ""
    qc_index = {r["plate_id"]: r for _, r in qc_df.iterrows()}
    n = len(per_plate)
    _langs = {"zh": ["zh"], "en": ["en"], "both": ["zh", "en"]}.get(
        getattr(cfg, "report_lang", "zh"), ["zh"])
    for _li, _lang in enumerate(_langs):
        _suffix = "" if _lang == "zh" else "_EN"
        for i, pid in enumerate(plate_order):
            g = per_plate[pid]
            safe = "".join(c if c not in '\\/:*?"<>|' else "_" for c in str(pid))
            p = os.path.join(outdir, f"plate_{safe}{_suffix}.html")
            RB.per_plate_report(g, qc_index[pid], cfg.hit_rule.describe(), p, js_rel,
                                max_2d=cfg.max_2d, max_3d=cfg.max_3d, do_3d=cfg.do_3d,
                                direction=direction, h2c_rel=h2c_rel, lang=_lang,
                            pptx_rel=pptx_rel)
            if _lang == "zh":
                plate_htmls.append(p)
            else:
                plate_htmls_en.append(p)
            if progress:
                progress(0.7 + 0.22 * (_li * n + i + 1) / max(1, n * len(_langs)),
                         f"写报告 {_lang} {i + 1}/{n}")

        _sum = os.path.join(outdir, f"summary{_suffix}.html")
        RB.summary_report(df, qc_df, cfg.hit_rule.describe(), _sum, js_rel,
                          em, eb, sweep, self_contained=cfg.self_contained_summary,
                          chemspace=chemspace, max_2d=cfg.max_2d,
                          max_3d=cfg.max_3d, do_3d=cfg.do_3d,
                          frag_struct=cfg.frag_struct, sdf_text=sdf_text,
                          direction=direction,
                          enrich_bg_info=str(len(bg_smiles)) + (
                              f"/{len(bg_all)}" if len(bg_smiles) < len(bg_all) else ""),
                          pains_sum=pains_sum, clusters=clusters,
                          effect_hlines=effect_hlines,
                          scatter_spec=scatter_spec,
                          mapping=cfg.mapping,
                          frag_enabled=bool(cfg.do_frag),
                          norm_note=("含 B-score（行列校正）" if cfg.do_bscore else ""),
                          h2c_rel=h2c_rel, lang=_lang,
                          qc_show_warnings=bool(getattr(cfg, "qc_show_warnings", False)),
                          brief=brief, pptx_rel=pptx_rel)
        if _lang == "zh":
            summary = _sum
        else:
            summary_en = _sum
    if not os.path.exists(summary) and summary_en:
        summary = summary_en

    if sdf_text:
        with open(os.path.join(outdir, "hits_3d.sdf"), "w",
                  encoding="utf-8") as fh:
            fh.write(sdf_text)

    # 数据表导出
    df.to_csv(os.path.join(outdir, "all_wells.csv"), index=False, encoding="utf-8-sig")
    qc_df.to_csv(os.path.join(outdir, "qc_summary.csv"), index=False, encoding="utf-8-sig")
    hits_df.to_csv(os.path.join(outdir, "hits.csv"), index=False, encoding="utf-8-sig")
    if em is not None and len(em):
        em.to_csv(os.path.join(outdir, "fragment_enrichment_murcko.csv"),
                  index=False, encoding="utf-8-sig")
    if eb is not None and len(eb):
        eb.to_csv(os.path.join(outdir, "fragment_enrichment_brics.csv"),
                  index=False, encoding="utf-8-sig")
    if isinstance(clusters, pd.DataFrame) and len(clusters):
        clusters.to_csv(os.path.join(outdir, "hit_clusters.csv"),
                        index=False, encoding="utf-8-sig")

    # Excel 结果表（LHD 风格 + 公式说明页）
    excel_export_path = ""
    if getattr(cfg, "excel_export", False):
        try:
            from . import excel_export as _XL
            _rule = (cfg.hit_rule.describe() if hasattr(cfg.hit_rule, "describe")
                     else str(cfg.hit_rule))
            excel_export_path = _XL.write_workbook(
                df, qc_df, os.path.join(outdir, "结果汇总_含公式.xlsx"),
                rule_desc=_rule,
                version=getattr(cfg, "_client_version", ""),
                title="HTS 筛选结果")
            print("Excel 结果表:", excel_export_path)
        except Exception as exc:  # noqa: BLE001
            print("Excel 结果表导出失败:", exc)

    # 索引页
    with open(os.path.join(outdir, "index.html"), "w", encoding="utf-8") as fh:
        links = "".join(f'<li><a href="{os.path.basename(p)}">{os.path.basename(p)}</a></li>'
                        for p in plate_htmls)
        en_links = ''
        if summary_en:
            en_links = ('<p><a href="summary_EN.html"><b>→ English summary</b></a></p>'
                        '<p style="font-size:12px;color:#6b7280">English plate reports: '
                        + str(len(plate_htmls_en)) + '</p>')
        fh.write(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>报告索引</title><style>body{{font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
padding:28px;color:#1f2937}}a{{color:#1565c0}}h1{{font-size:19px}}
ul{{columns:3;column-gap:24px}}</style></head><body>
<h1>筛选报告索引（{len(plate_htmls)} 块板）</h1>
<p><a href="summary.html"><b>→ 汇总报告（可交互）</b></a></p>{en_links}
<ul>{links}</ul></body></html>""")

    zip_path = None
    if cfg.make_zip:
        zip_path = outdir.rstrip("\\/") + ".zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(outdir):
                for f in files:
                    fp = os.path.join(root, f)
                    zf.write(fp, os.path.relpath(fp, outdir))

    if progress:
        progress(1.0, "完成")

    return {"all_df": df, "qc_df": qc_df, "hits_df": hits_df,
            "excel": excel_export_path,
            "outdir": outdir, "summary_html": summary,
            "plate_htmls": plate_htmls, "zip": zip_path,
            "summary_html_en": summary_en, "plate_htmls_en": plate_htmls_en,
            "enrich_murcko": em, "enrich_brics": eb, "sweep": sweep,
            "chemspace": chemspace, "sdf": sdf_text,
            "pains_sum": pains_sum, "clusters": clusters,
            "n_3d": n3d, "n_struct_items": len(items)}
