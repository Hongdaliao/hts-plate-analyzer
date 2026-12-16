# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""化合物与片段的 2D / 3D 结构渲染。

2D 用 rdkit 的 SVG 绘制器，内联进 HTML，完全离线自包含。
3D 用 ETKDG 生成构象 + MMFF 优化，输出 molblock；报告里用 3Dmol.js 交互查看
（若 core/_vendor/3Dmol-min.js 存在），否则退化为「下载 SDF」。
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import List, Optional, Sequence

import numpy as np
import pandas as pd

try:
    from rdkit import Chem, RDLogger
    from rdkit.Chem import AllChem, Draw, rdMolDescriptors
    from rdkit.Chem.Draw import rdMolDraw2D
    RDLogger.DisableLog("rdApp.*")
    RDKIT_OK = True
except Exception:  # noqa: BLE001
    RDKIT_OK = False

VENDOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor")
THREEDMOL = os.path.join(VENDOR_DIR, "3Dmol-min.js")


def has_3dmol() -> bool:
    try:
        return os.path.exists(THREEDMOL) and os.path.getsize(THREEDMOL) > 100_000
    except Exception:  # noqa: BLE001
        return False


def threedmol_js() -> str:
    if not has_3dmol():
        return ""
    with open(THREEDMOL, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


# ---------------------------------------------------------------- 2D


def _mol(smiles: str):
    if not RDKIT_OK or not smiles or not isinstance(smiles, str):
        return None
    try:
        return Chem.MolFromSmiles(smiles)
    except Exception:  # noqa: BLE001
        return None


def frag_to_smarts(smiles: str) -> Optional[str]:
    """把带哑原子的片段 SMILES（[14*]c1cc...）转成可匹配的 SMARTS。"""
    if not smiles:
        return None
    s = re.sub(r"\[\d+\*\]", "*", smiles)
    try:
        q = Chem.MolFromSmarts(s)
    except Exception:  # noqa: BLE001
        return None
    return s if q is not None else None


def mol_svg(smiles: str, width: int = 300, height: int = 210,
            highlight_smarts: Optional[str] = None,
            legend: str = "") -> Optional[str]:
    """返回内联 SVG 字符串（不含 xml 声明）。"""
    m = _mol(smiles)
    if m is None:
        return None
    # 只保留最大的主片段（去掉结晶水 / 盐），更接近 ChemDraw 习惯
    try:
        frags = Chem.GetMolFrags(m, asMols=True, sanitizeFrags=False)
        if len(frags) > 1:
            m = max(frags, key=lambda x: x.GetNumHeavyAtoms())
    except Exception:  # noqa: BLE001
        pass
    try:
        highlight = None
        if highlight_smarts:
            q = Chem.MolFromSmarts(highlight_smarts)
            if q is not None:
                hits = m.GetSubstructMatches(q)
                if hits:
                    atoms = set()
                    bonds = set()
                    for match in hits:
                        atoms.update(match)
                        for b in m.GetBonds():
                            if b.GetBeginAtomIdx() in atoms and b.GetEndAtomIdx() in atoms:
                                bonds.add(b.GetIdx())
                    highlight = (sorted(atoms), sorted(bonds))
        # flexiCanvas（-1,-1）：ACS1996 模式按键长固定绘制，不会缩得很小
        drawer = rdMolDraw2D.MolDraw2DSVG(-1, -1)
        opts = drawer.drawOptions()
        opts.legendFontSize = 12
        drew = False
        # ACS 1996 风格（ChemDraw 常用），失败则退回默认风格
        try:
            if highlight:
                rdMolDraw2D.DrawMoleculeACS1996(
                    drawer, m, legend=(legend or "")[:60],
                    highlightAtoms=highlight[0], highlightBonds=highlight[1])
            else:
                rdMolDraw2D.DrawMoleculeACS1996(drawer, m,
                                                legend=(legend or "")[:60])
            drew = True
        except Exception:  # noqa: BLE001
            drew = False
        if not drew:
            if highlight:
                drawer.DrawMolecule(m, highlightAtoms=highlight[0],
                                    highlightBonds=highlight[1])
            else:
                drawer.DrawMolecule(m)
            if legend:
                opts.legend = legend[:60]
        drawer.FinishDrawing()
        svg = drawer.GetDrawingText()
        svg = svg[svg.find("<svg"):] if "<svg" in svg else None
        if not svg:
            return None
        # 没有显式宽高时补上，保证卡片里能自适应放大
        head_end = svg.find(">")
        head = svg[:head_end]
        if "width=" not in head:
            w_px, h_px = int(drawer.Width()), int(drawer.Height())
            svg = (svg[:5] + f" width='{w_px}px' height='{h_px}px'"
                   f" viewBox='0 0 {w_px} {h_px}'" + svg[5:])
        return svg
    except Exception:  # noqa: BLE001
        return None


def structure_card(smiles: str, title: str = "", subtitle: str = "",
                   highlight_smarts: Optional[str] = None,
                   width: int = 300, height: int = 210) -> str:
    """一张结构卡片（SVG + 标题 + 副标题）。"""
    svg = mol_svg(smiles, width, height, highlight_smarts)
    body = svg if svg else '<div class="str-miss">结构无法渲染</div>'
    return (f'<div class="str-card"><div class="str-svg">{body}</div>'
            f'<div class="str-t">{title}</div>'
            f'<div class="str-s">{subtitle}</div></div>')


def structure_grid(items: Sequence[dict], cols: int = 4,
                   width: int = 300, height: int = 210) -> str:
    """items: [{smiles, title, subtitle, highlight}]"""
    if not items:
        return '<div class="note">没有可展示的结构。</div>'
    cards = "".join(
        structure_card(it.get("smiles", ""), it.get("title", ""),
                       it.get("subtitle", ""), it.get("highlight"),
                       width, height)
        for it in items)
    return f'<div class="str-grid" style="grid-template-columns:repeat({cols},1fr)">{cards}</div>'


# ---------------------------------------------------------------- 3D


@lru_cache(maxsize=4096)
def _mol3d_cached(smiles: str, max_iters: int) -> str:
    """实际计算，结果缓存（同一 SMILES 只算一次）。失败返回空串。"""
    m = _mol(smiles)
    if m is None:
        return ""
    try:
        mh = Chem.AddHs(m)
        params = AllChem.ETKDGv3()
        params.randomSeed = 0xF00D
        if AllChem.EmbedMolecule(mh, params) != 0:
            return ""
        try:
            AllChem.MMFFOptimizeMolecule(mh, maxIters=max_iters)
        except Exception:  # noqa: BLE001
            pass
        return Chem.MolToMolBlock(mh)
    except Exception:  # noqa: BLE001
        return ""


def mol3d_block(smiles: str, max_iters: int = 400) -> Optional[str]:
    """生成 3D 构象的 molblock（失败返回 None）。带缓存。"""
    if not RDKIT_OK or not smiles or not isinstance(smiles, str):
        return None
    out = _mol3d_cached(smiles, int(max_iters))
    return out or None


def sdf_of(items: Sequence[dict]) -> str:
    """把一组化合物拼成一个 SDF 文本（属性写入 title 行后）。"""
    blocks = []
    for it in items:
        mb = mol3d_block(it.get("smiles", ""))
        if not mb:
            continue
        lines = mb.splitlines()
        if len(lines) > 3:
            lines[0] = str(it.get("title", ""))[:60]
            lines = lines[:4] + [f"> <inhibition_pct>"] + \
                    [str(it.get("subtitle", ""))[:40]] + [""] + lines[4:]
        blocks.append("\n".join(lines))
    return "".join(b + "$$$$\n" for b in blocks)


def viewer3d_html(items: Sequence[dict], div_id: str = "v3d",
                  height: int = 420) -> str:
    """3Dmol.js 轮播查看器：下拉选分子，可旋转/缩放。"""
    if not has_3dmol() or not RDKIT_OK:
        return ('<div class="warnbox">未内置 3Dmol.js 或缺少 rdkit，'
                '暂不能交互查看 3D 结构（可在下方下载 SDF 用 PyMOL 打开）。</div>')
    data = []
    for i, it in enumerate(items):
        mb = mol3d_block(it.get("smiles", ""))
        if not mb:
            continue
        data.append({"i": len(data), "name": str(it.get("title", "")),
                     "sub": str(it.get("subtitle", "")), "mol": mb})
    if not data:
        return '<div class="warnbox">没有可生成 3D 构象的分子。</div>'
    opts = "".join(f'<option value="{d["i"]}">{_esc(d["name"])}</option>' for d in data)
    # 注意：3Dmol 的渲染画布是 position:absolute;top:0;left:0，
    # 容器必须显式 position:relative，否则画布会对着整个页面定位（跑到报告最顶端）。
    return f"""
<div class="card">
  <h3 style="margin:0 0 8px;font-size:14px">3D 结构（{len(data)} 个，可旋转）</h3>
  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
    <select class="sel" id="{div_id}_sel" style="margin-bottom:0;min-width:260px">{opts}</select>
    <select class="sel" id="{div_id}_style" style="margin-bottom:0;min-width:120px">
      <option value="stick">球棍模型</option>
      <option value="sphere">空间填充</option>
      <option value="line">线框</option>
    </select>
    <label style="font-size:13px;color:#374151;display:flex;align-items:center;gap:4px">
      <input type="checkbox" id="{div_id}_spin"> 自动旋转
    </label>
  </div>
  <div class="note" id="{div_id}_sub"></div>
  <div id="{div_id}_view" style="position:relative;height:{height}px;width:100%;
       overflow:hidden;background:#fafbfc;border:1px solid #e3e6ea;border-radius:8px"></div>
  <div class="note">鼠标左键拖动旋转，滚轮缩放。构象由 ETKDG 生成 + MMFF 优化，仅为示意构象。</div>
</div>
<script>
(function(){{
  const DATA = {_json(data)};
  const DIV = '{div_id}_view';
  let viewer = null, cur = 0;
  const STYLES = {{
    stick:  {{stick:{{radius:0.14}}, sphere:{{scale:0.28}}}},
    sphere: {{sphere:{{scale:1.0}}}},
    line:   {{line:{{linewidth:1.6}}}}
  }};
  function styleSpec(){{
    return STYLES[document.getElementById('{div_id}_style').value] || STYLES.stick;
  }}
  function ensureViewer(){{
    if(viewer) return viewer;
    const el = document.getElementById(DIV);
    if(!el || !window.$3Dmol) return null;
    // 容器不可见（在隐藏标签页里）时先不建，否则画布尺寸为 0
    if(el.offsetWidth === 0 || el.offsetHeight === 0) return null;
    viewer = $3Dmol.createViewer(el, {{backgroundColor:'white'}});
    return viewer;
  }}
  function show(i){{
    cur = i;
    const d = DATA[i];
    const sub = document.getElementById('{div_id}_sub');
    if(sub) sub.innerHTML = d.sub;
    if(!ensureViewer()) return;
    viewer.clear();
    viewer.addModel(d.mol, 'mol');
    viewer.setStyle({{}}, styleSpec());
    viewer.zoomTo();
    applySpin();
    viewer.render();
  }}
  function applySpin(){{
    if(!viewer) return;
    const on = document.getElementById('{div_id}_spin').checked;
    if(on) viewer.spin('y', 0.6); else viewer.spin(false);
  }}
  function resize(){{
    if(!viewer) {{ show(cur); return; }}
    const el = document.getElementById(DIV);
    if(el && el.offsetWidth > 0) {{ viewer.resize(); viewer.render(); }}
  }}
  document.getElementById('{div_id}_sel').onchange = e => show(parseInt(e.target.value,10));
  document.getElementById('{div_id}_style').onchange = () => show(cur);
  document.getElementById('{div_id}_spin').onchange = applySpin;
  // 注册到全局，切换标签页 / 窗口变化时重算画布
  window.__v3dResizers = window.__v3dResizers || [];
  window.__v3dResizers.push(resize);
  window.addEventListener('resize', resize);
  if(window.ResizeObserver){{
    new ResizeObserver(() => {{ if(viewer) resize(); }}).observe(document.getElementById(DIV));
  }}
  (function boot(){{
    if(ensureViewer()) {{ show(0); }}
    else {{ setTimeout(boot, 150); }}
  }})();
}})();
</script>"""


def _json(x) -> str:
    import json
    return json.dumps(x, ensure_ascii=False)


def _esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


STR_CSS = """
.str-grid{display:grid;gap:10px;margin-top:8px}
.str-card{background:#fff;border:1px solid #e3e6ea;border-radius:8px;padding:8px;text-align:center}
.str-svg{min-height:150px;display:flex;align-items:center;justify-content:center}
.str-svg svg{max-width:100%;height:auto}
.str-t{font-size:12px;font-weight:600;margin-top:4px;word-break:break-all}
.str-s{font-size:11px;color:#6b7280;word-break:break-all}
.str-miss{font-size:12px;color:#9ca3af}
"""
