# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""板指标计算：归一化、抑制率、z-score、Z' 等质控量。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Sequence

import numpy as np
import pandas as pd

CONTROL_GROUPS = ("Positive", "Negative")


@dataclass
class PlateMetrics:
    plate_id: str
    n_total: int = 0
    n_sample: int = 0
    n_pos: int = 0
    n_neg: int = 0
    pos_mean: float = np.nan
    pos_sd: float = np.nan
    pos_median: float = np.nan
    pos_cv: float = np.nan
    neg_mean: float = np.nan
    neg_sd: float = np.nan
    neg_median: float = np.nan
    neg_cv: float = np.nan
    sample_mean: float = np.nan
    sample_sd: float = np.nan
    sample_median: float = np.nan
    sample_mad: float = np.nan
    z_factor: float = np.nan
    z_prime: float = np.nan
    ssmd: float = np.nan
    sb_ratio: float = np.nan          # 信号/背景 = neg/pos
    dynamic_range: float = np.nan
    signal_median: float = np.nan
    warnings: list = field(default_factory=list)


def robust_sd(x: pd.Series) -> float:
    med = np.nanmedian(x)
    mad = np.nanmedian(np.abs(x - med))
    return 1.4826 * mad if mad > 0 else np.nanstd(x, ddof=1)


def compute_controls(df: pd.DataFrame, value_col: str = "value") -> Dict[str, float]:
    """从含 status 列的长表里提取对照统计量。"""
    out = {}
    for grp in CONTROL_GROUPS:
        v = df.loc[df["status"] == grp, value_col].dropna()
        out[f"n_{grp.lower()}"] = len(v)
        if len(v) == 0:
            continue
        out[f"{grp.lower()}_mean"] = float(v.mean())
        out[f"{grp.lower()}_sd"] = float(v.std(ddof=1)) if len(v) > 1 else np.nan
        out[f"{grp.lower()}_median"] = float(v.median())
        out[f"{grp.lower()}_cv"] = float(v.std(ddof=1) / v.mean() * 100) if len(v) > 1 and v.mean() else np.nan
    return out


def add_normalized(df: pd.DataFrame, value_col: str = "value",
                   pos_mean: Optional[float] = None,
                   neg_mean: Optional[float] = None,
                   sample_center: Optional[float] = None,
                   sample_scale: Optional[float] = None,
                   robust: bool = False) -> pd.DataFrame:
    """在长表上新增 activity_pct / inhibition_pct / z_score 三列。

    activity_pct   = 100 * (x - pos) / (neg - pos)      阴性对照=100，阳性对照=0
    inhibition_pct = 100 - activity_pct
    z_score        = (x - 样本中心) / 样本尺度         （命中为负值）
    """
    out = df.copy()
    x = out[value_col]

    if pos_mean is None:
        pos_mean = out.loc[out["status"] == "Positive", value_col].mean()
    if neg_mean is None:
        neg_mean = out.loc[out["status"] == "Negative", value_col].mean()
    if sample_center is None or sample_scale is None:
        s = out.loc[out["status"] == "Sample", value_col].dropna()
        center = s.median() if robust else s.mean()
        scale = robust_sd(s) if robust else (s.std(ddof=1) if len(s) > 1 else np.nan)
        if sample_center is None:
            sample_center = center
        if sample_scale is None:
            sample_scale = scale

    denom = (neg_mean - pos_mean)
    if denom and not np.isclose(denom, 0):
        out["activity_pct"] = 100.0 * (x - pos_mean) / denom
        out["inhibition_pct"] = 100.0 - out["activity_pct"]
    else:
        out["activity_pct"] = np.nan
        out["inhibition_pct"] = np.nan

    if neg_mean is not None and not np.isclose(neg_mean, 0):
        # v3.17：仅用阴性对照归一化的抑制率（老项目口径：1 - 读数/阴性均值）
        out["inhibition_neg_pct"] = 100.0 * (neg_mean - x) / neg_mean
    else:
        out["inhibition_neg_pct"] = np.nan

    if sample_scale and not np.isclose(sample_scale, 0):
        out["z_score"] = (x - sample_center) / sample_scale
    else:
        out["z_score"] = np.nan
    return out


