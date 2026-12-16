# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""命中判定。支持多种阈值模式，界面可切换。"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Optional

import numpy as np
import pandas as pd

from .metrics import robust_sd

# 常见写法统一：and/且 → &，or/或 → |，全角符号 → 半角
_EXPR_ALIASES = [
    (re.compile(r"\s+且\s+|\s*&&\s*"), " & "),
    (re.compile(r"\s+或\s+|\s*\|\|\s*"), " | "),
    (re.compile(r"\s+and\s+", re.I), " & "),
    (re.compile(r"\s+or\s+", re.I), " | "),
]
_FULLWIDTH = str.maketrans({"～": "~", "，": ",", "（": "(", "）": ")",
                            "＞": ">", "＜": "<", "＝": "=", "！": "!",
                            "　": " "})


def normalize_expr(expr) -> str:
    """把用户写的布尔表达式整理成统一形式。"""
    e = str(expr or "").translate(_FULLWIDTH).strip()
    for rx, rep in _EXPR_ALIASES:
        e = rx.sub(rep, e)
    return e


def _as_mask(res, n_rows: int) -> np.ndarray:
    if isinstance(res, pd.DataFrame):
        res = res.iloc[:, 0]
    if isinstance(res, pd.Series):
        arr = res.fillna(False).to_numpy()
    else:
        arr = np.asarray(res)
    if arr.ndim == 0:
        return np.full(n_rows, bool(arr), dtype=bool)
    if arr.dtype.kind == "f":
        arr = np.where(np.isfinite(arr), arr, False)
    return np.asarray(arr, dtype=bool).reshape(-1)


def eval_custom_expr(expr, env: dict, n_rows: int) -> np.ndarray:
    """把布尔表达式求值成 (n_rows,) 的 bool 数组。

    优先用 pandas 的表达式引擎：它按「比较运算先于 & / |」解析，所以
    `inhibition_pct >= 60 & z_score <= -2` 这种不带括号的写法也能算对；
    而 Python 原生 eval 会按 `&` 优先级高于比较来解析，结果错甚至会报错。
    表达式里显式用到 np.xxx / pd.xxx 时，退回 Python eval（需自备括号）。
    """
    e = normalize_expr(expr)
    if not e:
        return np.zeros(n_rows, dtype=bool)

    if not re.search(r"\b(?:np|pd)\s*\.", e):
        cols = {k: v for k, v in env.items() if isinstance(v, pd.Series)}
        if cols:
            try:
                return _as_mask(pd.DataFrame(cols).eval(e), n_rows)
            except Exception:  # noqa: BLE001  交给下面再试，报错更具体
                pass

    scope = dict(env)
    scope["np"] = np
    scope["__builtins__"] = {}
    try:
        res = eval(compile(e, "<hit>", "eval"), scope)  # noqa: S307
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            f"{exc}；可用 `&`（且）/ `|`（或）/ `~`（非）组合条件，"
            f"例如：(inhibition_pct >= 50) & (z_score <= -2.5)。"
            f"注意不要用 and / or，也不要用 ~ 表示「且」。") from exc
    return _as_mask(res, n_rows)



