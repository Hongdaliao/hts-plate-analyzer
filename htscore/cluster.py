# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""命中化合物结构聚类：Morgan 指纹 + Tanimoto 距离 + Butina 聚类。

把命中归成骨架家族：同一家族 = 距离小于 cutoff 的化合物群，
代表元（centroid）是家族里与其它成员平均距离最小的分子。
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd

try:
    from rdkit import Chem, DataStructs, RDLogger
    from rdkit.Chem import AllChem
    from rdkit.ML.Cluster.Butina import ClusterData
    RDLogger.DisableLog("rdApp.*")
    RDKIT_OK = True
except Exception:  # noqa: BLE001
    RDKIT_OK = False


def _fps(smiles_list: List[str]):
    fps = []
    for s in smiles_list:
        m = Chem.MolFromSmiles(s) if s and isinstance(s, str) else None
        if m is None:
            fps.append(None)
        else:
            gen = AllChem.GetMorganGenerator(radius=2, fpSize=1024)
            fps.append(gen.GetFingerprint(m))
    return fps


def butina(smiles_list: List[str], cutoff: float = 0.4) -> Optional[pd.DataFrame]:
    """对命中列表聚类。返回按家族大小排序的 DataFrame：

    cluster_id (1 起), n_members, centroid(化合物ID), members(化合物ID列表), mean_sim
    输入顺序应与 compounds 表一致，调用方用位置索引回贴标签。
    """
    if not RDKIT_OK or len(smiles_list) < 2:
        return None
    fps = _fps(smiles_list)
    valid = [i for i, f in enumerate(fps) if f is not None]
    if len(valid) < 2:
        return None
    nf = [fps[i] for i in valid]
    n = len(nf)
    dists = []
    for i in range(1, n):
        sims = DataStructs.BulkTanimotoSimilarity(nf[i], nf[:i])
        dists.extend(1.0 - np.asarray(sims))
    try:
        clusters = ClusterData(dists, n, float(cutoff), isDistData=True)
    except Exception:  # noqa: BLE001
        return None
    rows = []
    for k, cl in enumerate(sorted(clusters, key=len, reverse=True), start=1):
        members = [valid[i] for i in cl]
        cen = valid[cl[0]]
        sims = DataStructs.BulkTanimotoSimilarity(nf[cl[0]], nf)
        own = [sims[i] for i in cl]
        rows.append({
            "cluster_id": k,
            "n_members": len(cl),
            "centroid_idx": cen,
            "centroid": None,  # 由调用方填化合物ID
            "members_idx": members,
            "mean_sim": float(np.mean(own)),
        })
    return pd.DataFrame(rows)


def label_hits(hits_df: pd.DataFrame, cutoff: float = 0.4,
               id_col: str = "compound_id") -> tuple:
    """给命中表加 cluster_id 列。返回 (带标签的 df, 家族汇总表)。

    家族汇总表 members 列是化合物ID列表；无 SMILES/聚类失败时返回 (原表, None)。
    """
    out = hits_df.copy()
    out["cluster_id"] = np.nan
    smiles = out.get("smiles", pd.Series(dtype=str)).tolist()
    cl = butina(smiles, cutoff)
    if cl is None:
        return out, None
    ids = out[id_col].astype(str).tolist()
    for _, r in cl.iterrows():
        out.iloc[list(r["members_idx"]),
                 out.columns.get_loc("cluster_id")] = r["cluster_id"]
    cl["centroid"] = [ids[i] for i in cl["centroid_idx"]]
    cl["members"] = [", ".join(ids[i] for i in m[:20])
                     + ("…" if len(m) > 20 else "")
                     for m in cl["members_idx"]]
    return out, cl.drop(columns=["members_idx", "centroid_idx"])
