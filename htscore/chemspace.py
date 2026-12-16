# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""命中化合物的化学空间分析：Morgan 指纹 → PCA 降维。

不依赖 sklearn：用协方差矩阵特征分解求主成分（背景库上万条也不慢）。
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

try:
    from rdkit import Chem, RDLogger
    from rdkit.Chem import AllChem, Descriptors, rdMolDescriptors
    RDLogger.DisableLog("rdApp.*")
    RDKIT_OK = True
except Exception:  # noqa: BLE001
    RDKIT_OK = False


DESC_FUNCS = {}


def _desc_funcs():
    if DESC_FUNCS or not RDKIT_OK:
        return DESC_FUNCS
    DESC_FUNCS.update({
        "MW": Descriptors.MolWt,
        "LogP": Descriptors.MolLogP,
        "TPSA": Descriptors.TPSA,
        "HBD": Descriptors.NumHDonors,
        "HBA": Descriptors.NumHAcceptors,
        "RotB": Descriptors.NumRotatableBonds,
        "Rings": Descriptors.RingCount,
        "ArRings": Descriptors.NumAromaticRings,
        "Fsp3": Descriptors.FractionCSP3,
    })
    return DESC_FUNCS


def descriptors(smiles: str) -> Optional[Dict[str, float]]:
    if not RDKIT_OK or not smiles:
        return None
    try:
        m = Chem.MolFromSmiles(smiles)
    except Exception:  # noqa: BLE001
        return None
    if m is None:
        return None
    out = {}
    for k, f in _desc_funcs().items():
        try:
            out[k] = float(f(m))
        except Exception:  # noqa: BLE001
            out[k] = float("nan")
    return out


def _bit_vect(mol, radius: int, n_bits: int):
    """兼容新旧 rdkit 的 Morgan 位指纹（新版改名去掉了尾部的 s）。"""
    for mod in (AllChem, rdMolDescriptors):
        for name in ("GetMorganFingerprintAsBitVect",
                     "GetMorganFingerprintAsBitVectors"):
            fn = getattr(mod, name, None)
            if fn is not None:
                try:
                    return fn(mol, radius, nBits=n_bits)
                except Exception:  # noqa: BLE001
                    continue
    return None


def fingerprints(smiles_list: Sequence[str], radius: int = 2,
                 n_bits: int = 1024) -> np.ndarray:
    """Morgan（ECFP4）位指纹矩阵，返回 (n, n_bits) 的 float32。"""
    n = len(smiles_list)
    X = np.zeros((n, n_bits), dtype=np.float32)
    if not RDKIT_OK:
        return X
    ok = 0
    for i, s in enumerate(smiles_list):
        if not s or not isinstance(s, str):
            continue
        try:
            m = Chem.MolFromSmiles(s)
            if m is None:
                continue
            fp = _bit_vect(m, radius, n_bits)
            if fp is None:
                raise RuntimeError("rdkit 不提供 Morgan 位指纹接口")
            X[i, list(fp.GetOnBits())] = 1.0
            ok += 1
        except Exception:  # noqa: BLE001
            continue
    return X


def pca(X: np.ndarray, n_comp: int = 3):
    """协方差特征分解版 PCA。返回 (coords, explained_variance_ratio)。"""
    X = np.asarray(X, dtype=np.float64)
    n = X.shape[0]
    if n < 3:
        return np.zeros((n, n_comp)), np.zeros(n_comp)
    mu = X.mean(axis=0, keepdims=True)
    Xc = X - mu
    k = int(min(n_comp, X.shape[1]))
    if X.shape[1] <= X.shape[0]:
        C = Xc.T @ Xc / max(1, n - 1)
        vals, vecs = np.linalg.eigh(C)
    else:
        G = Xc @ Xc.T / max(1, n - 1)
        vals, u = np.linalg.eigh(G)
        vals = np.clip(vals, 0, None)
        vecs = Xc.T @ (u / np.sqrt(np.clip(vals, 1e-12, None) * max(1, n - 1)))
    order = np.argsort(vals)[::-1]
    vals = np.clip(vals[order], 0, None)
    vecs = vecs[:, order]
    coords = Xc @ vecs[:, :k]
    total = vals.sum()
    evr = (vals / total)[:k] if total > 0 else np.zeros(k)
    return coords, evr


