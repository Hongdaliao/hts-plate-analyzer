# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""B-score：行 × 列双向中位数迭代校正（median polish），压边缘效应与系统性漂移。

经典定义（Plate & Li 2001）：对每块板的 Sample 孔矩阵做双向中位数分解
    x_ij = grand + row_i + col_j + resid_ij
    b_score = resid / (1.4826 × MAD(resid))
b_score 受某行/某列整体漂移的影响远小于普通 z-score，适合有边缘效应、
加样针位偏差的板。命中方向与 z-score 一致：信号降低 → 负值。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def median_polish(matrix: np.ndarray, n_iter: int = 10):
    """对含 NaN 的矩阵做 Tukey 中位数打磨，返回 (resid, row_eff, col_eff, grand)。"""
    m = np.asarray(matrix, dtype=float)
    nr, nc = m.shape
    mask = np.isfinite(m)
    if mask.sum() < 6 or nr < 2 or nc < 2:
        return None, None, None, None
    z = np.where(mask, m, 0.0)
    row = np.zeros(nr)
    col = np.zeros(nc)
    grand = 0.0
    for _ in range(n_iter):
        # 行中位数
        for i in range(nr):
            v = z[i, mask[i]]
            if len(v) == 0:
                continue
            r = float(np.median(v))
            z[i, mask[i]] -= r
            row[i] += r
        # 列中位数
        for j in range(nc):
            v = z[mask[:, j], j]
            if len(v) == 0:
                continue
            c = float(np.median(v))
            z[mask[:, j], j] -= c
            col[j] += c
        # 总中位数
        v = z[mask]
        g = float(np.median(v))
        z[mask] -= g
        grand += g
    resid = np.where(mask, z, np.nan)
    return resid, row, col, grand


def add_bscore(df: pd.DataFrame, value_col: str = "value") -> pd.DataFrame:
    """逐板对 Sample 孔做 median polish，新增 b_score 列（对照孔为 NaN）。"""
    out = df.copy()
    out["b_score"] = np.nan
    for pid, g in df.groupby("plate_id"):
        s = g[g["status"] == "Sample"]
        if len(s) < 6:
            continue
        piv = s.pivot_table(index="row", columns="col", values=value_col, aggfunc="first")
        piv = piv.reindex(columns=sorted(piv.columns))
        resid, _, _, _ = median_polish(piv.values)
        if resid is None:
            continue
        r = resid[np.isfinite(resid)]
        med = float(np.median(r))
        mad = float(np.median(np.abs(r - med)))
        scale = 1.4826 * mad if mad > 0 else (float(np.std(r, ddof=1)) if len(r) > 1 else 0.0)
        if not scale:
            continue
        bn = (resid - med) / scale
        bmap = {(row_i, col_j): bn[k, j]
                for k, row_i in enumerate(piv.index)
                for j, col_j in enumerate(piv.columns)
                if np.isfinite(bn[k, j])}
        idx = s.index
        keys = list(zip(g.loc[idx, "row"], g.loc[idx, "col"]))
        out.loc[idx, "b_score"] = [bmap.get(k, np.nan) for k in keys]
    return out
