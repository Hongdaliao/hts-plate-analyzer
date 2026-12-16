# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""命中化合物的化学片段富集分析（rdkit）。

两档粒度：
  - Murcko 骨架（Bemis-Murcko scaffold）
  - BRICS 片段（按可合成键切割）
并同时统计命中组与全库背景的频率，给出富集倍数，避免「库里本来就多」的假信号。
"""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

try:
    from rdkit import Chem, RDLogger
    from rdkit.Chem import BRICS
    from rdkit.Chem.Scaffolds import MurckoScaffold
    RDLogger.DisableLog("rdApp.*")
    RDKIT_OK = True
except Exception:  # noqa: BLE001
    RDKIT_OK = False


def _mol(smiles: str):
    if not smiles or not isinstance(smiles, str):
        return None
    try:
        return Chem.MolFromSmiles(smiles)
    except Exception:  # noqa: BLE001
        return None


def murcko(smiles: str) -> Optional[str]:
    m = _mol(smiles)
    if m is None:
        return None
    try:
        return MurckoScaffold.MurckoScaffoldSmiles(mol=m, includeChirality=False)
    except Exception:  # noqa: BLE001
        return None


def generic_murcko(smiles: str) -> Optional[str]:
    """骨架再抽象为「碳骨架」形式，忽略原子类型与键级，用于更粗的聚类。"""
    s = murcko(smiles)
    if not s:
        return None
    m = _mol(s)
    if m is None:
        return s
    try:
        return MurckoScaffold.MakeScaffoldGeneric(m)
    except Exception:  # noqa: BLE001
        return s


def brics_fragments(smiles: str) -> List[str]:
    m = _mol(smiles)
    if m is None:
        return []
    try:
        return sorted(BRICS.BRICSDecompose(m))
    except Exception:  # noqa: BLE001
        return []


def fragment_table(smiles_list: List[str], kind: str = "murcko") -> pd.Series:
    """统计片段频次，返回按频次降序的 Series。"""
    from collections import Counter
    cnt = Counter()
    for s in smiles_list:
        if kind == "murcko":
            f = murcko(s)
            frag = [f] if f else []
        elif kind == "generic":
            f = generic_murcko(s)
            frag = [f] if f else []
        elif kind == "brics":
            frag = brics_fragments(s)
        else:
            frag = []
        for f in frag:
            if f:
                cnt[f] += 1
    return pd.Series(cnt, dtype="int64").sort_values(ascending=False)


def enrichment(hit_smiles: List[str], bg_smiles: List[str],
               kind: str = "murcko", top: int = 0,
               min_hit_count: int = 2) -> pd.DataFrame:
    """命中组 vs 背景库的片段富集。

    hit_rate / bg_rate 为组内占比；enrichment = hit_rate / bg_rate。
    top <= 0 表示不截断、返回全部片段（默认）。
    """
    if not RDKIT_OK:
        return pd.DataFrame()

    hits = [s for s in hit_smiles if isinstance(s, str) and s.strip()]
    bg = [s for s in bg_smiles if isinstance(s, str) and s.strip()]
    if not hits or not bg:
        return pd.DataFrame()

    h = fragment_table(hits, kind)
    b = fragment_table(bg, kind)
    nh, nb = len(hits), len(bg)

    rows = []
    for frag, c_h in h.items():
        if c_h < min_hit_count:
            continue
        c_b = int(b.get(frag, 0))
        rate_h = c_h / nh
        rate_b = c_b / nb
        enr = (rate_h / rate_b) if rate_b > 0 else float("inf")
        rows.append({
            "fragment": frag,
            "hit_count": int(c_h),
            "hit_rate_pct": round(rate_h * 100, 2),
            "bg_count": c_b,
            "bg_rate_pct": round(rate_b * 100, 2),
            "enrichment": round(enr, 2) if np_isfinite(enr) else None,
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["enrichment"] = df["enrichment"].astype(float)
    df["enrichment"] = df["enrichment"].fillna(df["hit_rate_pct"].max() * 10)
    df = df.sort_values(["enrichment", "hit_count"], ascending=[False, False])
    return (df if top <= 0 else df.head(top)).reset_index(drop=True)


def np_isfinite(x) -> bool:
    import math
    try:
        return math.isfinite(x)
    except Exception:  # noqa: BLE001
        return False


KIND_LABEL = {"murcko": "Murcko 骨架", "generic": "通用碳骨架", "brics": "BRICS 片段"}