def build_chemspace(hit_df: pd.DataFrame, bg_df: pd.DataFrame,
                    max_bg: int = 6000, seed: int = 42,
                    n_bits: int = 1024,
                    effect_col: str = "inhibition_pct") -> Optional[dict]:
    """构造化学空间数据。hit_df / bg_df 需含 smiles 列。

    命中全部保留，背景随机抽样 max_bg 条用于控制图规模。
    """
    if not RDKIT_OK:
        return None

    def prep(df, tag):
        d = df.copy()
        d = d[d["smiles"].astype(str).str.len() > 3]
        if not len(d):
            return pd.DataFrame()
        d = d.assign(_tag=tag)
        keep = [c for c in ("smiles", "compound_id", "plate_id",
                            effect_col, "z_score", "well") if c in d.columns]
        d = d[keep + ["_tag"]]
        for c in ("compound_id", "plate_id", effect_col, "z_score", "well"):
            if c not in d.columns:
                d[c] = "" if c in ("compound_id", "plate_id", "well") else np.nan
        return d

    h = prep(hit_df, "Hit")
    b = prep(bg_df, "Background")
    if not len(h):
        return None
    if len(b) > max_bg:
        b = b.sample(max_bg, random_state=seed)
    d = pd.concat([h, b], ignore_index=True)

    X = fingerprints(d["smiles"].tolist(), n_bits=n_bits)
    if float(X.sum()) == 0.0:
        return None
    coords, evr = pca(X, 3)

    descs = [descriptors(s) or {} for s in d["smiles"]]
    for k in ("MW", "LogP", "TPSA", "HBD", "HBA", "RotB", "Rings", "ArRings", "Fsp3"):
        d[k] = [dd.get(k, np.nan) for dd in descs]

    return {
        "n": int(len(d)),
        "n_hit": int(len(h)),
        "n_bg": int(len(b)),
        "evr": [float(v) for v in evr],
        "p1": _r(coords[:, 0]),
        "p2": _r(coords[:, 1]),
        "p3": _r(coords[:, 2]) if coords.shape[1] > 2 else [0.0] * len(d),
        "hit": [1 if t == "Hit" else 0 for t in d["_tag"]],
        "cid": _s(d["compound_id"]),
        "plate": _s(d["plate_id"]),
        "inh": _r(d[effect_col].astype(float).fillna(0)),
        "z": _r(d["z_score"].astype(float).fillna(0)),
        "MW": _r(d["MW"]), "LogP": _r(d["LogP"]), "TPSA": _r(d["TPSA"]),
        "HBD": _r(d["HBD"]), "HBA": _r(d["HBA"]), "RotB": _r(d["RotB"]),
        "Rings": _r(d["Rings"]), "Fsp3": _r(d["Fsp3"]),
    }


def _r(s) -> list:
    return [None if (v is None or (isinstance(v, float) and not np.isfinite(v)))
            else round(float(v), 3) for v in s]


def _s(s) -> list:
    return ["" if v is None else str(v) for v in s]


PCA_COLORS = [
    ("hit", "命中 / 背景"),
    ("inh", "抑制率 %"),
    ("z", "z-score"),
    ("MW", "分子量"),
    ("LogP", "cLogP"),
    ("TPSA", "TPSA"),
    ("HBD", "氢键供体数"),
    ("HBA", "氢键受体数"),
    ("Rings", "环数"),
    ("Fsp3", "Fsp3"),
]


