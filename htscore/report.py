# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""HTML 报告生成（Plotly 交互图 + 自包含静态页）。"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import plotly
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

PLOTLY_JS = "plotly.min.js"
H2C_JS = "html2canvas.min.js"
PPTX_JS = "pptxgen.bundle.js"
APP_VERSION = "v5"
ASSET_DIR = "_assets"

GOOD = "#2e7d32"
WARN = "#ef6c00"
BAD = "#c62828"
BLUE = "#1565c0"


# ---------------------------------------------------------------- 资源


def plotly_js_text() -> str:
    """返回 plotly.min.js 的文本（用于生成自包含单文件报告）。"""
    try:
        src = os.path.join(os.path.dirname(plotly.__file__), "package_data", PLOTLY_JS)
        if os.path.exists(src):
            with open(src, "r", encoding="utf-8") as fh:
                return fh.read()
    except Exception:  # noqa: BLE001
        pass
    return ""


def _vendor_file(name: str) -> str:
    """在源码树 / 冻结包（_MEIPASS）里找 htscore/_vendor 下的资源。"""
    cands = []
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        cands.append(os.path.join(here, "_vendor", name))
        cands.append(os.path.join(os.path.dirname(here), "htscore", "_vendor", name))
    except Exception:  # noqa: BLE001
        pass
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cands.append(os.path.join(base, "htscore", "_vendor", name))
        cands.append(os.path.join(base, "_vendor", name))
    for c in cands:
        try:
            if os.path.exists(c) and os.path.getsize(c) > 0:
                return c
        except OSError:
            continue
    return ""


def ensure_pptx_js(outdir: str) -> str:
    """把 PptxGenJS 离线库放到输出目录（导出 PPT 用）。"""
    src = _vendor_file(PPTX_JS)
    if not src:
        return ""
    asset = os.path.join(outdir, ASSET_DIR)
    os.makedirs(asset, exist_ok=True)
    dst = os.path.join(asset, PPTX_JS)
    try:
        if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
            with open(src, "rb") as fh:
                data = fh.read()
            with open(dst, "wb") as fh:
                fh.write(data)
    except OSError:
        return ""
    return f"{ASSET_DIR}/{PPTX_JS}"


def ensure_html2canvas(outdir: str) -> str:
    """把 html2canvas.min.js 放到输出目录（离线渲染网页为图片再拼 PDF）。"""
    src = _vendor_file(H2C_JS)
    if not src:
        return ""
    asset = os.path.join(outdir, ASSET_DIR)
    os.makedirs(asset, exist_ok=True)
    dst = os.path.join(asset, H2C_JS)
    try:
        if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
            with open(src, "rb") as fh:
                data = fh.read()
            with open(dst, "wb") as fh:
                fh.write(data)
    except OSError:
        return ""
    return f"{ASSET_DIR}/{H2C_JS}"


def ensure_plotly_js(outdir: str) -> str:
    """把 plotly.min.js 写一份到输出目录，返回相对引用路径。"""
    asset = os.path.join(outdir, ASSET_DIR)
    os.makedirs(asset, exist_ok=True)
    dst = os.path.join(asset, PLOTLY_JS)
    if not os.path.exists(dst) or os.path.getsize(dst) == 0:
        js = plotly_js_text()
        with open(dst, "w", encoding="utf-8") as fh:
            fh.write(js)
    return f"{ASSET_DIR}/{PLOTLY_JS}"


def _fig_range(fig: go.Figure, axis: str = "y"):
    """取图里已有的坐标范围（若无则 None）。"""
    ax = getattr(fig.layout, axis + "axis", None)
    rng = getattr(ax, "range", None) if ax is not None else None
    if rng and len(rng) == 2 and all(isinstance(v, (int, float)) for v in rng):
        return (float(rng[0]), float(rng[1]))
    return None


def controls_bar(fig: go.Figure, div_id: str, kind: str = "auto") -> str:
    """给一张图配一条「调图控件」：y 范围 / 阈值线 / 点样式 / 重置 / 存 PNG。

    纯前端（Plotly.relayout / Plotly.restyle），不需要重跑分析。
    """
    types = {getattr(t, "type", "") for t in fig.data}
    is_scatter = bool(types & {"scattergl", "scatter"})
    is_heat = bool(types) and types <= {"heatmap"}
    if kind == "auto":
        kind = "scatter" if is_scatter else ("none" if is_heat else "generic")

    bits = [f'<div class="hts-ctl" data-plot="{div_id}">']
    # 水平参考线（散点/柱状等有阈值线的图）
    lines = []
    if is_scatter:
        shapes = list(fig.layout.shapes or [])
        for sh in shapes:
            y0 = getattr(sh, "y0", None)
            if y0 is None:
                continue
            ann = getattr(sh, "annotation", None)
            txt = getattr(ann, "text", "") if ann is not None else ""
            lines.append((float(y0), txt or ""))
        # 最后一条通常是 y=0 参考线，不当作阈值
        if lines and abs(lines[-1][0]) < 1e-9:
            lines = lines[:-1]
    if lines:
        for i, (y0, txt) in enumerate(lines[:2], start=1):
            label = txt.split()[0] if txt else ("线" + str(i))
            bits.append(
                f'<span class="hts-lb">{_esc(label)}</span>'
                f'<input class="hts-num" data-role="line{i}" value="{y0:g}" step="any">'
                f'<button class="hts-b" data-act="line{i}">改线{i}</button>')

    if kind != "none":
        rng = _fig_range(fig, "y")
        lo = f'{rng[0]:g}' if rng else ""
        hi = f'{rng[1]:g}' if rng else ""
        bits.append('<span class="hts-sep"></span><span class="hts-lb">y 范围</span>'
                    f'<input class="hts-num" data-role="ymin" value="{lo}" placeholder="min">'
                    f'<span class="hts-lb">~</span>'
                    f'<input class="hts-num" data-role="ymax" value="{hi}" placeholder="max">'
                    '<button class="hts-b" data-act="apply">应用</button>')

    if kind == "scatter":
        rngx = _fig_range(fig, "x")
        xlo = f'{rngx[0]:g}' if rngx else ""
        xhi = f'{rngx[1]:g}' if rngx else ""
        bits.append('<span class="hts-sep"></span><span class="hts-lb">x 范围</span>'
                    f'<input class="hts-num" data-role="xmin" value="{xlo}" placeholder="min">'
                    '<span class="hts-lb">~</span>'
                    f'<input class="hts-num" data-role="xmax" value="{xhi}" placeholder="max">'
                    '<button class="hts-b" data-act="xrange">应用</button>')
        bits.append('<span class="hts-sep"></span><span class="hts-lb">点大小</span>'
                    '<input class="hts-num" data-role="size" value="3.2" step="0.5" '
                    'style="width:52px"><button class="hts-b" data-act="size">应用</button>')
        bits.append('<span class="hts-lb">透明度</span>'
                    '<input class="hts-num" data-role="opacity" value="0.55" step="0.05" '
                    'min="0.1" max="1" style="width:52px">'
                    '<button class="hts-b" data-act="opacity">应用</button>')
        if len(fig.data) > 1:
            bits.append('<label class="hts-chk"><input type="checkbox" data-role="clip" '
                        'checked> 显示压边点</label>')

    bits.append('<span class="hts-sep"></span>'
                '<button class="hts-b" data-act="auto">自动范围</button>'
                '<button class="hts-b" data-act="png">存 PNG</button>'
                '<span class="hts-tip">滚轮缩放 · 拖动平移 · 双击复位</span></div>')
    return "".join(bits)


def _fig_html(fig: go.Figure, div_id: str, include_js: bool = False,
              js_path: Optional[str] = None, controls: str = "auto") -> str:
    """图 + 调图控件条。controls: auto | generic | scatter | none"""
    html = fig.to_html(full_html=False, include_plotlyjs=include_js,
                       div_id=div_id, config={"responsive": True,
                                              "displaylogo": False,
                                              "modeBarButtonsToRemove": ["lasso2d", "select2d"]})
    if controls and controls != "none":
        html += controls_bar(fig, div_id, kind=controls)
    return html


# ---------------------------------------------------------------- 通用图


# 与客户端预览一致的色阶：低=蓝，中=近白，高=红
CLIENT_HEAT_SCALE = [[0.00, "#1F4E8C"], [0.50, "#F5F6F8"], [1.00, "#C0392B"]]


def heatmap_fig(matrix: pd.DataFrame, title: str, zmid: float = 0.0,
                colorscale=None, zmin=None, zmax=None,
                unit: str = "") -> go.Figure:
    """板热图：客户端预览同款（蓝-白-红、以中位数为中心、带网格缝）。"""
    m = matrix.copy()
    rows = list(m.index)
    vals = m.to_numpy(dtype="float")
    finite = vals[np.isfinite(vals)]
    if zmid is None:
        zmid = float(np.median(finite)) if finite.size else 0.0
    if zmin is None or zmax is None:
        if finite.size:
            lo, hi = np.percentile(finite, [1, 99])
            span = max(abs(float(hi) - zmid), abs(zmid - float(lo)))
            span = span if span > 0 else 1.0
        else:
            span = 1.0
        zmin, zmax = zmid - span, zmid + span
    scale = colorscale if isinstance(colorscale, (list, tuple)) else CLIENT_HEAT_SCALE

    fig = go.Figure(go.Heatmap(
        z=vals,
        x=[str(c) for c in m.columns],
        y=rows,
        colorscale=scale,
        zmid=zmid, zmin=zmin, zmax=zmax,
        xgap=1.2, ygap=1.2,
        hoverongaps=False,
        hovertemplate=("孔 %{y}%{x}<br>" + title + " %{z:.3g}" + unit
                       + "<extra></extra>"),
        colorbar=dict(thickness=10, len=0.78, outlinewidth=0, x=1.01,
                      tickfont=dict(size=8), tickformat="~s"),
    ))
    fig.update_layout(
        title=dict(text=title, x=0.012, font=dict(size=15), y=0.97),
        margin=dict(l=48, r=10, t=44, b=26),
        height=430,
        yaxis=dict(autorange="reversed", tickfont=dict(size=9),
                   showgrid=False, zeroline=False, ticks="",
                   showline=False, fixedrange=True),
        xaxis=dict(tickfont=dict(size=8), dtick=1, showgrid=False,
                   zeroline=False, ticks="", showline=False, fixedrange=True),
        plot_bgcolor="white", paper_bgcolor="white",
        template="plotly_white",
    )
    return fig


def bar_fig(x, y, title: str, ytitle: str, hline: Optional[float] = None,

            hlabel: str = "", colors: Optional[List[str]] = None,

            height: int = 380) -> go.Figure:

    fig = go.Figure(go.Bar(x=list(x), y=list(y),

                           marker=dict(color=colors or BLUE),

                           hovertemplate="%{x}<br>%{y:.3f}<extra></extra>"))

    if hline is not None:

        fig.add_hline(y=hline, line=dict(color=BAD, dash="dash", width=1.4),

                      annotation_text=hlabel, annotation_position="top left")

    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=15)),

                      yaxis_title=ytitle, height=height,

                      margin=dict(l=55, r=20, t=42, b=90),

                      xaxis=dict(tickangle=-70, tickfont=dict(size=8)),

                      template="plotly_white")

    return fig





def box_fig(df: pd.DataFrame, value_col: str, order: List[str],

            title: str, ytitle: str, height: int = 430) -> go.Figure:

    fig = go.Figure()

    for p in order:

        g = df.loc[df["plate_id"] == p, value_col].dropna()

        if not len(g):

            continue

        fig.add_trace(go.Box(y=g, name=str(p), boxmean="sd",

                             marker=dict(size=2, opacity=0.35),

                             line=dict(width=1)))

    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=15)),

                      yaxis_title=ytitle, height=height, showlegend=False,

                      margin=dict(l=55, r=20, t=42, b=90),

                      xaxis=dict(tickangle=-70, tickfont=dict(size=8)),

                      template="plotly_white")

    return fig





def hist_fig(values, title: str, xtitle: str, vlines=None, height: int = 380) -> go.Figure:

    fig = go.Figure(go.Histogram(x=list(values), nbinsx=60,

                                 marker=dict(color=BLUE, line=dict(width=0.3, color="#fff")),

                                 hovertemplate="%{x}<br>%{y} 个<extra></extra>"))

    for v in (vlines or []):

        fig.add_vline(x=v.get("x"), line=dict(color=v.get("color", BAD),

                                              dash="dash", width=1.4),

                      annotation_text=v.get("label", ""))

    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=15)),

                      xaxis_title=xtitle, yaxis_title="孔数", height=height,

                      margin=dict(l=55, r=20, t=42, b=45), template="plotly_white")

    return fig





def scatter_fig(df: pd.DataFrame, x: str, y: str, color_col: str,

                title: str, height: int = 430,

                hover_cols: Optional[List[str]] = None) -> go.Figure:

    fig = go.Figure()

    palette = {"Hit": BAD, "Sample": "#90a4ae", "Positive": GOOD, "Negative": BLUE,

               "Reference": "#ab47bc", "Blank": "#eceff1"}

    for key, g in df.groupby(color_col):

        text = None

        if hover_cols:

            sub = g[hover_cols].copy()

            for c in hover_cols:

                sub[c] = sub[c].astype(object).where(sub[c].notna(), "")

            text = sub.astype(str).apply(lambda r: "<br>".join(r.values), axis=1)

        fig.add_trace(go.Scattergl(

            x=g[x], y=g[y], mode="markers", name=str(key),

            marker=dict(color=palette.get(str(key), "#607d8b"), size=6,

                        line=dict(width=0.3, color="#fff")),

            text=text, hovertemplate="%{text}<extra>" + str(key) + "</extra>"))

    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=15)),

                      xaxis_title=x, yaxis_title=y, height=height,

                      margin=dict(l=55, r=20, t=42, b=60),

                      template="plotly_white",

                      legend=dict(orientation="h", y=1.08, x=1, xanchor="right"))

    return fig





def _short_pid(pid) -> str:

    """板 id 简写：'lum 384_5040_Plate1' -> 'Plate1'（取末尾编号段）。"""

    s = str(pid)

    for sep in ("_", " ", "-"):

        if sep in s:

            tail = s.split(sep)[-1]

            if tail:

                return tail

    return s