def apply_custom_formula(df: pd.DataFrame, name: str, expr: str) -> pd.DataFrame:
    """按用户表达式新增一列。可用变量为表内已有列名 + numpy 的 np。

    例：(neg_mean - value) / (neg_mean - pos_mean) * 100
    表达式在受限命名空间内求值，仅暴露表列与 np。
    """
    out = df.copy()
    env = {c: out[c].values for c in out.columns
           if pd.api.types.is_numeric_dtype(out[c])}
    env["np"] = np
    env["__builtins__"] = {}
    try:
        res = eval(compile(expr.strip(), "<formula>", "eval"), env)  # noqa: S307
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"公式求值失败：{exc}") from exc
    out[name] = np.asarray(res, dtype=float)
    return out


def plate_metrics(df: pd.DataFrame, plate_id: str,
                  value_col: str = "value") -> PlateMetrics:
    """逐板质控量。df 需含 status 列。"""
    m = PlateMetrics(plate_id=plate_id, n_total=len(df))
    pos = df.loc[df["status"] == "Positive", value_col].dropna()
    neg = df.loc[df["status"] == "Negative", value_col].dropna()
    smp = df.loc[df["status"] == "Sample", value_col].dropna()

    m.n_pos, m.n_neg, m.n_sample = len(pos), len(neg), len(smp)
    m.signal_median = float(df[value_col].median()) if len(df) else np.nan

    if len(pos):
        m.pos_mean, m.pos_median = float(pos.mean()), float(pos.median())
        m.pos_sd = float(pos.std(ddof=1)) if len(pos) > 1 else np.nan
        m.pos_cv = float(m.pos_sd / m.pos_mean * 100) if m.pos_mean else np.nan
    if len(neg):
        m.neg_mean, m.neg_median = float(neg.mean()), float(neg.median())
        m.neg_sd = float(neg.std(ddof=1)) if len(neg) > 1 else np.nan
        m.neg_cv = float(m.neg_sd / m.neg_mean * 100) if m.neg_mean else np.nan
    if len(smp):
        m.sample_mean, m.sample_median = float(smp.mean()), float(smp.median())
        m.sample_sd = float(smp.std(ddof=1)) if len(smp) > 1 else np.nan
        m.sample_mad = robust_sd(smp)

    if len(pos) and len(neg):
        sd_p, sd_n = m.pos_sd, m.neg_sd
        if np.isfinite(sd_p) and np.isfinite(sd_n):
            m.z_prime = float(1 - 3 * (sd_p + sd_n) / abs(m.neg_mean - m.pos_mean))
            m.z_factor = m.z_prime
            denom = np.sqrt(sd_p ** 2 + sd_n ** 2)
            m.ssmd = float(abs(m.neg_mean - m.pos_mean) / denom) if denom else np.nan
        if m.pos_mean and not np.isclose(m.pos_mean, 0):
            m.sb_ratio = float(m.neg_mean / m.pos_mean)
        m.dynamic_range = float(abs(m.neg_mean - m.pos_mean))

    if m.n_pos == 0:
        m.warnings.append("未找到 Positive 对照孔")
    if m.n_neg == 0:
        m.warnings.append("未找到 Negative 对照孔")
    if np.isfinite(m.z_prime) and m.z_prime < 0.5:
        m.warnings.append(f"Z' = {m.z_prime:.2f} < 0.5，该板数据质量不足")
    if np.isfinite(m.sb_ratio) and m.sb_ratio < 2:
        m.warnings.append(f"S/B = {m.sb_ratio:.2f} < 2，动态范围偏小")
    if np.isfinite(m.neg_cv) and m.neg_cv > 20:
        m.warnings.append(f"阴性对照 CV = {m.neg_cv:.1f}% > 20%")
    return m


def metrics_to_row(m: PlateMetrics) -> dict:
    return {
        "plate_id": m.plate_id,
        "n_wells": m.n_total,
        "n_sample": m.n_sample,
        "n_positive": m.n_pos,
        "n_negative": m.n_neg,
        "pos_mean": m.pos_mean,
        "pos_sd": m.pos_sd,
        "pos_cv_pct": m.pos_cv,
        "neg_mean": m.neg_mean,
        "neg_sd": m.neg_sd,
        "neg_cv_pct": m.neg_cv,
        "sample_median": m.sample_median,
        "sample_mad": m.sample_mad,
        "signal_median": m.signal_median,
        "Z_prime": m.z_prime,
        "SSMD": m.ssmd,
        "S_over_B": m.sb_ratio,
        "dynamic_range": m.dynamic_range,
        "warnings": "; ".join(m.warnings),
    }
