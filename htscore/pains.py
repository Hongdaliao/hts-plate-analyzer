# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""PAINS / BRENK / NIH 假阳性告警（rdkit FilterCatalog）。

HTS 初筛命中的标准清洗步骤：泛 assay 干扰物（聚集诱导、荧光淬灭、
反应性基团等）会给出假阳性信号。命中汇总表会附加告警列。
"""
from __future__ import annotations

from typing import List, Optional

import pandas as pd

try:
    from rdkit import Chem, RDLogger
    from rdkit.Chem.rdfiltercatalog import FilterCatalog, FilterCatalogParams
    RDLogger.DisableLog("rdApp.*")
    _params = FilterCatalogParams()
    _params.AddCatalog(FilterCatalogParams.FilterCatalogs.PAINS)
    _params.AddCatalog(FilterCatalogParams.FilterCatalogs.BRENK)
    _params.AddCatalog(FilterCatalogParams.FilterCatalogs.NIH)
    _CAT = FilterCatalog(_params)
    RDKIT_OK = True
except Exception:  # noqa: BLE001
    _CAT = None
    RDKIT_OK = False


def alert_names(smiles: str) -> List[str]:
    """返回一个分子命中的告警规则名（去重、保序）。"""
    if not RDKIT_OK or not smiles or not isinstance(smiles, str):
        return []
    try:
        m = Chem.MolFromSmiles(smiles)
        if m is None:
            return []
        names = []
        for match in _CAT.GetMatches(m):
            d = match.GetDescription()
            if d not in names:
                names.append(d)
        return names
    except Exception:  # noqa: BLE001
        return []


def annotate(df: pd.DataFrame, smiles_col: str = "smiles") -> pd.DataFrame:
    """给（命中）表新增 pains_alerts（逗号分隔规则名）与 n_alerts 两列。"""
    out = df.copy()
    names = [alert_names(s) for s in out.get(smiles_col, pd.Series(dtype=str))]
    out["pains_alerts"] = ["; ".join(n) for n in names]
    out["n_alerts"] = [len(n) for n in names]
    return out


def summarize(df: pd.DataFrame) -> Optional[dict]:
    """告警汇总：总数 / 有告警数 / PAINS 数 / 各规则计数。"""
    if df is None or not len(df):
        return None
    n = len(df)
    has = df[df["n_alerts"] > 0] if "n_alerts" in df else df.iloc[0:0]
    pains_mask = df["pains_alerts"].fillna("").str.contains("Pains|PAINS", case=False, regex=True)
    counts: dict = {}
    for s in df["pains_alerts"].fillna(""):
        for rule in [x.strip() for x in s.split(";") if x.strip()]:
            counts[rule] = counts.get(rule, 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:10]
    return {
        "n_total": n,
        "n_alerted": int(len(has)),
        "n_pains": int(pains_mask.sum()),
        "rule_counts": top,
    }