def _robust_range(y: np.ndarray, is_pct: bool,

                  hlines: Optional[List[dict]] = None) -> tuple:

    """给出既能看主云、又不被极端值压扁的 y 轴范围。"""

    y = np.asarray(y, dtype=float)

    y = y[np.isfinite(y)]

    if not y.size:

        return (-100.0, 200.0) if is_pct else (-4.0, 4.0)

    lo = float(np.nanpercentile(y, 0.5))

    hi = float(np.nanpercentile(y, 99.5))

    if is_pct:

        lo, hi = max(lo, -150.0), min(hi, 300.0)

        lo = min(lo, -50.0)

        hi = max(hi, 150.0)

    else:

        lo, hi = max(lo, -20.0), min(hi, 20.0)

        lo = min(lo, -4.0)

        hi = max(hi, 4.0)

    # 保证阈值线在可视范围内

    for h in (hlines or []):

        v = float(h.get("y"))

        lo = min(lo, v * 1.25 if v > 0 else v - 1.0)

        hi = max(hi, v * 1.25 if v > 0 else v + 1.0)

    pad = (hi - lo) * 0.06

    return (lo - pad, hi + pad)





def allwells_scatter_fig(df: pd.DataFrame, effect_col: str, effect_title: str,

                         plate_order: Optional[List[str]] = None,

                         hlines: Optional[List[dict]] = None,

                         height: int = 470,

                         label_map: Optional[dict] = None,

                         clamp: bool = True,

                         compact: bool = False) -> go.Figure:

    """所有化合物孔（Sample）一张图的散点：x = 化合物序号，y = 指定指标，颜色区分板。



    plate_order : 排列顺序（建议按化合物库板号的数字顺序）

    label_map   : {plate_id: colorbar 上显示的短名}（建议显示库板号）

    hlines      : [{"y": 数值, "label": "文字", "color": "#c62828"}, ...] 阈值线

    clamp       : 超出显示范围的极端点压到边界单独画（三角形），避免主云被压扁

    compact     : True 时省略逐点 tag（体积小，悬停只显示序号与数值），

                  用于同一页里并排多个指标视图时

    """

    order = list(plate_order or pd.unique(df["plate_id"]))

    label_map = label_map or {}

    d = df[df["status"] == "Sample"].copy() if "status" in df.columns else df.copy()

    d = d[d[effect_col].notna()] if effect_col in d.columns else d.iloc[0:0]

    if not len(d):

        return go.Figure()



    pos = {str(p): i for i, p in enumerate(order)}

    d["_pi"] = d["plate_id"].astype(str).map(pos).fillna(0).astype(int)

    sort_cols = [c for c in ("_pi", "row", "col") if c in d.columns]

    d = d.sort_values(sort_cols, kind="stable").reset_index(drop=True)

    d["_idx"] = np.arange(1, len(d) + 1)

    d["_y"] = pd.to_numeric(d[effect_col], errors="coerce")

    d["_lib"] = d["plate_id"].astype(str).map(

        lambda x: label_map.get(x, _short_pid(x)))

    d = d[d["_y"].notna()]



    is_pct = "%" in effect_title

    y_lo, y_hi = (_robust_range(d["_y"].to_numpy(), is_pct, hlines) if clamp

                  else (None, None))

    if clamp:

        out = (d["_y"] < y_lo) | (d["_y"] > y_hi)

        d_in = d[~out].copy()

        d_out = d[out].copy()

        d_out["_y_true"] = d_out["_y"]

        d_out["_y"] = d_out["_y"].clip(y_lo, y_hi)

    else:

        d_in, d_out = d, d.iloc[0:0]



    hover = ["plate_id", "_lib", "well"]

    for c in ("z_score", "value", "inhibition_pct", "activity_pct"):

        if c in d.columns and c != effect_col:

            hover.append(c)

    i_true = len(hover)



    def _custom(sub, extra=None):

        if compact:

            return None

        cols = [sub[c].astype(object).to_numpy() for c in hover]

        if extra:

            cols.append(sub[extra].to_numpy())

        return np.stack(cols, axis=-1)



    if compact:

        ht_in = "孔 %{x}<br>" + effect_title + " %{y:.2f}<extra></extra>"

        ht_out = "超出显示范围<br>孔 %{x}<br>" + effect_title + " 已压到边界<extra></extra>"

    else:

        ht_in = ("板 %{customdata[0]}（库板 %{customdata[1]}）<br>孔 %{customdata[2]}<br>"

                 + effect_title + " %{y:.2f}<extra></extra>")

        ht_out = ("超出显示范围：板 %{customdata[0]}（库板 %{customdata[1]}）<br>"

                  "孔 %{customdata[2]}<br>" + effect_title

                  + " 真值 %{customdata[" + str(i_true) + "]:.1f}<extra></extra>")



    n_plates = max(1, len(order))

    step = max(1, n_plates // 8)

    tick_idx = list(range(0, n_plates, step))

    tick_txt = [label_map.get(str(order[i]), _short_pid(order[i])) for i in tick_idx]



    fig = go.Figure()

    fig.add_trace(go.Scattergl(

        x=d_in["_idx"], y=d_in["_y"], mode="markers", name="化合物孔",

        marker=dict(size=3.2, opacity=0.55, color=d_in["_pi"], colorscale="Turbo",

                    line=dict(width=0), showscale=True,

                    colorbar=dict(title="库板", thickness=10, len=0.78, x=1.01,

                                  tickvals=tick_idx, ticktext=tick_txt,

                                  tickfont=dict(size=8))),

        customdata=_custom(d_in), hovertemplate=ht_in))

    if len(d_out):

        fig.add_trace(go.Scattergl(

            x=d_out["_idx"], y=d_out["_y"], mode="markers", name="超出显示范围",

            marker=dict(size=5.5, opacity=0.9, color="#7e57c2",

                        symbol=np.where(d_out["_y_true"] >= (y_hi if y_hi is not None else 0),

                                        "triangle-up", "triangle-down")),

            customdata=_custom(d_out, "_y_true"), hovertemplate=ht_out))



    for h in (hlines or []):

        fig.add_hline(y=h.get("y"), line=dict(color=h.get("color", BAD),

                                              dash=h.get("dash", "dash"), width=1.2),

                      annotation_text=h.get("label", ""),

                      annotation_position=h.get("pos", "top left"),

                      annotation_font=dict(size=10))

    fig.add_hline(y=0, line=dict(color="#b0bec5", width=0.8))



    if len(d_out):

        fig.add_annotation(x=0, y=1.0, xref="paper", yref="paper", yanchor="bottom",

                           xanchor="left", showarrow=False, font=dict(size=10, color="#7e57c2"),

                           text=f"▲▼ 另有 {len(d_out):,} 个孔超出显示范围"

                                f"（{y_lo:.0f} ~ {y_hi:.0f}），已压到边界，悬停可看真值")



    fig.update_layout(

        title=dict(text=f"全部化合物孔：{effect_title}"

                        "（颜色=化合物库板号，x=化合物序号）",

                   x=0.01, font=dict(size=15)),

        xaxis_title="化合物序号（按化合物库板号从小到大）", yaxis_title=effect_title,

        height=height, margin=dict(l=60, r=20, t=42, b=55), template="plotly_white",

        showlegend=False)

    if clamp:

        fig.update_yaxes(range=[y_lo, y_hi])

    return fig





def enrich_bar_fig(df: pd.DataFrame, title: str, top: int = 20,
                   height: int = 520) -> go.Figure:
    d = df.head(top).iloc[::-1]
    fig = go.Figure(go.Bar(
        x=d["enrichment"], y=d["fragment"], orientation="h",
        marker=dict(color=d["enrichment"], colorscale="Viridis",
                    colorbar=dict(thickness=12, title="富集")),
        customdata=np.stack([d["hit_count"], d["bg_count"],
                             d["hit_rate_pct"], d["bg_rate_pct"]], axis=-1),
        hovertemplate=("片段 %{y}<br>富集倍数 %{x:.2f}<br>"
                       "命中 %{customdata[0]} / 背景 %{customdata[1]}"
                       "<br>命中占比 %{customdata[2]}% / 背景 %{customdata[3]}%"
                       "<extra></extra>")))
    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=15)),
                      xaxis_title="富集倍数（命中占比 / 背景占比）",
                      height=height, margin=dict(l=330, r=25, t=42, b=45),
                      yaxis=dict(tickfont=dict(size=9)), template="plotly_white")
    return fig


def sweep_fig(df: pd.DataFrame, title: str, xtitle: str) -> go.Figure:
    fig = go.Figure(go.Scatter(x=df["threshold"], y=df["n_hits"],
                               mode="lines+markers", line=dict(color=BLUE)))
    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=15)),
                      xaxis_title=xtitle, yaxis_title="命中数", height=360,
                      margin=dict(l=55, r=20, t=42, b=45), template="plotly_white")
    return fig


# ---------------------------------------------------------------- 表格


def sortable_table(df: pd.DataFrame, table_id: str, max_rows: int = 2000) -> str:
    # 双向模式下 effect 列可能与其他 z 列同名，重复列会让 r[c] 变成 Series，先去掉重复列
    if df.columns.duplicated().any():
        df = df.loc[:, ~df.columns.duplicated()]
    d = df.head(max_rows)
    cols = list(d.columns)
    head = "".join(f"<th>{c}</th>" for c in cols)
    body_rows = []
    for _, r in d.iterrows():
        tds = []
        for c in cols:
            v = r[c]
            if isinstance(v, float):
                s = "" if pd.isna(v) else f"{v:.3f}"
            else:
                s = "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v)
            tds.append(f"<td>{_esc(s)}</td>")
        body_rows.append("<tr>" + "".join(tds) + "</tr>")
    return f"""
<div class="tbl-wrap">
  <input class="tbl-search" oninput="filterTable('{table_id}', this.value)" placeholder="过滤…">
  <table id="{table_id}" class="tbl"><thead><tr>{head}</tr></thead><tbody>
  {''.join(body_rows)}
  </tbody></table>
</div>"""


def _esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def download_btn(content: str, filename: str, label: str,
                 mime: str = "text/plain") -> str:
    """内联 data-URI 下载按钮，file:// 下也能用，完全离线。"""
    b64 = base64.b64encode(content.encode("utf-8")).decode("ascii")
    return (f'<a class="dl" href="data:{mime};base64,{b64}" '
            f'download="{_esc(filename)}">{_esc(label)}</a>')


# ---------------------------------------------------------------- 页面骨架