@dataclass
class HitRule:
    mode: str = "zscore"            # zscore | bscore | inhibition | mad | custom | both
    zscore_cut: float = -3.0        # z_score <= cut 判为命中（信号降低方向）
    bscore_cut: float = -3.0        # b_score <= cut（行列校正后仍显著偏低）
    inhibition_cut: float = 50.0    # inhibition_pct >= cut
    mad_k: float = 3.0              # 距样本中位数 k×MAD
    custom_expr: str = ""           # 布尔表达式，如 inhibition_pct >= 60 and z_score <= -2
    direction: str = "down"         # down=信号降低为命中；up=信号升高为命中；both=双向
    # 双向模式（mode="both"）：两端各一个阈值，一次运行同时判定
    both_inh_cut: float = 50.0      # 抑制剂端：inhibition_pct >= 该值
    both_ago_z: float = 2.5         # 激动剂端：z_score >= 该值

    def describe(self) -> str:
        # up 方向：判定用的是 -cut（见 apply_hit_rule），描述里必须显示换算后的值，
        # 否则 --cut -3 --direction up 会显示成「z-score >= -3.0」，与实际判定的 >= 3.0 不符。
        up = self.direction != "down"
        if self.mode == "both":
            return (f"双向：抑制剂 inhibition_pct >= {self.both_inh_cut:g}%"
                    f" 或 激动剂 z-score >= {self.both_ago_z:g}")
        if self.mode == "zboth":
            zc = abs(float(self.both_ago_z))
            return (f"双向（z 口径）：抑制剂 z-score <= {-zc:g}"
                    f" 或 激动剂 z-score >= {zc:g}")
        if self.mode == "zscore":
            return f"z-score {('>=' if up else '<=')} {-self.zscore_cut if up else self.zscore_cut}"
        if self.mode == "bscore":
            return f"B-score {('>=' if up else '<=')} {-self.bscore_cut if up else self.bscore_cut}"
        if self.mode == "inhibition":
            if not up:
                return f"抑制率 >= {self.inhibition_cut}%"
            # up：判定用的是 inhibition_pct <= cut，等价于 激活率 >= 100 - cut
            return f"激活率 >= {100.0 - float(self.inhibition_cut):.1f}%"
        if self.mode == "negonly":
            if not up:
                return f"抑制率（相对阴性） >= {self.inhibition_cut}%"
            return f"激活率（相对阴性） >= {100.0 - float(self.inhibition_cut):.1f}%"
        if self.mode == "mad":
            return f"稳健 z (MAD) {('>=' if up else '<=')} {self.mad_k if up else -self.mad_k}"
        if self.mode == "custom":
            return f"自定义：{self.custom_expr}"
        return self.mode


def add_robust_z(df: pd.DataFrame, value_col: str = "value") -> pd.DataFrame:
    """按每块板 Sample 孔的中位数/MAD 计算稳健 z。"""
    out = df.copy()
    out["robust_z"] = np.nan
    for pid, g in out.groupby("plate_id"):
        s = g.loc[g["status"] == "Sample", value_col].dropna()
        if len(s) < 3:
            continue
        med = s.median()
        sd = robust_sd(s)
        if not sd or np.isclose(sd, 0):
            continue
        idx = g.index
        out.loc[idx, "robust_z"] = (g[value_col] - med) / sd
    return out


def call_hits(df: pd.DataFrame, rule: HitRule, value_col: str = "value") -> pd.DataFrame:
    """新增 is_hit / hit_direction 列。仅 Sample 孔参与判定。"""
    out = df.copy()
    out["is_hit"] = False
    hit_dir = np.full(len(out), "", dtype=object)

    if rule.mode == "custom" and rule.custom_expr.strip():
        env = {c: out[c] for c in out.columns if pd.api.types.is_numeric_dtype(out[c])}
        try:
            mask = eval_custom_expr(rule.custom_expr, env, len(out))
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"命中规则求值失败：{exc}") from exc
    elif rule.mode == "both":
        # 双向：抑制剂端看抑制率，激动剂端看 z；两端取并集，并记录方向
        inh = pd.to_numeric(out.get("inhibition_pct"), errors="coerce")
        ago = pd.to_numeric(out.get("z_score"), errors="coerce")
        m_inh = (inh >= float(rule.both_inh_cut)).fillna(False).to_numpy()
        m_ago = (ago >= float(rule.both_ago_z)).fillna(False).to_numpy()
        mask = m_inh | m_ago
        hit_dir[m_inh] = "抑制剂"
        hit_dir[m_ago & ~m_inh] = "激动剂"
    elif rule.mode == "zboth":
        v = (out["z_score"] if "z_score" in out.columns
             else pd.Series(np.nan, index=out.index))
        zc = abs(float(rule.both_ago_z))
        m_inh = (v <= -zc).fillna(False).to_numpy()
        m_ago = (v >= zc).fillna(False).to_numpy()
        mask = m_inh | m_ago
        hit_dir = np.where(m_inh, "抑制剂", np.where(m_ago, "激动剂", ""))
    elif rule.mode == "zscore":
        col = "z_score" if "z_score" in out.columns else "robust_z"
        v = out[col]
        mask = (v <= rule.zscore_cut) if rule.direction == "down" else (v >= -rule.zscore_cut)
        mask = mask.fillna(False).values
    elif rule.mode == "bscore":
        v = out["b_score"] if "b_score" in out.columns else pd.Series(np.nan, index=out.index)
        mask = (v <= rule.bscore_cut) if rule.direction == "down" else (v >= -rule.bscore_cut)
        mask = mask.fillna(False).values
    elif rule.mode == "inhibition":
        v = out["inhibition_pct"]
        mask = (v >= rule.inhibition_cut) if rule.direction == "down" else (v <= rule.inhibition_cut)
        mask = mask.fillna(False).values
    elif rule.mode == "negonly":
        # 仅用阴性对照归一化的抑制率（inhibition_neg_pct）
        v = out["inhibition_neg_pct"] if "inhibition_neg_pct" in out.columns \
            else pd.Series(np.nan, index=out.index)
        mask = (v >= rule.inhibition_cut) if rule.direction == "down" else (v <= rule.inhibition_cut)
        mask = mask.fillna(False).values
    elif rule.mode == "mad":
        col = "robust_z"
        if col not in out.columns:
            out = add_robust_z(out, value_col)
        v = out[col]
        mask = (v <= -rule.mad_k) if rule.direction == "down" else (v >= rule.mad_k)
        mask = mask.fillna(False).values
    else:
        mask = np.zeros(len(out), dtype=bool)

    out["is_hit"] = np.asarray(mask, dtype=bool) & (out["status"] == "Sample").values
    # 命中方向：双向模式记录两端；单方向模式统一标注该端
    if rule.mode in ("both", "zboth"):
        out["hit_direction"] = np.where(out["is_hit"].to_numpy(),
                                        np.asarray(hit_dir, dtype=object), "")
    else:
        label = "激动剂" if str(rule.direction).lower().startswith("u") else "抑制剂"
        out["hit_direction"] = np.where(out["is_hit"].to_numpy(), label, "")
    return out


