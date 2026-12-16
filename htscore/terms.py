# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""命中方向 → 报告术语映射（单一来源）。

down  = 信号降低（抑制）：效应量是**抑制率** inhibition_pct，越高越强，中性值 50%
up    = 信号升高（激活/激动）：效应量是**激活率** activity_pct，越高越强，中性值 100%
        （activity_pct = 100 × (x − pos)/(neg − pos)，阴性对照 = 100，高于 100 即信号升高）
both  = 双向（两端都要）：一条命中可能是抑制剂、也可能是激动剂，
        统一用**带符号的 z-score** 作效应量（负 = 抑制，正 = 激活），按 |z| 排序。

改命中方向时，报告的图表标题、坐标轴、表格列、排序说明都应跟着变，
否则激动剂筛选里满屏"抑制率"会让人误读（抑制率越低反而越强）。
"""
from __future__ import annotations

DOWN = "down"
UP = "up"
BOTH = "both"


def is_up(direction: str) -> bool:
    return str(direction).strip().lower().startswith("u")


def is_both(direction: str) -> bool:
    d = str(direction).strip().lower()
    return d in (BOTH, "two", "two-sided", "twosided", "双", "双向") or d.startswith("bo")


def dir_terms(direction: str = DOWN) -> dict:
    """返回该方向下的一套术语与配套参数。

    键说明：
      effect     效应量名称（抑制率 / 激活率 / z-score）
      effect_col 效应量所在列名
      sort_col   排序用列名（双向模式按 |z| 排序，其余与 effect_col 相同）
      fmt        数值格式：pct=百分比，num=普通数值
      zmid       热图/配色中点
      both       是否双向模式
    """
    if is_both(direction):
        return {
            "up": False,
            "both": True,
            "effect": "z-score",
            "effect_col": "z_score",
            "sort_col": "z_abs",
            "fmt": "num",
            "hit_kind": "命中",
            "dir_label": "双向：抑制（z<0）+ 激活（z>0）",
            "sort_note": "|z-score| 从大到小",
            "stronger": "|z-score| 越大偏离越强",
            "zmid": 0.0,
        }

    up = is_up(direction)
    effect = "激活率" if up else "抑制率"
    return {
        "up": up,
        "both": False,
        "effect": effect,
        "effect_col": "activity_pct" if up else "inhibition_pct",
        "sort_col": "activity_pct" if up else "inhibition_pct",
        "fmt": "pct",
        "hit_kind": "激活剂" if up else "抑制剂",
        "dir_label": "信号升高（激活/激动）" if up else "信号降低（抑制）",
        "sort_note": f"{effect}从高到低",
        "stronger": f"{effect}越高越强",
        "zmid": 100.0 if up else 50.0,
    }


def effect_label(direction: str = DOWN) -> str:
    return dir_terms(direction)["effect"]


def effect_col(direction: str = DOWN) -> str:
    return dir_terms(direction)["effect_col"]


def sort_col(direction: str = DOWN) -> str:
    return dir_terms(direction)["sort_col"]