CSS = """
:root{--bd:#e3e6ea;--mut:#6b7280;--bg:#f7f8fa}
*{box-sizing:border-box}
body{margin:0;font:14px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
     color:#1f2937;background:var(--bg)}
header{background:#fff;border-bottom:1px solid var(--bd);padding:18px 26px}
header h1{margin:0;font-size:20px}
header .sub{color:var(--mut);font-size:12px;margin-top:4px}
main{padding:18px 26px 60px}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--bd);margin-bottom:16px;flex-wrap:wrap}
.tab{padding:9px 16px;cursor:pointer;border:1px solid transparent;border-bottom:none;
     border-radius:6px 6px 0 0;color:var(--mut);font-size:13px;user-select:none}
.tab.on{background:#fff;border-color:var(--bd);color:#111;font-weight:600;
        margin-bottom:-1px;padding-bottom:10px}
.panel{display:none}.panel.on{display:block}
.card{background:#fff;border:1px solid var(--bd);border-radius:8px;padding:14px 16px;
      margin-bottom:16px}
.grid{display:grid;gap:16px}
.g2{grid-template-columns:repeat(auto-fit,minmax(430px,1fr))}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;
      margin-bottom:16px}
.kpi{background:#fff;border:1px solid var(--bd);border-radius:8px;padding:12px 14px}
.kpi .k{font-size:11px;color:var(--mut);letter-spacing:.3px}
.kpi .v{font-size:20px;font-weight:600;margin-top:2px}
.kpi.ok .v{color:#2e7d32}.kpi.warn .v{color:#ef6c00}.kpi.bad .v{color:#c62828}
.tbl-wrap{max-height:520px;overflow:auto;border:1px solid var(--bd);border-radius:8px;background:#fff}
table.tbl{border-collapse:collapse;width:100%;font-size:12px}
table.tbl th{position:sticky;top:0;background:#f1f3f5;padding:8px 10px;text-align:left;
             border-bottom:1px solid var(--bd);cursor:pointer;white-space:nowrap;z-index:2}
table.tbl td{padding:6px 10px;border-bottom:1px solid #f0f2f4;white-space:nowrap}
table.tbl tbody tr:hover{background:#f6f9ff}
.tbl-search{width:100%;padding:8px 10px;border:none;border-bottom:1px solid var(--bd);
            outline:none;font-size:13px}
select.sel{padding:7px 10px;border:1px solid var(--bd);border-radius:6px;background:#fff;
           font-size:13px;margin-bottom:10px;min-width:220px}
.warnbox{background:#fff8e1;border-left:3px solid #f9a825;padding:8px 12px;margin:8px 0;font-size:13px}
.badbox{background:#ffebee;border-left:3px solid #c62828;padding:8px 12px;margin:8px 0;font-size:13px}
.note{color:var(--mut);font-size:12px;margin-top:6px}
.dl{display:inline-block;background:#1565c0;color:#fff;border-radius:6px;padding:7px 14px;
    font-size:13px;text-decoration:none;margin:6px 8px 6px 0}
.dl:hover{background:#0d47a1}
.v3d-wrap{display:flex;gap:14px;align-items:flex-start;flex-wrap:wrap}
.v3d-wrap .v3d-main{flex:1 1 520px;min-width:320px}
/* 调图控件条 */
.hts-ctl{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:2px 0 10px;
  padding:6px 10px;background:#f7f9fc;border:1px solid var(--bd);border-radius:6px;
  font-size:12px;color:#374151}
.hts-lb{color:var(--mut);font-size:11px}
.hts-num{width:66px;padding:2px 6px;border:1px solid var(--bd);border-radius:4px;
  font-size:12px;font-family:Consolas,monospace}
.hts-b{padding:3px 9px;border:1px solid #c7d2fe;background:#eef2ff;color:#4338ca;
  border-radius:4px;font-size:12px;cursor:pointer}
.hts-b:hover{background:#e0e7ff}
.hts-sep{width:1px;height:16px;background:var(--bd);margin:0 4px}
.hts-chk{display:flex;align-items:center;gap:3px;color:var(--mut);font-size:11px}
.hts-tip{color:#9aa6b8;font-size:11px;margin-left:auto}
body.no-ctl .hts-ctl{display:none}
#ctl-toggle{position:fixed;right:16px;bottom:16px;z-index:99;background:#fff;
  border:1px solid var(--bd);border-radius:18px;padding:6px 12px;font-size:12px;
  cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.08)}
#ctl-toggle:hover{background:#eef2ff}
/* 多指标切换按钮（散点图：z-score / 抑制率 / 激活率 / 原始读数） */
.hts-figbar{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:2px 0 8px}
.hts-figbtn{padding:4px 12px;border:1px solid var(--bd);background:#fff;color:#374151;
  border-radius:14px;font-size:12px;cursor:pointer}
.hts-figbtn:hover{background:#f0f4ff}
.hts-figbtn.on{background:#4f46e5;border-color:#4f46e5;color:#fff}
/* 导出 PDF（打印视图） */
#pdf-btn{position:fixed;right:16px;bottom:58px;z-index:99;background:#4f46e5;border:none;
  color:#fff;border-radius:18px;padding:8px 16px;font-size:13px;cursor:pointer;
  box-shadow:0 2px 8px rgba(79,70,229,.35)}
#pdf-btn:hover{background:#4338ca}
#pdf-panel{display:none;position:fixed;inset:0;z-index:200;background:rgba(15,23,42,.45)}
#pdf-panel .box{position:absolute;left:50%;top:46%;transform:translate(-50%,-50%);
  width:min(760px,92vw);max-height:86vh;overflow:auto;background:#fff;border-radius:12px;
  padding:18px 20px;box-shadow:0 12px 40px rgba(0,0,0,.25);font-size:13px}
#pdf-panel h3{margin:0 0 4px;font-size:16px;color:#14508F}
#pdf-panel .sec{display:flex;flex-wrap:wrap;gap:6px 18px;margin:10px 0}
#pdf-panel .sec label{display:flex;align-items:center;gap:4px;font-size:13px}
#pdf-panel .row{display:flex;gap:10px;margin:8px 0}
#pdf-panel .row > div{flex:1}
#pdf-panel input[type=text],#pdf-panel textarea{width:100%;box-sizing:border-box;
  border:1px solid var(--bd);border-radius:6px;padding:6px 8px;font-size:13px;
  font-family:inherit}
#pdf-panel textarea{height:64px;resize:vertical}
#pdf-panel .btns{display:flex;gap:10px;justify-content:flex-end;margin-top:14px}
#pdf-panel .bb{padding:7px 14px;border-radius:6px;border:1px solid var(--bd);
  background:#fff;cursor:pointer;font-size:13px}
#pdf-panel .bb.pri{background:#4f46e5;border-color:#4f46e5;color:#fff}
#pdf-panel .bb[disabled]{opacity:.55;cursor:default}
#pdf-panel .tip{color:var(--mut);font-size:12px;margin-top:6px}
#print-sheet{display:none}
body.show-print{background:#fff}
body.show-print > header,body.show-print > main,body.show-print #ctl-toggle,
body.show-print #pdf-btn,body.show-print #pdf-panel{display:none}
body.show-print #print-sheet{display:block;padding:0 6mm;color:#111;
  max-width:860px;margin:0 auto;background:#fff}
#print-sheet h1{font-size:19px;margin:0 0 4px}
#print-sheet .pr-sub{font-size:13px;font-weight:600;color:#14508F;margin:0 0 8px}
#print-sheet .pr-sum{font-size:12px;line-height:1.6;white-space:pre-wrap;
  border-left:3px solid #c7d2fe;padding:6px 10px;background:#f8faff;margin:0 0 10px}
#print-sheet .pr-meta{font-size:11px;color:#6b7280;margin:0 0 14px}
#print-sheet .pr-sec{margin:0 0 18px}
#print-sheet .pr-sec > h2{font-size:14px;margin:0 0 8px;padding-bottom:4px;
  border-bottom:1px solid #dfe5ee;color:#14508F}
#print-sheet .pr-img{width:100%;height:auto;display:block}
#print-sheet .card{border:none;box-shadow:none;padding:0;margin:0 0 10px}
#print-sheet .hts-ctl,#print-sheet .hts-figbar{display:none}
#print-sheet .tbl-wrap{max-height:none;overflow:visible;border:none}
#print-sheet table.tbl{font-size:11px}
#print-sheet table.tbl th{position:static}
@media print{
  @page{size:A4 portrait;margin:11mm 10mm}
  body{background:#fff}
  .pr-sec{break-inside:auto}
  .pr-sec + .pr-sec{break-before:page}
  #print-sheet .pr-img{break-inside:avoid}
  #print-sheet table.tbl{font-size:10px}
  #print-sheet .tbl-wrap{max-height:none;overflow:visible;border:none}
}

/* 命中结构卡片 */
.str-grid{display:grid;gap:10px;margin-top:6px}
.str-card{border:1px solid var(--bd);border-radius:8px;background:#fff;
  padding:8px 10px;text-align:center;overflow:hidden}
.str-svg{display:flex;align-items:center;justify-content:center;min-height:120px}
.str-svg svg{width:100%;height:auto;max-height:200px}
.str-t{font-size:12px;font-weight:600;margin-top:4px;color:#111827;word-break:break-word}
.str-s{font-size:11px;color:var(--mut);margin-top:2px}
.str-miss{font-size:12px;color:#c62828;padding:24px 0}
"""