def threshold_sweep(df: pd.DataFrame, rule: HitRule,
                    value_col: str = "value") -> pd.DataFrame:
    """扫描阈值，给出「阈值 → 命中数」曲线，辅助定阈值。

    threshold 列一律填**实际用于判定的阈值**（与 describe() 口径一致）：
    up 方向 z-score / B-score 内部取 -cut，这里就填正值，避免曲线横轴反向。
    双向模式有两个阈值，无法用单条曲线表达，返回空表。
    """
    if rule.mode == "both":
        return pd.DataFrame(columns=["threshold", "n_hits"])
    if rule.mode == "zboth":
        rows = []
        for t in np.arange(0.5, 6.01, 0.25):
            r = HitRule(**{**asdict(rule), "both_ago_z": float(t)})
            n = int(call_hits(df, r, value_col)["is_hit"].sum())
            rows.append({"threshold": float(t), "n_hits": n})
        return pd.DataFrame(rows)
    rows = []
    up = rule.direction != "down"
    if rule.mode in ("zscore", "bscore"):
        key = "zscore_cut" if rule.mode == "zscore" else "bscore_cut"
        # down: 判定 cut（-6..-0.5）；up: 判定 -cut（0.5..6）
        grid = np.arange(0.5, 6.01, 0.25)
        for t in grid:
            r = HitRule(**{**asdict(rule), key: float(-t if up else t)})
            n = int(call_hits(df, r, value_col)["is_hit"].sum())
            rows.append({"threshold": float(t if up else -t), "n_hits": n})
        rows.sort(key=lambda r: r["threshold"])
    elif rule.mode == "inhibition":
        # down: 抑制率 >= t；up: 激活率 >= t（内部 inhibition_cut = 100 - t）
        grid = np.arange(10, 95, 2.5)
        for t in grid:
            r = HitRule(**{**asdict(rule),
                           "inhibition_cut": float(100.0 - t if up else t)})
            n = int(call_hits(df, r, value_col)["is_hit"].sum())
            rows.append({"threshold": float(t), "n_hits": n})
    elif rule.mode == "negonly":
        grid = np.arange(10, 95, 2.5)
        for t in grid:
            r = HitRule(**{**asdict(rule),
                           "inhibition_cut": float(100.0 - t if up else t)})
            n = int(call_hits(df, r, value_col)["is_hit"].sum())
            rows.append({"threshold": float(t), "n_hits": n})
    elif rule.mode == "mad":
        grid = np.arange(1, 8, 0.25)
        for k in grid:
            r = HitRule(**{**asdict(rule), "mad_k": float(k)})
            n = int(call_hits(df, r, value_col)["is_hit"].sum())
            rows.append({"threshold": float(k if up else -k), "n_hits": n})
        rows.sort(key=lambda r: r["threshold"])
    return pd.DataFrame(rows)