def chemspace_html(payload: Optional[dict], div_id: str = "pca",
                   effect_label: str = "抑制率") -> tuple:
    """返回 (html, extra_js)。effect_label 随命中方向切换（抑制率 / 激活率）。"""
    if not payload:
        return ('<div class="warnbox">缺少 rdkit 或命中数为 0，无法做 PCA。</div>', "")

    colors = [(k, f"{effect_label} %" if k == "inh" else lab) for k, lab in PCA_COLORS]
    opts = "".join(f'<option value="{k}">{lab}</option>' for k, lab in colors)
    evr = payload["evr"]
    note = (f"PC1 {evr[0]*100:.1f}% ｜ PC2 {evr[1]*100:.1f}% ｜ PC3 {evr[2]*100:.1f}%"
            f"（累计 {sum(evr[:3])*100:.1f}%）")

    html = f"""
<div class="card">
  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
    <select class="sel" id="{div_id}_color" style="margin-bottom:0">{opts}</select>
    <select class="sel" id="{div_id}_axis" style="margin-bottom:0">
      <option value="p1p2">PC1 × PC2</option>
      <option value="p1p3">PC1 × PC3</option>
      <option value="p2p3">PC2 × PC3</option>
    </select>
    <label style="font-size:13px;display:flex;align-items:center;gap:5px;cursor:pointer">
      <input type="checkbox" id="{div_id}_only"> 只看命中</label>
  </div>
  <div class="note" id="{div_id}_note">解释方差：{note} ｜ 命中 {payload['n_hit']} 个，背景抽样 {payload['n_bg']} 个</div>
  <div id="{div_id}_div"></div>
  <div class="note">基于 Morgan（ECFP4, 1024 bit）指纹的 PCA。命中点若聚成簇，
    说明筛选到的骨架集中；若均匀散开，说明命中是分散的个别化合物。<br>
    注意：指纹有 1024 个二值维度，方差天然分散在几百个方向上，
    所以单个主成分的解释方差偏低（个位数百分比）属正常。
    这张图的价值在于<b>点与点的相对远近和是否成簇</b>，不在方差占比。</div>
</div>"""

    js = f"""
const PCA = {json.dumps(payload, ensure_ascii=False)};
const AXNAME = {{p1:'PC1', p2:'PC2', p3:'PC3'}};
function drawPCA(){{
  const c=document.getElementById('{div_id}_color').value;
  const ax=document.getElementById('{div_id}_axis').value;
  const only=document.getElementById('{div_id}_only').checked;
  const xs=PCA[ax.slice(0,2)], ys=PCA[ax.slice(2,4)];
  const isCat = (c==='hit');
  const traces=[];
  const pick=(v)=>{{const ix=[];for(let i=0;i<PCA.n;i++) if(PCA.hit[i]===v) ix.push(i); return ix;}};
  if(isCat){{
    if(!only){{
      const ix=pick(0);
      traces.push({{x:ix.map(i=>xs[i]), y:ix.map(i=>ys[i]), mode:'markers', name:'背景',
        type:'scattergl',
        marker:{{color:'#90a4ae',size:5,opacity:0.4,line:{{width:0}}}},
        text:ix.map(i=>PCA.cid[i]+'<br>背景'),
        hovertemplate:'%{{text}}<extra>背景</extra>'}});
    }}
    const ixh=pick(1);
    traces.push({{x:ixh.map(i=>xs[i]), y:ixh.map(i=>ys[i]), mode:'markers', name:'命中',
      type:'scattergl',
      marker:{{color:'#c62828',size:9,opacity:0.95,line:{{width:0.4,color:'#fff'}}}},
      text:ixh.map(i=>PCA.cid[i]+'<br>板 '+PCA.plate[i]+'<br>{effect_label} '+PCA.inh[i]+'%'),
      hovertemplate:'%{{text}}<extra>命中</extra>'}});
  }} else {{
    if(!only){{
      const ix=[]; for(let i=0;i<PCA.n;i++) if(PCA[c][i]!==null && PCA.hit[i]===0) ix.push(i);
      traces.push({{x:ix.map(i=>xs[i]), y:ix.map(i=>ys[i]), mode:'markers', name:'背景',
        type:'scattergl',
        marker:{{color:ix.map(i=>PCA[c][i]),colorscale:'Viridis',size:5,opacity:0.45,
          showscale:true,colorbar:{{thickness:12}}}},
        text:ix.map(i=>PCA.cid[i]+'<br>背景'),
        hovertemplate:'%{{text}}<extra></extra>'}});
    }}
    const ixh=[]; for(let i=0;i<PCA.n;i++) if(PCA[c][i]!==null && PCA.hit[i]===1) ixh.push(i);
    traces.push({{x:ixh.map(i=>xs[i]), y:ixh.map(i=>ys[i]), mode:'markers', name:'命中',
      type:'scattergl',
      marker:{{color:only?ixh.map(i=>PCA[c][i]):'#c62828',
        colorscale:only?'Viridis':undefined,
        showscale:only, colorbar:only?{{thickness:12}}:undefined,
        size:11,line:{{width:1.2,color:'#fff'}}}},
      text:ixh.map(i=>PCA.cid[i]+'<br>板 '+PCA.plate[i]+'<br>{effect_label} '+PCA.inh[i]+'%'),
      hovertemplate:'%{{text}}<extra>命中</extra>'}});
  }}
  Plotly.react('{div_id}_div', traces, {{
    title:{{text:'化学空间 PCA',x:0.01,font:{{size:15}}}},
    xaxis:{{title:AXNAME[ax.slice(0,2)]}}, yaxis:{{title:AXNAME[ax.slice(2,4)]}},
    height:560, margin:{{l:60,r:20,t:42,b:55}}, template:'plotly_white',
    legend:{{orientation:'h',y:1.08,x:1,xanchor:'right'}}
  }},{{responsive:true,displaylogo:false}});
}}
document.addEventListener('DOMContentLoaded',()=>{{
  document.getElementById('{div_id}_color').onchange=drawPCA;
  document.getElementById('{div_id}_axis').onchange=drawPCA;
  document.getElementById('{div_id}_only').onchange=drawPCA;
  drawPCA();
}});
"""
    return html, js