JS = r"""
function showTab(id,btn){
  document.querySelectorAll('.panel').forEach(p=>p.classList.remove('on'));
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('on'));
  document.getElementById(id).classList.add('on');
  btn.classList.add('on');
  window.dispatchEvent(new Event('resize'));
  // 3Dmol 不监听 window resize，且标签页隐藏时画布尺寸为 0，切换时需手动重算
  (window.__v3dResizers||[]).forEach(f=>{{ try{{f();}}catch(e){{}} }});
  if(window.__v3dResize){{ window.__v3dResize(); }}
}
function filterTable(id,q){
  q=q.toLowerCase();
  document.querySelectorAll('#'+id+' tbody tr').forEach(tr=>{
    tr.style.display = tr.innerText.toLowerCase().indexOf(q)>=0 ? '' : 'none';
  });
}
// ---------- 调图控件（纯前端改图：y/x 范围、阈值线、点样式、存 PNG）
function htsNum(bar, role){
  var el = bar.querySelector('[data-role="'+role+'"]');
  return el ? parseFloat(el.value) : NaN;
}
function htsRelayout(id, patch){
  if(window.Plotly){ try{ Plotly.relayout(id, patch); }catch(e){ console.warn(e); } }
}
function htsRestyle(id, patch, idx){
  if(!window.Plotly) return;
  try{ idx===undefined ? Plotly.restyle(id, patch) : Plotly.restyle(id, patch, idx); }
  catch(e){ console.warn(e); }
}
function htsWire(){
  document.querySelectorAll('.hts-ctl').forEach(function(bar){
    if(bar.dataset.wired) return;
    bar.dataset.wired = '1';
    var id = bar.dataset.plot;
    bar.querySelectorAll('button').forEach(function(btn){
      btn.onclick = function(){
        var act = btn.dataset.act;
        var p = document.getElementById(id);
        if(act === 'apply'){
          var lo = htsNum(bar,'ymin'), hi = htsNum(bar,'ymax');
          if(!isNaN(lo) && !isNaN(hi) && hi > lo){ htsRelayout(id, {'yaxis.range':[lo,hi]}); }
          else if(!isNaN(lo) && isNaN(hi)){ htsRelayout(id, {'yaxis.range':[lo,null]}); }
          else if(isNaN(lo) && !isNaN(hi)){ htsRelayout(id, {'yaxis.range':[null,hi]}); }
        } else if(act === 'xrange'){
          var x0 = htsNum(bar,'xmin'), x1 = htsNum(bar,'xmax');
          if(!isNaN(x0) && !isNaN(x1) && x1 > x0){ htsRelayout(id, {'xaxis.range':[x0,x1]}); }
        } else if(act === 'auto'){
          htsRelayout(id, {'yaxis.autorange':true, 'xaxis.autorange':true});
        } else if(act === 'png'){
          if(window.Plotly){
            Plotly.downloadImage(id, {format:'png', width:2000, height:1100,
                                      scale:2, filename:id});
          }
        } else if(act === 'size'){
          var s = htsNum(bar,'size');
          if(!isNaN(s)){ htsRestyle(id, {'marker.size': s}); }
        } else if(act === 'opacity'){
          var o = htsNum(bar,'opacity');
          if(!isNaN(o)){ htsRestyle(id, {'marker.opacity': o}); }
        } else if(act === 'line1' || act === 'line2'){
          var v = htsNum(bar, act);
          var idx = (act === 'line1') ? 0 : 1;
          if(isNaN(v) || !p || !p.layout) return;
          var shapes = (p.layout.shapes || []).map(function(sh){
            var o2 = {}; for(var k in sh){ o2[k] = sh[k]; } return o2;
          });
          if(idx < shapes.length){
            shapes[idx].y0 = v; shapes[idx].y1 = v;
            htsRelayout(id, {'shapes': shapes});
          }
        }
      };
    });
    var clip = bar.querySelector('[data-role="clip"]');
    if(clip){
      clip.onchange = function(){
        htsRestyle(id, {'visible': clip.checked ? [true,true] : [true,false]});
      };
    }
  });
}
if(document.readyState !== 'loading'){ htsWire(); }
else{ document.addEventListener('DOMContentLoaded', htsWire); }
window.addEventListener('load', htsWire);
function htsToggleCtl(btn){
  var off = document.body.classList.toggle('no-ctl');
  btn.textContent = off ? '显示调图控件' : '隐藏调图控件';
}
// 散点图多指标切换（z-score / 抑制率 / 激活率 / 原始读数）
function htsShowFig(group, idx){
  var panes = document.querySelectorAll('[data-figgroup="'+group+'"]');
  panes.forEach(function(el,i){ el.style.display = (i === idx) ? 'block' : 'none'; });
  document.querySelectorAll('[data-figbtn="'+group+'"]').forEach(function(b,i){
    b.classList.toggle('on', i === idx);
  });
  if(window.Plotly && panes[idx]){
    try{ Plotly.Plots.resize(panes[idx].querySelector('.js-plotly-plot') || panes[idx]); }
    catch(e){ console.warn(e); }
  }
  window.dispatchEvent(new Event('resize'));
}

// ================= 导出 PDF（按当前调整的图 + 勾选的模块）=================
var HTS_EN = {"QC 总览": "QC overview", "板间可比性": "Plate comparability",
  "命中汇总": "Hit summary", "命中聚类": "Hit clusters", "命中结构": "Hit structures",
  "化学空间 PCA": "Chemical space (PCA)", "孔位热图": "Well heatmap",
  "片段富集": "Fragment enrichment", "板报告": "Plate report", "质控": "QC"};
function htsEsc(s){
  return String(s == null ? '' : s).replace(/[&<>]/g, function(c){
    return {'&': '&amp;', '<': '&lt;', '>': '&gt;'}[c]; });
}
function htsTabs(){
  var out = [];
  document.querySelectorAll('.tab').forEach(function(t){
    var m = (t.getAttribute('onclick') || '').match(/'([^']+)'/);
    if(!m) return;
    var raw = t.textContent.replace('✓', '').trim();
    var label = /[\u4e00-\u9fff]/.test(raw)
      ? raw.replace(/\s+/g, '')
      : raw.replace(/\s+/g, ' ');
    out.push({label: label, id: m[1]});
  });
  return out;
}
function htsOpenPdf(){
  var tabs = htsTabs();
  var act = document.querySelector('.tab.on');
  var actId = act ? ((act.getAttribute('onclick') || '').match(/'([^']+)'/) || [])[1] : '';
  var defaultOn = {p_qc: 1, p_cmp: 1};
  if(actId){ defaultOn[actId] = 1; }
  var chk = tabs.map(function(t){
    var on = defaultOn[t.id] ? ' checked' : '';
    var zh = t.label, en = HTS_EN[zh];
    var text = (en && en !== zh) ? (zh + ' / ' + en) : zh;
    return '<label><input type="checkbox" value="' + t.id + '"' + on + '> '
           + htsEsc(text) + '</label>';
  }).join('');
  var panel = document.getElementById('pdf-panel');
  var noH2C = (typeof html2canvas !== 'function');
  var warn = noH2C
    ? '<div class="tip" style="color:#c62828;font-weight:600">'
      + '⚠ 当前报告缺少离线 PDF 组件（_assets/html2canvas.min.js），'
      + '无法生成真正的 PDF 文件。请用新版客户端重新生成报告，'
      + '或点「改用浏览器打印」。</div>'
    : '';
  panel.innerHTML =
    '<div class="box"><h3>导出 PDF（按你当前调好的图）</h3>'
    + '<div class="tip">勾选要放进 PDF 的模块；图按你刚才调好的范围/指标截图，表格按当前排序。</div>'
    + warn
    + '<div class="sec">' + chk + '</div>'
    + '<div class="row"><div><div class="tip">报告编号</div>'
    + '<input type="text" id="pdf-no" placeholder="自动生成"></div>'
    + '<div><div class="tip">项目代号</div>'
    + '<input type="text" id="pdf-proj" placeholder="自动取输出目录名"></div>'
    + '<div><div class="tip">Assay 代号</div>'
    + '<input type="text" id="pdf-assay" placeholder="自动"></div></div>'
    + '<div class="row"><label class="hts-chk" style="font-size:13px">'
    + '<input type="checkbox" id="pdf-md" checked> '
    + '同时导出 Markdown 摘要（.md，与摘要页同款，可再编辑）</label></div>'
    + '<div class="row"><label class="hts-chk" style="font-size:13px">'
    + '<input type="checkbox" id="pdf-ppt" checked> '
    + '同时导出 PPT 版报告（.pptx，封面 + 摘要 + 图表 + 表格）</label></div>'
    + '<div class="row"><div><div class="tip">命中数（人工复核后，可改）</div>'
    + '<input type="text" id="pdf-hits" placeholder="默认取统计命中数"></div>'
    + '<div><div class="tip">（命中率与拟复筛按此数重算；报告里会标注为「人工复核确认」）</div></div></div>'
    + '<div class="row"><div><div class="tip">标题（中文）</div>'
    + '<input type="text" id="pdf-t-cn" placeholder="如：HTS 初筛结果简报"></div>'
    + '<div><div class="tip">Title (English)</div>'
    + '<input type="text" id="pdf-t-en" placeholder="e.g. HTS primary screen — brief"></div></div>'
    + '<div class="row"><div><div class="tip">提要（中文，可多行）</div>'
    + '<textarea id="pdf-s-cn" placeholder="一句话结论 / 关键数字 / 后续计划"></textarea></div>'
    + '<div><div class="tip">Summary (English)</div>'
    + '<textarea id="pdf-s-en" placeholder="one-line conclusion / key numbers / next steps"></textarea></div></div>'
    + '<div class="btns"><button class="bb" onclick="htsClosePdf()">取消</button>'
    + '<button class="bb" onclick="htsPrintSheet(\'cn\')">下载 PDF（中文）</button>'
    + '<button class="bb pri" onclick="htsPrintSheet(\'en\')">下载 PDF（English）</button></div>'
    + '<div class="tip">生成后自动下载 PDF（自绘页面，不含浏览器页眉/页脚/网址）；'
    + '若浏览器拦截下载，请允许本站点下载。</div></div>';
  if(window.__HTS_BRIEF__){
    var b0 = window.__HTS_BRIEF__;
    var setv = function(id, v){ var el = document.getElementById(id); if(el && v){ el.value = v; } };
    setv('pdf-no', b0.report_no);
    setv('pdf-proj', b0.project);
    setv('pdf-assay', b0.assay);
    setv('pdf-hits', (b0.hits_calc !== undefined && b0.hits_calc !== null)
         ? String(b0.hits_calc) : (b0.hits !== undefined ? String(b0.hits) : ''));
  }
  panel.style.display = 'block';
}
function htsClosePdf(){
  var p = document.getElementById('pdf-panel');
  if(p){ p.style.display = 'none'; }
}
function htsSleep(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
async function htsWaitPlots(sel, timeout){
  // 图是异步渲染的：等选中的模块里 plotly 图都出现在 DOM 里再截图
  var t0 = Date.now();
  var limit = timeout || 9000;
  while(Date.now() - t0 < limit){
    var allOk = true;
    for(var i = 0; i < sel.length; i++){
      var p = document.getElementById(sel[i]);
      if(!p){ continue; }
      var expected = p.querySelectorAll('.plotly-graph-div').length;
      var ready = p.querySelectorAll('.js-plotly-plot').length;
      if(expected > 0 && ready < expected){ allOk = false; break; }
    }
    if(allOk){ return true; }
    await htsSleep(160);
  }
  return false;
}
// 打印页里凡是出现「命中数 / 命中率」的 KPI，都改成人工确认值并加标注
function htsMarkManualHits(sheet, lang){
  var b = window.__HTS_BRIEF__ || {};
  var isManual = (b.hits_manual !== undefined) ? !!b.hits_manual
             : (b.hits_calc !== undefined && b.hits_calc !== null
                && b.hits !== undefined && b.hits !== b.hits_calc);
  if(!isManual){ return; }
  var en = (lang === 'en');
  var tag = en ? ' (manual review)' : '（人工确认）';
  var noteText = en
    ? ('Hits: ' + htsFmtNum(b.hits) + ' manually confirmed, of '
       + htsFmtNum(b.hits_calc) + ' statistical hits. Hit count / hit rate shown here '
       + 'use the manually confirmed value.')
    : ('命中数：人工复核确认 ' + htsFmtNum(b.hits) + ' 项（统计命中 '
       + htsFmtNum(b.hits_calc) + ' 项）。图中 KPI 的命中数 / 命中率均按人工确认值显示。');
  var groups = sheet.querySelectorAll('.kpis');
  for(var gi = 0; gi < groups.length; gi++){
    var group = groups[gi], patched = false;
    var kpis = group.querySelectorAll('.kpi');
    for(var i = 0; i < kpis.length; i++){
      var k = kpis[i].querySelector('.k');
      var v = kpis[i].querySelector('.v');
      if(!k || !v){ continue; }
      var kl = (k.textContent || '').trim();
      if(/命中数|Hit count/i.test(kl)){
        k.textContent = kl + tag;
        v.textContent = htsFmtNum(b.hits);
        kpis[i].style.borderColor = '#f59e0b';
        patched = true;
      }else if(/命中率|Hit rate/i.test(kl)){
        k.textContent = kl + tag;
        v.textContent = htsFmtNum(b.hit_rate) + '%';
        kpis[i].style.borderColor = '#f59e0b';
        patched = true;
      }
    }
    if(patched && group.parentNode){
      var note = document.createElement('div');
      note.className = 'note';
      note.style.cssText = 'margin:6px 0 10px;color:#b45309;font-weight:600;font-size:12px';
      note.textContent = noteText;
      group.parentNode.insertBefore(note, group.nextSibling);
    }
  }
}
async function htsPrintSheet(lang){
  var panel = document.getElementById('pdf-panel');
  var sel = Array.from(panel.querySelectorAll('input[type=checkbox]:checked'))
                 .map(function(c){ return c.value; });
  if(!sel.length){ alert('请至少勾选一个模块'); return; }
  var g = function(id){ var e = document.getElementById(id); return e ? e.value.trim() : ''; };
  var title = g(lang === 'en' ? 'pdf-t-en' : 'pdf-t-cn');
  var summ = g(lang === 'en' ? 'pdf-s-en' : 'pdf-s-cn');
  var status = panel.querySelector('.bb.pri');
  if(status){ status.textContent = '正在准备…'; status.disabled = true; }
  window.__pdfShot = 0;
  window.__pdfT0 = Date.now();
  window.__ppt = {figs: [], tables: []};
  var tabs = htsTabs();
  var bd = document.body;
  var meta = [];
  if(lang === 'en'){
    meta.push('Plates: ' + (bd.dataset.plates || '?'));
    meta.push(bd.dataset.rule || '');
    meta.push('Client ' + (bd.dataset.version || ''));
  }else{
    meta.push(bd.dataset.rule || '');
    meta.push('板数 ' + (bd.dataset.plates || '?'));
    meta.push('客户端 ' + (bd.dataset.version || ''));
  }
  // 用面板里填的编号/项目/Assay 覆盖摘要页
  if(window.__HTS_BRIEF__){
    var b1 = Object.assign({}, window.__HTS_BRIEF__);
    var gv = function(id){ var e = document.getElementById(id); return e ? e.value.trim() : ''; };
    var vNo = gv('pdf-no'), vProj = gv('pdf-proj'), vAssay = gv('pdf-assay');
    if(vNo){ b1.report_no = vNo; }
    if(vProj){ b1.project = vProj; }
    if(vAssay){ b1.assay = vAssay; b1.assay_en = vAssay; }
    var vHits = gv('pdf-hits').replace(/[^0-9]/g, '');
    if(b1.hits_calc === undefined || b1.hits_calc === null){ b1.hits_calc = b1.hits; }
    if(vHits !== ''){
      var hv = parseInt(vHits, 10);
      if(!isNaN(hv) && hv >= 0){
        b1.hits = hv;
        b1.rescreen = hv;
        b1.hit_rate = Math.round(1000 * hv / Math.max(1, b1.n_sample)) / 10;
      }
    }
    b1.hits_manual = (b1.hits_calc !== undefined && b1.hits_calc !== null
                      && b1.hits !== undefined && b1.hits !== b1.hits_calc);
    window.__HTS_BRIEF__ = b1;
  }
  var sheet = document.getElementById('print-sheet');
  sheet.innerHTML = '';
  await htsWaitPlots(sel, 9000);
  sheet.dataset.title = title || (lang === 'en' ? 'HTS screening report'
                                             : 'HTS 筛选结果简报');
  sheet.dataset.summary = summ || '';
  sheet.dataset.meta = meta.filter(Boolean).join(' ｜ ');
  sheet.dataset.toc = sel.map(function(pid){
    var th = tabs.filter(function(t){ return t.id === pid; })[0];
    return th ? (lang === 'en' ? (HTS_EN[th.label] || th.label) : th.label) : pid;
  }).join(lang === 'en' ? ' · ' : ' · ');

  for(var k = 0; k < sel.length; k++){
    var pid = sel[k], live = document.getElementById(pid);
    if(!live) continue;
    var hit = tabs.filter(function(t){ return t.id === pid; })[0];
    var labelCn = hit ? hit.label : pid;
    var sec = document.createElement('section');
    sec.className = 'pr-sec';
    var h2 = document.createElement('h2');
    h2.textContent = (lang === 'en' ? (HTS_EN[labelCn] || labelCn) : labelCn);
    sec.dataset.sect = h2.textContent;
    sec.appendChild(h2);
    var wrap = document.createElement('div');
    wrap.innerHTML = live.innerHTML;
    wrap.querySelectorAll('.hts-ctl,.hts-figbar,#ctl-toggle,button,select,input,textarea')
        .forEach(function(el){ el.remove(); });
    // 多指标视图只保留当前显示的那一屏
    var liveFigs = live.querySelectorAll('.hts-fig');
    var cloneFigs = wrap.querySelectorAll('.hts-fig');
    for(var i = liveFigs.length - 1; i >= 0; i--){
      if(liveFigs[i].style.display === 'none' && cloneFigs[i]){ cloneFigs[i].remove(); }
    }
    sec.appendChild(wrap);
    sheet.appendChild(sec);
    // 图 → 图片（按 id 对应，只处理真正在打印页里的图；保留当前缩放/指标/线位置）
    var np = wrap.querySelectorAll('.js-plotly-plot');
    window.__pdfShot = 0;
    for(var j = 0; j < np.length; j++){
      window.__pdfShot++;
      if(status){
        status.textContent = '正在导出图表 ' + window.__pdfShot + ' / ' + np.length
          + '（已用 ' + Math.round((Date.now() - (window.__pdfT0 || Date.now())) / 1000) + ' 秒）';
      }
      var src = document.getElementById(np[j].id) || null;
      try{
        if(!src){ throw new Error('找不到对应图 ' + np[j].id); }
        var w = src.clientWidth || 1080, h = src.clientHeight || 460;
        var url = await Plotly.toImage(src, {format: 'png',
                                             scale: (HTS_CAP_SCALE || 3),
                                             width: w, height: h});
        if(window.__ppt){ window.__ppt.figs.push({sect: labelCn, url: url}); }
        var img = document.createElement('img');
        img.className = 'pr-img';
        img.src = url;
        if(np[j].parentNode){ np[j].parentNode.replaceChild(img, np[j]); }
      }catch(e){
        console.warn('toImage 失败', e);
        if(np[j].parentNode){
          var bad = document.createElement('div');
          bad.className = 'note';
          bad.textContent = '（该图未能导出）';
          np[j].parentNode.replaceChild(bad, np[j]);
        }
      }
    }
    if(window.__ppt && wrap.querySelector('.str-grid, .str-card')){
      try{
        var scv = await html2canvas(wrap, {scale: 1.2, backgroundColor: '#ffffff',
                                           logging: false, useCORS: true});
        window.__ppt.figs.push({sect: labelCn,
                                url: scv.toDataURL('image/jpeg', 0.9)});
      }catch(e){ console.warn('结构区截图失败', e); }
    }
    if(window.__ppt){
      wrap.querySelectorAll('table').forEach(function(tb){
        var head = [];
        tb.querySelectorAll('thead th').forEach(function(th){
          head.push(th.textContent.replace(/\s+/g, ' ').trim());
        });
        var rows = [];
        tb.querySelectorAll('tbody tr').forEach(function(tr){
          if(rows.length >= 14){ return; }
          var cells = [];
          tr.querySelectorAll('td').forEach(function(td){
            cells.push(td.textContent.replace(/\s+/g, ' ').trim());
          });
          if(cells.length){ rows.push(cells); }
        });
        if(head.length && rows.length){
          window.__ppt.tables.push({
            sect: labelCn,
            head: head.slice(0, 9),
            rows: rows.map(function(r){ return r.slice(0, 9); })
          });
        }
      });
    }
  }
  htsMarkManualHits(sheet, lang);
  htsClosePdf();
  var saved = false, failMsg = '';
  try{ saved = await htsSavePdf(lang); }catch(e){
    failMsg = (e && e.message) ? e.message : String(e);
    console.warn('自行拼 PDF 失败', e);
  }
  if(!saved && !failMsg && typeof html2canvas !== 'function'){
    failMsg = '缺少离线 PDF 组件 _assets/html2canvas.min.js';
  }
  if(status){
    status.textContent = saved ? 'PDF 已生成' : '下载 PDF（English）';
    status.disabled = false;
  }
  if(saved){
    var p0 = document.getElementById('pdf-panel');
    if(p0){ p0.style.display = 'block'; }
    // 可选：同时生成 PPT
    try{
      var pptBox = document.getElementById('pdf-ppt');
      if(pptBox && pptBox.checked && typeof PptxGenJS === 'function'){
        if(status){ status.textContent = '正在生成 PPT…'; }
        var pr = await htsBuildPptx(lang, {
          title: title || (lang === 'en' ? 'HTS screening report'
                                        : 'HTS 筛选结果简报'),
          summary: summ, meta: meta
        });
        if(pr && p0){
          var bx = p0.querySelector('.box');
          if(bx){
            var pc = document.createElement('div');
            pc.style.cssText = 'margin-top:8px;font-size:13px';
            pc.innerHTML = 'PPT 已生成（' + pr.slides + ' 张幻灯片，'
              + (pr.size / 1048576).toFixed(2) + ' MB）：'
              + '<a href="' + pr.url + '" download="' + htsEsc(pr.name) + '" '
              + 'style="color:#0f766e;font-weight:600">保存 '
              + htsEsc(pr.name) + '</a>';
            bx.appendChild(pc);
          }
        }
        if(status){ status.textContent = 'PDF 已生成'; }
      }
    }catch(e){ console.warn('PPT 生成失败', e); }
    return;
  }
  // 明确告知失败原因 + 提供「改用浏览器打印」
  var pp = document.getElementById('pdf-panel');
  if(pp){
    pp.style.display = 'block';
    var box2 = pp.querySelector('.box');
    if(box2){
      var err = document.createElement('div');
      err.style.cssText = 'margin-top:12px;padding:10px 12px;background:#ffebee;'
        + 'border-left:3px solid #c62828;font-size:13px';
      err.textContent = 'PDF 生成失败：' + (failMsg || '未知原因')
        + '。可点下方按钮改用浏览器打印（会有页眉页脚，需在打印对话框里取消）。';
      box2.appendChild(err);
      var btn = document.createElement('button');
      btn.className = 'bb';
      btn.textContent = '改用浏览器打印';
      btn.style.cssText = 'margin-top:10px';
      btn.onclick = function(){ htsFallbackPrint(); };
      box2.appendChild(btn);
    }
    return;
  }
}
function htsFallbackPrint(){
  document.body.classList.add('show-print');
  window.onafterprint = function(){
    document.body.classList.remove('show-print');
    var p = document.getElementById('pdf-panel');
    if(p){ p.style.display = 'none'; }
  };
  setTimeout(function(){ window.print(); }, 150);
}

// ---------- 自行生成 PDF（不经过浏览器打印，因此没有页眉/页脚/网址）----------
function htsB64Bytes(b64){
  var bin = atob(b64), n = bin.length, out = new Uint8Array(n);
  for(var i = 0; i < n; i++){ out[i] = bin.charCodeAt(i); }
  return out;
}
function htsPdfStamp(){
  var d = new Date();
  var p = function(v){ return (v < 10 ? '0' : '') + v; };
  return String(d.getFullYear()) + p(d.getMonth() + 1) + p(d.getDate()) + '_'
         + p(d.getHours()) + p(d.getMinutes());
}

// ---- A4 版面参数（设计像素；实际导出按 HTS_PDF_DPI 放大到 300 dpi）----
var HTS_PDF_DPI = 2;      // 1 = 150dpi（旧版，偏糊）；2 = 300dpi
var HTS_CAP_SCALE = Math.round(1.5 * HTS_PDF_DPI);   // 块截图倍数（300dpi 时 = 3）
function htsPx(){ return {w: 1240, h: 1754, m: 76, head: 46, foot: 54}; }
function htsNewPage(){
  var P = htsPx();
  var S = HTS_PDF_DPI || 1;
  var c = document.createElement('canvas');
  c.width = P.w * S;
  c.height = P.h * S;
  var ctx = c.getContext('2d');
  if(S !== 1){ ctx.scale(S, S); }
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, P.w, P.h);
  return c;
}
function htsNow(){
  var d = new Date();
  var p2 = function(v){ return (v < 10 ? '0' : '') + v; };
  return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate())
         + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes());
}
function htsWrapText(ctx, text, x, y, maxW, lh){
  var lines = String(text).split('\n');
  var yy = y;
  for(var li = 0; li < lines.length; li++){
    var para = lines[li];
    var cur = '';
    for(var i = 0; i < para.length; i++){
      var ch = para[i];
      if(ctx.measureText(cur + ch).width > maxW && cur){
        ctx.fillText(cur, x, yy);
        yy += lh;
        cur = ch;
      }else{
        cur += ch;
      }
    }
    ctx.fillText(cur, x, yy);
    yy += lh;
  }
  return yy;
}
function htsDrawChrome(canvas, idx, total, info){
  var P = htsPx();
  var ctx = canvas.getContext('2d');
  ctx.save();
  ctx.font = '600 15px "Microsoft YaHei","Segoe UI",sans-serif';
  ctx.fillStyle = '#9ca3af';
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';
  ctx.fillText(info.header || '', P.m, P.head / 2 + 4);
  ctx.textAlign = 'right';
  ctx.fillText(info.section || '', P.w - P.m, P.head / 2 + 4);
  ctx.strokeStyle = '#e5e7eb';
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(P.m, P.head);
  ctx.lineTo(P.w - P.m, P.head);
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(P.m, P.h - P.foot);
  ctx.lineTo(P.w - P.m, P.h - P.foot);
  ctx.stroke();
  ctx.fillStyle = '#9ca3af';
  ctx.textAlign = 'left';
  ctx.fillText(info.footer || '', P.m, P.h - P.foot / 2);
  ctx.textAlign = 'right';
  ctx.fillText(info.pageWord + ' ' + idx + ' / ' + total,
               P.w - P.m, P.h - P.foot / 2);
  ctx.restore();
}
function htsCoverPage(info){
  var P = htsPx();
  var c = htsNewPage();
  var ctx = c.getContext('2d');
  var x = P.m + 10;
  var w = P.w - (P.m + 10) * 2;
  var y = 230;
  ctx.fillStyle = '#4f46e5';
  ctx.fillRect(x, 150, 96, 7);
  ctx.fillStyle = '#111827';
  ctx.font = '700 46px "Microsoft YaHei","Segoe UI",sans-serif';
  y = htsWrapText(ctx, info.title, x, y, w, 58);
  y += 10;
  ctx.fillStyle = '#4f46e5';
  ctx.font = '600 22px "Microsoft YaHei","Segoe UI",sans-serif';
  ctx.fillText(info.subtitle, x, y);
  y += 46;
  if(info.summary){
    ctx.fillStyle = '#374151';
    ctx.font = '20px "Microsoft YaHei","Segoe UI",sans-serif';
    var lines = String(info.summary).split('\n');
    var boxH = 40 + lines.length * 32;
    ctx.strokeStyle = '#c7d2fe';
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(x, y - 6);
    ctx.lineTo(x, y + boxH);
    ctx.stroke();
    ctx.fillStyle = '#1f2937';
    var yy = y + 20;
    for(var i = 0; i < lines.length; i++){
      yy = htsWrapText(ctx, lines[i], x + 22, yy, w - 30, 32);
      yy += 6;
    }
    y = y + boxH + 40;
  }
  ctx.fillStyle = '#4b5563';
  ctx.font = '18px "Microsoft YaHei","Segoe UI",sans-serif';
  var meta = String(info.meta || '').split(' ｜ ');
  for(var k = 0; k < meta.length; k++){
    if(!meta[k]){ continue; }
    ctx.fillText(meta[k], x, y);
    y += 30;
  }
  y += 16;
  ctx.fillStyle = '#6b7280';
  ctx.font = '17px "Microsoft YaHei","Segoe UI",sans-serif';
  ctx.fillText(info.toc, x, y);
  y += 40;
  ctx.fillStyle = '#9ca3af';
  ctx.font = '16px "Microsoft YaHei","Segoe UI",sans-serif';
  ctx.fillText(info.date, x, y);
  return c;
}

function htsMakePdf(pages){
  var enc = new TextEncoder();
  var out = [], pos = 0, offs = {};
  function put(s){
    var b = (typeof s === 'string') ? enc.encode(s) : s;
    out.push(b);
    pos += b.length;
  }
  function obj(n, body){
    offs[n] = pos;
    put(n + ' 0 obj\n');
    put(body);
    put('\nendobj\n');
  }
  put('%PDF-1.4\n');
  put(new Uint8Array([0x25, 0xE2, 0xE3, 0xCF, 0xD3, 0x0A]));
  var n = pages.length;
  var first = 3;
  obj(1, '<< /Type /Catalog /Pages 2 0 R >>');
  var kids = [];
  for(var i = 0; i < n; i++){ kids.push((first + i * 3) + ' 0 R'); }
  obj(2, '<< /Type /Pages /Kids [' + kids.join(' ') + '] /Count ' + n + ' >>');
  for(var i2 = 0; i2 < n; i2++){
    var pg = pages[i2];
    var wPt = 595.28, hPt = (595.28 * pg.h / pg.w);
    var pObj = first + i2 * 3, cObj = pObj + 1, iObj = pObj + 2;
    var cs = 'q ' + wPt.toFixed(2) + ' 0 0 ' + hPt.toFixed(2) + ' 0 0 cm /Im0 Do Q\n';
    var csLen = enc.encode(cs).length;
    obj(pObj, '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' + wPt.toFixed(2) + ' '
             + hPt.toFixed(2) + '] /Resources << /XObject << /Im0 ' + iObj
             + ' 0 R >> >> /Contents ' + cObj + ' 0 R >>');
    offs[cObj] = pos;
    put(cObj + ' 0 obj\n');
    put('<< /Length ' + csLen + ' >>\nstream\n' + cs + 'endstream\n');
    put('endobj\n');
    offs[iObj] = pos;
    put(iObj + ' 0 obj\n');
    put('<< /Type /XObject /Subtype /Image /Width ' + pg.w + ' /Height ' + pg.h
        + ' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length '
        + pg.jpeg.length + ' >>\nstream\n');
    put(pg.jpeg);
    put('\nendstream\n');
    put('endobj\n');
  }
  var maxObj = first + n * 3 - 1;
  var xref = pos;
  put('xref\n0 ' + (maxObj + 1) + '\n');
  put('0000000000 65535 f \n');
  for(var k = 1; k <= maxObj; k++){
    put(String(offs[k]).padStart(10, '0') + ' 00000 n \n');
  }
  put('trailer\n<< /Size ' + (maxObj + 1) + ' /Root 1 0 R >>\nstartxref\n'
      + xref + '\n%%EOF\n');
  var total = 0;
  for(var q = 0; q < out.length; q++){ total += out[q].length; }
  var buf = new Uint8Array(total), at = 0;
  for(var q2 = 0; q2 < out.length; q2++){ buf.set(out[q2], at); at += out[q2].length; }
  return buf;
}
function htsDownload(blob, name){
  var a = document.createElement('a');
  var url = URL.createObjectURL(blob);
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ a.remove(); }, 6000);
  return url;
}

// ---------- 模板式摘要页（中/英，流式排版）----------
var HTS_BRIEF_T = {
  cn: {title: '高通量筛选项目 结果简要报告',
       sub: '高通量筛选摘要报告',
       doc: '文档信息', no: '报告编号', proj: '项目代号', assay: 'Assay 代号',
       ver: '版本 / 编制日期', scope: '报告范围',
       concl: '结论（前置）',
       conclText: '共检测 {n} 项，命中 {h} 项（命中率 {r}%），质控合格板 {zok} / {zp}，拟进入复筛 {rs} 项。',
       s1: '一、初筛执行与结果',
       scale: '检测规模', plate: '板型 / 布局', norm: '归一化口径', ctrl: '对照设置',
       thr: '命中阈值', basis: '阈值依据', hits: '命中结果', rescreen: '拟进入复筛',
       qc: '板级质控', anomaly: '异常处理',
       t1: '表 1　命中分布计数', gcol: '分级 / 区间', ccol: '样本数', pcol: '占比',
       strong: '强', medium: '中', weak: '弱', miss: '未命中', invalid: '无效 / 剔除',
       total: '合计', perplate: '按板分布：命中数最多 {mx} 项 / 板，最少 {mn} 项 / 板。',
       s2: '二、质控限值与数据完整性',
       lim1: '统一限值：Z′ ≥ 0.5；S/B ≥ 2；板内 CV ≤ 20%。',
       lim2: '数据完整性：逐板质控与命中分布见后附网页报告；本页仅汇总，不含逐样本值。',
       note: '本报告为脱敏简版，项目代号 / 靶点 / 适应症信息已隐去。',
       gradeNote: '分级口径：阈值 +30 以上为「强」、+15~30 为「中」、阈值~+15 为「弱」。',
       unitWell: '个孔被剔除（规则见方案）；全程留痕'},
  en: {title: 'High-throughput screening — project brief',
       sub: 'High-throughput screening summary',
       doc: 'Document information', no: 'Report No.', proj: 'Project code', assay: 'Assay code',
       ver: 'Version / date', scope: 'Scope',
       concl: 'Conclusion (up front)',
       conclText: '{n} samples screened, {h} hits ({r}% hit rate), plates passing QC {zok} / {zp}, {rs} hits proposed for confirmation.',
       s1: '1. Screening execution and results',
       scale: 'Screening scale', plate: 'Plate format / layout', norm: 'Normalization',
       ctrl: 'Controls', thr: 'Hit threshold', basis: 'Threshold basis',
       hits: 'Hit result', rescreen: 'Proposed for confirmation',
       qc: 'Plate-level QC', anomaly: 'Anomaly handling',
       t1: 'Table 1  Hit distribution', gcol: 'Grade / bin', ccol: 'Samples', pcol: 'Share',
       strong: 'Strong', medium: 'Medium', weak: 'Weak', miss: 'Non-hit', invalid: 'Invalid / excluded',
       total: 'Total', perplate: 'Per-plate hits: max {mx} / plate, min {mn} / plate.',
       s2: '2. QC limits and data integrity',
       lim1: 'Adopted limits: Z-prime >= 0.5; S/B >= 2; intra-plate CV <= 20%.',
       lim2: 'Data integrity: per-plate QC and hit distribution are in the attached web report; this page is summary only, no per-sample values.',
       note: 'Desensitized brief: project code / target / indication information removed.',
       gradeNote: 'Grading: threshold +30 or more = strong; +15 to +30 = medium; threshold to +15 = weak.',
       unitWell: ' wells excluded (rule per protocol); full audit trail kept'}
};
function htsBV(b, key, lang){
  if(lang === 'en'){
    var k = key + '_en';
    if(b[k] !== undefined && b[k] !== null && b[k] !== ''){ return b[k]; }
  }
  return b[key];
}
function htsFmtNum(v){
  if(v === null || v === undefined || v === '' || (typeof v === 'number' && isNaN(v))){ return '—'; }
  if(typeof v === 'number'){ return v.toLocaleString('en-US'); }
  return String(v);
}
function htsTxt(ctx, txt, x, y, font, color){
  ctx.font = font || '20px "Microsoft YaHei","Segoe UI",sans-serif';
  ctx.fillStyle = color || '#111827';
  ctx.textAlign = 'left';
  ctx.textBaseline = 'top';
  ctx.fillText(String(txt), x, y);
}
function htsWrapLines(ctx, text, maxW, font){
  ctx.font = font;
  var out = [], cur = '';
  var para = String(text);
  for(var i = 0; i < para.length; i++){
    var ch = para[i];
    if(ch === '\n'){ out.push(cur); cur = ''; continue; }
    if(ctx.measureText(cur + ch).width > maxW && cur){ out.push(cur); cur = ch; }
    else{ cur += ch; }
  }
  out.push(cur);
  return out;
}

// 流式摘要页：内容依次往下排，超出版心就换页
function htsBriefPages(lang, b, info){
  var T = HTS_BRIEF_T[lang] || HTS_BRIEF_T.cn;
  var en = (lang === 'en');
  var isManual = (b.hits_manual !== undefined) ? !!b.hits_manual
             : (b.hits_calc !== undefined && b.hits_calc !== null
                && b.hits !== undefined && b.hits !== b.hits_calc);
  var manualTag = isManual ? (en ? ' (manual)' : '（人工确认）') : '';
  var manualLine = isManual
    ? (en ? ('Table 1 above = statistical grading before manual review. Hits in this'
            + ' report = ' + htsFmtNum(b.hits) + ' manually confirmed'
            + ' (statistical hits ' + htsFmtNum(b.hits_calc) + ').')
           : ('表 1 为人工复核前的统计分级；本报告命中相关数字均按人工复核确认值 '
            + htsFmtNum(b.hits) + ' 项展示（统计命中 '
            + htsFmtNum(b.hits_calc) + ' 项）。'))
    : '';
  var P = htsPx();
  var X = P.m, W = P.w - P.m * 2;
  var top = P.head + 14, bottom = P.h - P.foot - 44;
  var pages = [];
  var cur = null, ctx = null, y = top;

  function newPage(){
    cur = htsNewPage();
    ctx = cur.getContext('2d');
    y = top;
    pages.push({canvas: cur, section: T.doc});
    return cur;
  }
  function need(h){
    if(!cur || y + h > bottom){ newPage(); }
  }
  function head(txt){
    need(60);
    ctx.fillStyle = '#4f46e5';
    ctx.fillRect(X, y + 4, 6, 26);
    htsTxt(ctx, txt, X + 18, y, '600 24px "Microsoft YaHei","Segoe UI",sans-serif', '#111827');
    y += 46;
  }
  function para(txt, font, color, indent){
    font = font || '20px "Microsoft YaHei","Segoe UI",sans-serif';
    var maxW = W - (indent || 0);
    var lines = htsWrapLines(ctx, txt, maxW, font);
    var lh = Math.round(parseInt(font.match(/(\d+)px/)[1], 10) * 1.42);
    for(var i = 0; i < lines.length; i++){
      need(lh + 6);
      htsTxt(ctx, lines[i], X + (indent || 0), y, font, color || '#111827');
      y += lh;
    }
  }
  function rows(list){
    for(var i = 0; i < list.length; i++){
      var lab = list[i][0], val = list[i][1];
      var font = '19px "Microsoft YaHei","Segoe UI",sans-serif';
      ctx.font = font;
      var sameLine = true, labFont = '600 19px "Microsoft YaHei","Segoe UI",sans-serif';
      ctx.font = labFont;
      var labW = Math.min(Math.round(W * 0.34), ctx.measureText(lab).width + 26);
      var valW = W - labW - 12;
      var valLines = htsWrapLines(ctx, val, valW, font);
      var labLines = htsWrapLines(ctx, lab, labW - 22, labFont);
      var rowH = Math.max(labLines.length, valLines.length) * 27 + 10;
      need(rowH);
      ctx.fillStyle = '#374151';
      ctx.font = labFont;
      for(var l = 0; l < labLines.length; l++){
        ctx.fillText(labLines[l], X + 8, y + 6 + l * 26);
      }
      ctx.fillStyle = '#111827';
      ctx.font = font;
      for(var v = 0; v < valLines.length; v++){
        ctx.fillText(valLines[v], X + labW, y + 6 + v * 26);
      }
      ctx.strokeStyle = '#e5e7eb';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(X, y + rowH);
      ctx.lineTo(X + W, y + rowH);
      ctx.stroke();
      y += rowH;
    }
  }

  // ===== 标题 + 文档信息 + 结论 =====
  newPage();
  ctx.fillStyle = '#4f46e5';
  ctx.fillRect(X, y, 96, 7);
  y += 26;
  htsTxt(ctx, T.title, X, y, '700 40px "Microsoft YaHei","Segoe UI",sans-serif', '#111827');
  y += 52;
  htsTxt(ctx, T.sub, X, y, '19px "Microsoft YaHei","Segoe UI",sans-serif', '#6b7280');
  y += 44;
  head(T.doc);
  rows([
    [T.no, b.report_no], [T.proj, b.project], [T.assay, htsBV(b, 'assay', lang)],
    [T.ver, b.version], [T.scope, htsBV(b, 'scope', lang)]
  ]);
  y += 22;
  head(T.concl);
  var concl = T.conclText.replace('{n}', htsFmtNum(b.n_sample))
    .replace('{h}', htsFmtNum(b.hits)).replace('{r}', htsFmtNum(b.hit_rate))
    .replace('{zok}', htsFmtNum(b.z_ok)).replace('{zp}', htsFmtNum(b.plates))
    .replace('{rs}', htsFmtNum(b.rescreen));
  if(isManual){
    concl += (en ? ' [manually confirmed]' : '（命中数为人工复核确认值）');
  }
  var cfont = '22px "Microsoft YaHei","Segoe UI",sans-serif';
  var clines = htsWrapLines(ctx, concl, W - 44, cfont);
  var boxH = 24 + clines.length * 34;
  need(boxH + 10);
  ctx.fillStyle = '#f8faff';
  ctx.fillRect(X, y, W, boxH);
  ctx.strokeStyle = '#c7d2fe';
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.moveTo(X, y);
  ctx.lineTo(X, y + boxH);
  ctx.stroke();
  ctx.fillStyle = '#111827';
  ctx.font = cfont;
  for(var k = 0; k < clines.length; k++){
    ctx.fillText(clines[k], X + 22, y + 12 + k * 34);
  }
  y += boxH + 18;
  para(T.note, '16px "Microsoft YaHei","Segoe UI",sans-serif', '#9ca3af');

  // ===== 一、执行与结果 =====
  y += 8;
  head(T.s1);
  rows([
    [T.scale, htsFmtNum(b.n_sample) + ' / ' + htsFmtNum(b.plates) + ' / ' + htsFmtNum(b.n_wells_per_plate)],
    [T.plate, htsBV(b, 'layout', lang)],
    [T.norm, htsBV(b, 'norm', lang)],
    [T.ctrl, htsBV(b, 'ctrl', lang)],
    [T.thr, htsBV(b, 'threshold', lang)],
    [T.basis, htsBV(b, 'basis', lang)],
    [T.hits + manualTag, htsFmtNum(b.hits) + '（' + htsFmtNum(b.hit_rate) + '%）'],
    [T.rescreen + manualTag, htsFmtNum(b.rescreen)],
    [T.qc, "Z′ " + htsFmtNum(b.z_median) + '（' + (b.z_range ? b.z_range[0] + ' ~ ' + b.z_range[1] : '—')
           + '）；S/B ' + htsFmtNum(b.sb_median) + '；S/N ' + htsFmtNum(b.sn_median)
           + '；CV ' + htsFmtNum(b.neg_cv_median) + '% / ' + htsFmtNum(b.inter_cv)
           + '%；' + htsFmtNum(b.z_ok) + ' / ' + htsFmtNum(b.plates)],
    [T.anomaly, htsFmtNum(b.excl_wells) + T.unitWell]
  ]);
  y += 16;

  // ===== 表 1 =====
  need(300);
  head(T.t1);
  var col2 = X + Math.round(W * 0.55), col3 = X + Math.round(W * 0.78);
  ctx.fillStyle = '#111827';
  ctx.fillRect(X, y, W, 34);
  ctx.fillStyle = '#ffffff';
  ctx.font = '600 18px "Microsoft YaHei","Segoe UI",sans-serif';
  ctx.fillText(T.gcol, X + 12, y + 8);
  ctx.fillText(T.ccol, col2, y + 8);
  ctx.fillText(T.pcol, col3, y + 8);
  y += 34;
  var total = b.n_sample || 1;
  var gRows = [[T.strong, b.grade_strong], [T.medium, b.grade_medium],
               [T.weak, b.grade_weak], [T.miss, b.grade_miss],
               [T.invalid, b.grade_invalid], [T.total, b.n_sample]];
  for(var gi = 0; gi < gRows.length; gi++){
    need(34);
    var gv = gRows[gi][1];
    var pct = (gv === null || gv === undefined) ? '—' : (100 * gv / total).toFixed(1) + '%';
    ctx.fillStyle = (gi % 2 ? '#ffffff' : '#f9fafb');
    ctx.fillRect(X, y, W, 34);
    ctx.fillStyle = '#111827';
    ctx.font = '18px "Microsoft YaHei","Segoe UI",sans-serif';
    ctx.fillText(gRows[gi][0], X + 12, y + 8);
    ctx.fillText(htsFmtNum(gv), col2, y + 8);
    ctx.fillText(pct, col3, y + 8);
    y += 34;
  }
  y += 10;
  if(b.hits_calc !== undefined && b.hits_calc !== null
     && b.hits !== undefined && b.hits !== b.hits_calc){
    var manual = (lang === 'en')
      ? ('After manual review: ' + htsFmtNum(b.hits) + ' hits reported ('
         + htsFmtNum(Math.max(0, b.hits_calc - b.hits))
         + ' removed from the ' + htsFmtNum(b.hits_calc) + ' statistical hits).')
      : ('人工复核后命中 ' + htsFmtNum(b.hits) + ' 项（从统计命中 '
         + htsFmtNum(b.hits_calc) + ' 项中剔除 '
         + htsFmtNum(Math.max(0, b.hits_calc - b.hits)) + ' 项）。');
    para(manual, '18px "Microsoft YaHei","Segoe UI",sans-serif', '#c62828');
    y += 4;
    if(manualLine){
      para(manualLine, '17px "Microsoft YaHei","Segoe UI",sans-serif', '#b45309');
      y += 4;
    }
  }
  para((T === HTS_BRIEF_T.en ? (b.grade_note_en || T.gradeNote)
                              : (b.grade_note || T.gradeNote)),
       '16px "Microsoft YaHei","Segoe UI",sans-serif', '#6b7280');
  y += 4;
  para(T.perplate.replace('{mx}', htsFmtNum(b.per_plate_max))
       .replace('{mn}', htsFmtNum(b.per_plate_min)),
       '18px "Microsoft YaHei","Segoe UI",sans-serif', '#374151');
  y += 12;
  head(T.s2);
  para(T.lim1, '18px "Microsoft YaHei","Segoe UI",sans-serif', '#374151');
  para(T.lim2, '18px "Microsoft YaHei","Segoe UI",sans-serif', '#374151');
  return pages;
}


// ---------- 与摘要页同款的 Markdown ----------
function htsBriefMarkdown(lang, b, ttl, summ){
  var T = HTS_BRIEF_T[lang] || HTS_BRIEF_T.cn;
  var en = (lang === 'en');
  var L = [];
  L.push('# ' + (ttl || T.title));
  L.push('');
  L.push('> ' + T.sub);
  L.push('');
  if(summ){ L.push('**' + (en ? 'Summary' : '提要') + (en ? '**: ' : '**：') + summ); L.push(''); }
  L.push('## ' + T.doc);
  L.push('');
  L.push('| ' + (en ? 'Field' : '字段') + ' | ' + (en ? 'Value' : '填写') + ' |');
  L.push('| --- | --- |');
  L.push('| ' + T.no + ' | ' + (b.report_no || '—') + ' |');
  L.push('| ' + T.proj + ' | ' + (b.project || '—') + ' |');
  L.push('| ' + T.assay + ' | ' + (htsBV(b, 'assay', lang) || '—') + ' |');
  L.push('| ' + T.ver + ' | ' + (b.version || '—') + ' |');
  L.push('| ' + T.scope + ' | ' + (htsBV(b, 'scope', lang) || '—') + ' |');
  L.push('');
  var concl = T.conclText.replace('{n}', htsFmtNum(b.n_sample))
    .replace('{h}', htsFmtNum(b.hits)).replace('{r}', htsFmtNum(b.hit_rate))
    .replace('{zok}', htsFmtNum(b.z_ok)).replace('{zp}', htsFmtNum(b.plates))
    .replace('{rs}', htsFmtNum(b.rescreen));
  var mdManual = ((b.hits_calc !== undefined && b.hits_calc !== null
                   && b.hits !== undefined && b.hits !== b.hits_calc) || b.hits_manual);
  if(mdManual){
    concl += (en ? ' [manually confirmed]' : '（命中数为人工复核确认值）');
  }
  L.push('## ' + T.concl);
  L.push('');
  L.push(concl);
  L.push('');
  L.push('## ' + T.s1);
  L.push('');
  L.push('| ' + (en ? 'Field' : '字段') + ' | ' + (en ? 'Value' : '填写') + ' |');
  L.push('| --- | --- |');
  L.push('| ' + T.scale + ' | ' + htsFmtNum(b.n_sample) + ' / ' + htsFmtNum(b.plates)
         + ' / ' + htsFmtNum(b.n_wells_per_plate) + ' |');
  L.push('| ' + T.plate + ' | ' + htsBV(b, 'layout', lang) + ' |');
  L.push('| ' + T.norm + ' | ' + htsBV(b, 'norm', lang) + ' |');
  L.push('| ' + T.ctrl + ' | ' + htsBV(b, 'ctrl', lang) + ' |');
  L.push('| ' + T.thr + ' | ' + htsBV(b, 'threshold', lang) + ' |');
  L.push('| ' + T.basis + ' | ' + htsBV(b, 'basis', lang) + ' |');
  var mdTag = ((b.hits_calc !== undefined && b.hits_calc !== null
              && b.hits !== b.hits_calc) || b.hits_manual)
              ? (en ? ' (manual)' : '（人工确认）') : '';
  L.push('| ' + T.hits + mdTag + ' | ' + htsFmtNum(b.hits) + '（' + htsFmtNum(b.hit_rate) + '%） |');
  L.push('| ' + T.rescreen + mdTag + ' | ' + htsFmtNum(b.rescreen) + ' |');
  L.push('| ' + T.qc + ' | Z′ ' + htsFmtNum(b.z_median) + '（'
         + (b.z_range ? b.z_range[0] + ' ~ ' + b.z_range[1] : '—')
         + '）；S/B ' + htsFmtNum(b.sb_median) + '；S/N ' + htsFmtNum(b.sn_median)
         + '；CV ' + htsFmtNum(b.neg_cv_median) + '% / ' + htsFmtNum(b.inter_cv)
         + '%；' + htsFmtNum(b.z_ok) + ' / ' + htsFmtNum(b.plates) + ' |');
  L.push('| ' + T.anomaly + ' | ' + htsFmtNum(b.excl_wells) + T.unitWell + ' |');
  L.push('');
  L.push('### ' + T.t1);
  L.push('');
  L.push('| ' + T.gcol + ' | ' + T.ccol + ' | ' + T.pcol + ' |');
  L.push('| --- | --- | --- |');
  var total = b.n_sample || 1;
  var rows = [[T.strong, b.grade_strong], [T.medium, b.grade_medium],
              [T.weak, b.grade_weak], [T.miss, b.grade_miss],
              [T.invalid, b.grade_invalid], [T.total, b.n_sample]];
  for(var i = 0; i < rows.length; i++){
    var v = rows[i][1];
    var pct = (v === null || v === undefined) ? '—' : (100 * v / total).toFixed(1) + '%';
    L.push('| ' + rows[i][0] + ' | ' + htsFmtNum(v) + ' | ' + pct + ' |');
  }
  L.push('');
  var manualMd = (b.hits_manual !== undefined) ? !!b.hits_manual
               : (b.hits_calc !== undefined && b.hits_calc !== null
                  && b.hits !== undefined && b.hits !== b.hits_calc);
  if(manualMd){
    L.push(en
      ? ('After manual review: ' + htsFmtNum(b.hits) + ' hits reported ('
         + htsFmtNum(Math.max(0, b.hits_calc - b.hits)) + ' removed from the '
         + htsFmtNum(b.hits_calc) + ' statistical hits).')
      : ('人工复核后命中 ' + htsFmtNum(b.hits) + ' 项（从统计命中 '
         + htsFmtNum(b.hits_calc) + ' 项中剔除 '
         + htsFmtNum(Math.max(0, b.hits_calc - b.hits)) + ' 项）。'));
    L.push('');
    L.push(en
      ? ('Table 1 = statistical grading before manual review. Hits in this report = '
         + htsFmtNum(b.hits) + ' **manually confirmed** (statistical hits '
         + htsFmtNum(b.hits_calc) + ').')
      : ('表 1 为人工复核前的统计分级；本报告命中相关数字均按**人工复核确认值 '
         + htsFmtNum(b.hits) + ' 项**展示（统计命中 '
         + htsFmtNum(b.hits_calc) + ' 项）。'));
    L.push('');
  }
  L.push(T === HTS_BRIEF_T.en ? (b.grade_note_en || T.gradeNote)
                             : (b.grade_note || T.gradeNote));
  L.push('');
  L.push(T.perplate.replace('{mx}', htsFmtNum(b.per_plate_max))
        .replace('{mn}', htsFmtNum(b.per_plate_min)));
  L.push('');
  L.push('## ' + T.s2);
  L.push('');
  L.push('- ' + T.lim1);
  L.push('- ' + T.lim2);
  L.push('');
  L.push('---');
  L.push((en ? 'Generated by HTS client at ' : '由 HTS 客户端生成于 ') + htsNow());
  return L.join('\n');
}
function htsDownloadText(text, fname){
  var blob = new Blob([text], {type: 'text/markdown;charset=utf-8'});
  var a = document.createElement('a');
  var url = URL.createObjectURL(blob);
  a.href = url;
  a.download = fname;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ a.remove(); }, 5000);
  return url;
}

// 逐块排版：标题 / KPI / 每张图卡片 / 每个表格卡片各自成块，放不下就换页，
// 长表格按行续页（表头重复），绝不把一张图或一行表切成两半。
// ---------- 生成 PPT（PptxGenJS，离线） ----------
async function htsBuildPptx(lang, opts){
  if(typeof PptxGenJS !== 'function'){ return null; }
  var b = window.__HTS_BRIEF__ || {};
  var info = window.__ppt || {figs: [], tables: []};
  var T = HTS_BRIEF_T[lang] || HTS_BRIEF_T.cn;
  var en = (lang === 'en');
  var pptx = new PptxGenJS();
  pptx.layout = 'LAYOUT_WIDE';
  try{ pptx.theme = {headFontFace: 'Microsoft YaHei', bodyFontFace: 'Microsoft YaHei'}; }catch(e){}
  var ACC = '4F46E5', DARK = '111827', MUT = '6B7280', LIGHT = 'F5F6F8';
  var num = function(v){ return (v == null) ? '-' : Number(v).toLocaleString('en-US'); };

  // 封面
  var s1 = pptx.addSlide();
  s1.addShape(pptx.ShapeType.rect, {x: 0, y: 0, w: 13.333, h: 0.28,
                                    fill: {color: ACC}});
  s1.addText(opts.title || (en ? 'HTS screening report' : 'HTS 筛选结果简报'),
             {x: 0.75, y: 0.85, w: 11.8, h: 1.1, fontSize: 32, bold: true,
              color: DARK});
  s1.addText(en ? 'High-throughput screening summary'
                : '高通量筛选摘要报告',
             {x: 0.75, y: 1.85, w: 11.8, h: 0.45, fontSize: 15, color: ACC});
  if(opts.summary){
    s1.addText(opts.summary, {x: 0.75, y: 2.35, w: 11.8, h: 1.1,
                              fontSize: 13, color: '374151', valign: 'top'});
  }
  if(b && b.report_no){
    var metaLine = [b.report_no, b.project, htsBV(b, 'assay', lang),
                    b.version].filter(Boolean).join('   |   ');
    s1.addText(metaLine, {x: 0.75, y: 3.35, w: 11.8, h: 0.4, fontSize: 11,
                          color: MUT});
  }
  if(b && b.plates){
    var kpis = [
      [en ? 'Plates' : '板数', String(b.plates)],
      [en ? 'Sample wells' : '样品孔', num(b.n_sample)],
      [en ? 'Hits' : '命中', num(b.hits) + ' (' + (b.hit_rate || 0) + '%)'],
      [en ? 'Z-prime median' : 'Z′ 中位',
       (b.z_median == null ? '-' : String(b.z_median))],
      [en ? 'Plates passing QC' : '合格板', (b.z_ok || 0) + ' / ' + b.plates]
    ];
    var x0 = 0.75, bw = 2.28, gap = 0.17, y0 = 4.15;
    for(var i = 0; i < kpis.length; i++){
      var bx0 = x0 + i * (bw + gap);
      s1.addShape(pptx.ShapeType.roundRect,
                  {x: bx0, y: y0, w: bw, h: 1.3, rectRadius: 0.08,
                   fill: {color: 'F8FAFF'}, line: {color: 'E5E7EB', width: 1}});
      s1.addText(kpis[i][0], {x: bx0 + 0.14, y: y0 + 0.14, w: bw - 0.28,
                              h: 0.35, fontSize: 10.5, color: MUT});
      s1.addText(kpis[i][1], {x: bx0 + 0.14, y: y0 + 0.52, w: bw - 0.28,
                              h: 0.62, fontSize: 19, bold: true, color: DARK});
    }
  }
  s1.addText((en ? 'Generated ' : '生成时间 ') + htsNow(),
             {x: 0.75, y: 6.95, w: 11.8, h: 0.3, fontSize: 10, color: '9CA3AF'});

  // 摘要页
  if(b && b.plates){
    var s2 = pptx.addSlide();
    s2.addText(en ? 'Summary' : '摘要', {x: 0.6, y: 0.35, w: 12, h: 0.6,
                                         fontSize: 24, bold: true, color: DARK});
    var rows = [
      [en ? 'Hit threshold' : '命中阈值', htsBV(b, 'threshold', lang)],
      [en ? 'Hits' : '命中数', num(b.hits)],
      [en ? 'Hit rate' : '命中率', (b.hit_rate || 0) + '%'],
      [en ? 'Z-prime (median)' : 'Z′ 中位',
       (b.z_median == null ? '-' : String(b.z_median))],
      [en ? 'S/B (median)' : 'S/B 中位',
       (b.sb_median == null ? '-' : String(b.sb_median))],
      [en ? 'Intra CV' : '板内 CV',
       (b.neg_cv_median == null ? '-' : b.neg_cv_median + '%')],
      [en ? 'Plates passing QC' : '合格板', (b.z_ok || 0) + ' / ' + b.plates]
    ];
    var tbl = rows.map(function(r){
      return [{text: r[0], options: {bold: true}},
              {text: String(r[1] == null ? '-' : r[1])}];
    });
    s2.addTable(tbl, {x: 0.6, y: 1.15, w: 5.6, fontSize: 11.5,
                      border: {pt: 0.5, color: 'E5E7EB'},
                      colW: [2.4, 3.2],
                      fill: {color: 'FFFFFF'}});
    var concl = String(T.conclText || '')
      .replace('{n}', num(b.n_sample)).replace('{h}', num(b.hits))
      .replace('{r}', String(b.hit_rate)).replace('{zok}', String(b.z_ok || 0))
      .replace('{zp}', String(b.plates)).replace('{rs}', num(b.rescreen));
    s2.addShape(pptx.ShapeType.rect, {x: 6.5, y: 1.15, w: 0.08, h: 3.2,
                                      fill: {color: 'C7D2FE'}});
    s2.addText(concl, {x: 6.75, y: 1.15, w: 6.0, h: 3.2, fontSize: 14,
                       color: '111827', valign: 'top'});
  }

  // 图：每页最多 2 张
  var figs = info.figs || [];
  for(var f = 0; f < figs.length; f += 2){
    var sl = pptx.addSlide();
    if(figs[f].sect){
      sl.addText(figs[f].sect, {x: 0.55, y: 0.28, w: 12.2, h: 0.5,
                                fontSize: 18, bold: true, color: DARK});
    }
    for(var k = 0; k < 2 && f + k < figs.length; k++){
      var im = figs[f + k];
      var ix = (k === 0) ? 0.5 : 6.85;
      try{
        sl.addImage({data: im.url, x: ix, y: 0.95, w: 5.95, h: 5.9,
                     sizing: {type: 'contain', w: 5.95, h: 5.9}});
      }catch(e){}
    }
  }

  // 表格页
  var tabs2 = info.tables || [];
  for(var t = 0; t < tabs2.length; t++){
    var tb = tabs2[t];
    if(!tb || !tb.head.length || !tb.rows.length){ continue; }
    var st = pptx.addSlide();
    st.addText(tb.sect || '', {x: 0.5, y: 0.25, w: 12.3, h: 0.45,
                               fontSize: 17, bold: true, color: DARK});
    var data = [[].concat(tb.head.map(function(h){
      return {text: String(h), options: {bold: true, fill: {color: LIGHT}}};
    }))].concat(tb.rows.map(function(r){
      return r.map(function(c){ return {text: String(c == null ? '' : c)}; });
    }));
    st.addTable(data, {x: 0.3, y: 0.85, w: 12.7, fontSize: 8.5,
                       border: {pt: 0.4, color: 'E5E7EB'},
                       autoPage: true, autoPageRepeatHeader: true});
  }

  if(pptx._slides && pptx._slides.length < 2){ return null; }
  var blob = await pptx.write({outputType: 'blob'});
  var name = (en ? 'HTS_brief_' : 'HTS简报_') + htsPdfStamp() + '.pptx';
  var url = htsDownload(blob, name);
  return {slides: (pptx._slides || []).length, name: name,
          size: blob.size, url: url};
}

async function htsSavePdf(lang){
  if(typeof html2canvas !== 'function'){ return false; }
  var sheet = document.getElementById('print-sheet');
  var P = htsPx();
  var contentW = P.w - P.m * 2;
  var pageTop = P.head + 8;
  var pageBottom = P.h - P.foot - 18;
  var pageMaxH = pageBottom - pageTop;
  var en = (lang === 'en');
  var g = function(id){ var e = document.getElementById(id); return e ? e.value.trim() : ''; };
  var info = {
    header: (en ? 'HTS screening summary' : '高通量筛选结果简报') + ' · ' + htsNow(),
    footer: '',
    pageWord: en ? 'Page' : '第',
    title: sheet.dataset.title || (en ? 'HTS screening report' : 'HTS 筛选结果简报'),
    subtitle: en ? 'High-throughput screening summary' : '高通量筛选结果简报',
    summary: sheet.dataset.summary || '',
    meta: sheet.dataset.meta || '',
    toc: (en ? 'Sections: ' : '包含模块：') + (sheet.dataset.toc || ''),
    date: (en ? 'Generated: ' : '生成时间：') + htsNow()
  };
  var cover = htsCoverPage(info);
  var prePages = [];
  try{
    if(window.__HTS_BRIEF__){
      prePages = htsBriefPages(lang, window.__HTS_BRIEF__, info);
    }
  }catch(e){ console.warn('摘要页绘制失败', e); }

  document.body.classList.add('show-print');
  await htsSleep(260);
  // 截图提速：把实时面板（含全部 plotly 图，DOM 很大）暂时摘下，只留打印页
  var detMain = document.querySelector('body > main');
  var detHead = document.querySelector('body > header');
  var detParent = detMain ? detMain.parentNode : null;
  var detHeadParent = detHead ? detHead.parentNode : null;
  var detHeadNext = detHead ? detHead.nextSibling : null;
  function restoreLive(){
    try{ if(detMain && detParent && !detMain.parentNode){ detParent.appendChild(detMain); } }catch(e){}
    try{ if(detHead && detHeadParent && !detHead.parentNode){ detHeadParent.insertBefore(detHead, detHeadNext); } }catch(e){}
  }
  if(detMain && detParent){ detParent.removeChild(detMain); }
  if(detHead && detHeadParent){ detHeadParent.removeChild(detHead); }
  sheet.style.width = '1160px';
  sheet.style.margin = '0 auto';
  try{
  // ---------- 画布与分页状态 ----------
  var pages = [];
  var pageCanvas = null, pctx = null, py = 0, pageSect = '';
  function startPage(sect){
    pageCanvas = htsNewPage();
    pctx = pageCanvas.getContext('2d');
    py = pageTop;
    pageSect = sect || '';
  }
  function flushPage(){
    if(pageCanvas){
      pages.push({canvas: pageCanvas, section: pageSect});
      pageCanvas = null;
      pctx = null;
      py = 0;
    }
  }
  function cssH(el){ return el && el.getBoundingClientRect ? el.getBoundingClientRect().height : 0; }
  function cssW(el){
    var w = (el && el.getBoundingClientRect) ? el.getBoundingClientRect().width : 0;
    return w || 1;
  }
  function scaledH(el){ return cssH(el) * contentW / cssW(el); }
  function trimCv(cv){
    try{
      var ctx = cv.getContext('2d');
      var img = ctx.getImageData(0, 0, cv.width, cv.height);
      var d = img.data, w = cv.width, h = cv.height, last = 0;
      for(var yy = h - 1; yy >= 0; yy--){
        var row = yy * w * 4, nonWhite = false;
        for(var xx = 0; xx < w; xx += 4){
          var p = row + xx * 4;
          if(d[p] < 246 || d[p + 1] < 246 || d[p + 2] < 246){ nonWhite = true; break; }
        }
        if(nonWhite){ last = yy; break; }
      }
      var newH = Math.min(h, last + 10);
      if(newH >= h - 4){ return cv; }
      var c2 = document.createElement('canvas');
      c2.width = w;
      c2.height = newH;
      c2.getContext('2d').drawImage(cv, 0, 0);
      return c2;
    }catch(e){ return cv; }
  }
  async function capture(el){
    var cv = await html2canvas(el, {scale: (HTS_CAP_SCALE || 3), backgroundColor: '#ffffff',
                                    logging: false, useCORS: true,
                                    imageTimeout: 0, windowWidth: 900});
    return trimCv(cv);
  }
  // 在一页上画一个块：放不下先换页；换页后仍放不下就等比缩到一页高度
  function placeCv(cv, sect, gap){
    if(!pageCanvas){ startPage(sect); }
    var sc = contentW / cv.width;
    var bh = Math.max(10, cv.height * sc);
    var avail = pageBottom - py;
    if(bh > avail + 0.6 && py > pageTop + 2){
      flushPage();
      startPage(sect);
      avail = pageBottom - py;
    }
    if(bh > avail + 0.6){
      var k = Math.max(0.25, avail / bh);
      var w = contentW * k;
      pctx.drawImage(cv, (P.w - w) / 2, py, w, avail);
      py = pageBottom;
      flushPage();
      return;
    }
    pctx.drawImage(cv, P.m, py, contentW, bh);
    py += bh + (gap || 0);
  }

  // ---------- 1) 把每个模块拆成「块」 ----------
  var blocks = [];   // {el, sect, kind:'title'|'block'}
  var stage = document.createElement('div');
  stage.id = 'pdf-stage';
  stage.style.cssText = 'background:#fff';
  sheet.appendChild(stage);

  function wrapIntoStage(node, width){
    var holder = document.createElement('div');
    holder.style.cssText = 'width:' + Math.round(width) + 'px;background:#fff';
    holder.appendChild(node.cloneNode(true));
    stage.appendChild(holder);
    return holder;
  }
  // 长表格：按行拆成多块，每块都带表头；续块标题加（续）
  function splitTableBlocks(containerEl, tableEl, sect, width){
    var rowsAll = Array.prototype.slice.call(tableEl.querySelectorAll('tbody tr'));
    if(!rowsAll.length){ blocks.push({el: wrapIntoStage(containerEl, width), sect: sect}); return; }
    var pageCssH = pageMaxH * width / contentW;      // 一页在「该块宽度」下能容纳的 CSS 高度
    var head = tableEl.querySelector('thead');
    var headH = head ? cssH(head) : 0;
    var outerH = Math.max(0, cssH(containerEl) - cssH(tableEl));
    var rowH = rowsAll.map(function(r){ return cssH(r) || 26; });
    var i = 0, chunkNo = 0;
    while(i < rowsAll.length){
      chunkNo++;
      var clone = containerEl.cloneNode(true);
      var clTable = clone.querySelector('table.tbl');
      var clBody = clTable ? clTable.querySelector('tbody') : null;
      if(!clBody){ blocks.push({el: wrapIntoStage(containerEl, width), sect: sect}); return; }
      while(clBody.firstChild){ clBody.removeChild(clBody.firstChild); }
      if(chunkNo > 1){
        var h3 = clone.querySelector('h3');
        if(h3){
          h3.textContent = h3.textContent.replace(/（续）$/, '').replace(/ \(cont\.\)$/, '')
                             + (en ? ' (cont.)' : '（续）');
        }
      }
      var used = (chunkNo > 1 ? 0 : outerH) + headH + 10;
      var take = 0;
      while(i < rowsAll.length){
        var rh = rowH[i];
        if(take > 0 && used + rh > pageCssH - 6) { break; }
        clBody.appendChild(rowsAll[i].cloneNode(true));
        used += rh; i++; take++;
      }
      if(!take){ clBody.appendChild(rowsAll[i].cloneNode(true)); i++; }
      var holder = document.createElement('div');
      holder.style.cssText = 'width:' + Math.round(width) + 'px;background:#fff';
      holder.appendChild(clone);
      stage.appendChild(holder);
      blocks.push({el: holder, sect: sect});
    }
  }
  // 拆分一个块：太高就按子元素继续拆；含长表格则按行拆；实在拆不动就整块缩放
  function splitBlock(el, sect, width, depth){
    var w = cssW(el) || width;
    var hScaled = scaledH(el);
    if(hScaled <= pageMaxH || depth > 3){ blocks.push({el: el, sect: sect}); return; }
    var tables = el.querySelectorAll ? el.querySelectorAll('table.tbl') : [];
    if(tables.length === 1){
      splitTableBlocks(el, tables[0], sect, w);
      return;
    }
    var kids = el.children ? Array.prototype.slice.call(el.children) : [];
    if(kids.length < 1){ blocks.push({el: el, sect: sect}); return; }
    for(var i = 0; i < kids.length; i++){
      if(kids[i].tagName === 'SCRIPT' || kids[i].tagName === 'STYLE'){ continue; }
      if(kids[i].tagName === 'H2'){ continue; }
      var holder = wrapIntoStage(kids[i], w);
      splitBlock(holder, sect, w, depth + 1);
    }
  }

  var secs = Array.prototype.slice.call(sheet.children).filter(function(el){
    return el.classList && el.classList.contains('pr-sec');
  });
  for(var si = 0; si < secs.length; si++){
    var secEl = secs[si];
    var sect = secEl.dataset.sect || '';
    var h2el = null, wrapEl = null;
    for(var ci = 0; ci < secEl.children.length; ci++){
      var ch = secEl.children[ci];
      if(!h2el && ch.tagName === 'H2'){ h2el = ch; }
      else if(!wrapEl){ wrapEl = ch; }
    }
    if(h2el){ blocks.push({el: h2el, sect: sect, kind: 'title'}); }
    if(wrapEl){
      var wW = cssW(wrapEl);
      var topKids = Array.prototype.slice.call(wrapEl.children);
      for(var ti = 0; ti < topKids.length; ti++){
        if(topKids[ti].tagName === 'SCRIPT' || topKids[ti].tagName === 'STYLE'){ continue; }
        splitBlock(topKids[ti], sect, wW, 0);
      }
    }
  }

  // ---------- 2) 逐块截图并排版 ----------
  var tStart = Date.now();
  var total0 = blocks.length;
  for(var bi = 0; bi < blocks.length; bi++){
    var blk = blocks[bi];
    if(blk.kind === 'title'){
      var nextEst = 0, look = 0;
      for(var lk = bi + 1; lk < blocks.length && look < 2; lk++){
        if(blocks[lk].kind === 'title'){ break; }
        nextEst += scaledH(blocks[lk].el);
        look++;
      }
      nextEst = Math.min(nextEst, pageMaxH);
      var tcv = await capture(blk.el);
      var th = tcv.height * contentW / tcv.width;
      if(!pageCanvas){ startPage(blk.sect); }
      else if(py > pageTop + 2 && py + th + 6 + Math.min(nextEst, pageMaxH) > pageBottom){
        flushPage();
        startPage(blk.sect);
      }
      pctx.drawImage(tcv, P.m, py, contentW, th);
      py += th + 4;
      continue;
    }
    var cv = await capture(blk.el);
    placeCv(cv, blk.sect, 8);
  }
  flushPage();
  } finally {
    if(stage && stage.parentNode){ stage.parentNode.removeChild(stage); }
    sheet.style.width = '';
    sheet.style.margin = '';
    document.body.classList.remove('show-print');
    restoreLive();
  }
  if(!pages.length && !prePages.length){ return false; }

  var front = prePages.length ? prePages : [{canvas: cover, section: ''}];
  var all = front.concat(pages);
  var total = all.length;
  var out = [];
  for(var pi = 0; pi < total; pi++){
    var item = all[pi];
    htsDrawChrome(item.canvas, pi + 1, total,
                  {header: info.header, footer: info.footer,
                   section: item.section || '', pageWord: info.pageWord});
    out.push({w: item.canvas.width, h: item.canvas.height,
              jpeg: htsB64Bytes(item.canvas.toDataURL('image/jpeg', 0.96).split(',')[1])});
    item.canvas.width = 1;
    item.canvas.height = 1;
  }
  // 同时导出 Markdown
  try{
    var mdBox = document.getElementById('pdf-md');
    if(mdBox && mdBox.checked && window.__HTS_BRIEF__){
      var mdTitle = en ? (g('pdf-t-en') || 'HTS screening report')
                       : (g('pdf-t-cn') || 'HTS 筛选结果简报');
      var mdText = htsBriefMarkdown(lang, window.__HTS_BRIEF__, mdTitle,
                                    en ? g('pdf-s-en') : g('pdf-s-cn'));
      htsDownloadText(mdText, (en ? 'HTS_brief_' : 'HTS简报_') + htsPdfStamp() + '.md');
    }
  }catch(e){ console.warn('Markdown 导出失败', e); }
  var pdfSecs = Math.round((Date.now() - tStart) / 1000);
  var bytes = htsMakePdf(out);
  var fname = (en ? 'HTS_brief_' : 'HTS简报_') + htsPdfStamp() + '.pdf';
  var blob = new Blob([bytes], {type: 'application/pdf'});
  var url = htsDownload(blob, fname);
  window.__pdfInfo = {bytes: bytes.length, pages: out.length, name: fname};
  var panel = document.getElementById('pdf-panel');
  if(panel){
    var box = panel.querySelector('.box');
    if(box){
      var link = document.createElement('div');
      link.style.cssText = 'margin-top:10px;font-size:13px';
      link.innerHTML = 'PDF 已生成（' + out.length + ' 页，用时 ' + pdfSecs + ' 秒，'
        + (bytes.length / 1048576).toFixed(2) + ' MB），文件名 <b>' + htsEsc(fname)
        + '</b>，一般会自动保存到浏览器的「下载」文件夹。<br>若没有自动下载：';
      var a = document.createElement('a');
      a.href = url;
      a.download = fname;
      a.textContent = '① 保存到电脑';
      a.style.cssText = 'color:#4f46e5;font-weight:600;margin-left:6px';
      link.appendChild(a);
      var a2 = document.createElement('a');
      a2.href = url;
      a2.target = '_blank';
      a2.rel = 'noopener';
      a2.textContent = '② 在浏览器里打开 PDF（阅读器里可另存）';
      a2.style.cssText = 'color:#0f766e;font-weight:600;margin-left:14px';
      link.appendChild(a2);
      box.appendChild(link);
      panel.style.display = 'block';
    }
  }
  return true;
}

document.querySelectorAll('table.tbl thead tr').forEach(htr=>{
  htr.querySelectorAll('th').forEach((th,i)=>{
    th.onclick=()=>{
      const tb=htr.closest('table').tBodies[0];
      const rows=Array.from(tb.rows);
      const asc=th.dataset.asc!=='1';
      rows.sort((a,b)=>{
        const x=a.cells[i].innerText,y=b.cells[i].innerText;
        const nx=parseFloat(x),ny=parseFloat(y);
        if(!isNaN(nx)&&!isNaN(ny))return asc?nx-ny:ny-nx;
        return asc?x.localeCompare(y,'zh'):y.localeCompare(x,'zh');
      });
      rows.forEach(r=>tb.appendChild(r));
      th.dataset.asc=asc?'1':'0';
    };
  });
});
"""


def page(title: str, subtitle: str, tabs: List[tuple], js_path: str,
         extra_js: str = "", extra_css: str = "", head_js: str = "",
         meta_attrs: Optional[dict] = None, h2c_rel: str = "",
         brief_json: str = "", pptx_rel: str = "") -> str:
    """tabs: [(id, label, html), ...]

    head_js    : 需要在 plotly 之前加载的第三方库（如 3Dmol.js）。
    meta_attrs : 写到 <body data-*> 上，供「导出 PDF」页眉使用（plates/version/rule）。
    h2c_rel    : html2canvas 的相对路径（导出 PDF 用）；为空则退回浏览器打印。
    """
    nav = "".join(
        f'<div class="tab{" on" if i == 0 else ""}" onclick="showTab(\'{tid}\',this)">{label}</div>'
        for i, (tid, label, _) in enumerate(tabs))
    panels = "".join(
        f'<div class="panel{" on" if i == 0 else ""}" id="{tid}">{html}</div>'
        for i, (tid, _, html) in enumerate(tabs))
    head = f"<script>{head_js}</script>" if head_js else ""
    h2c = f'<script src="{h2c_rel}"></script>' if h2c_rel else ""
    pptx = f'<script src="{pptx_rel}"></script>' if pptx_rel else ""
    brief_js = ("<script>window.__HTS_BRIEF__ = " + brief_json + ";</script>"
                if brief_json else "")
    ma = " ".join(f'data-{k}="{_esc(v)}"' for k, v in (meta_attrs or {}).items())
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)}</title>
{head}
<script src="{js_path}"></script>
{h2c}
{pptx}
{brief_js}
<style>{CSS}{extra_css}</style></head><body {ma}>
<header><h1>{_esc(title)}</h1><div class="sub">{_esc(subtitle)}</div></header>
<main><div class="tabs">{nav}</div>{panels}</main>
<div id="ctl-toggle" onclick="htsToggleCtl(this)">隐藏调图控件</div>
<div id="pdf-btn" onclick="htsOpenPdf()">导出 PDF</div>
<div id="pdf-panel"></div>
<div id="print-sheet"></div>
<script>{JS}
{extra_js}</script></body></html>"""


def self_contain(html: str, js_rel: str) -> str:
    html = html.replace(f'<script src="{js_rel}"></script>',
                        "<script>" + plotly_js_text() + "</script>")
    return html
