# -*- coding: utf-8 -*-
# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""
双向命中整理（抑制剂端 + 激动剂端）
==================================
适用于旧版输出目录（只按一个方向判定命中）的后处理；c4.3 及之后也可以直接在
客户端选择双向命中模式。用法：

1) 一次运行取并集（第④步「自定义表达式」）：
   (inhibition_pct >= 50) | (z_score >= 2.5)
   运行结束后对输出目录执行：
       python tools/reconcile_bidirectional_hits.py <输出目录>

2) 跑两遍（一遍抑制剂、一遍激动剂），各自输出目录一并传入：
       python tools/reconcile_bidirectional_hits.py <抑制剂输出目录> <激动剂输出目录>

产物（写在第一个目录下）：
   双向命中.csv          每个命中孔一行，带「方向」列
   双向命中_按板汇总.csv  每块板两端的命中数

阈值可用参数覆盖：
   --inh 50     抑制剂端：inhibition_pct >= 该值
   --ago 2.5    激动剂端：z_score >= 该值
"""
from __future__ import annotations

import argparse
import os
import sys

import pandas as pd

DIRECTION_INH = "抑制剂"
DIRECTION_AGO = "激动剂"


def load_hits(folder: str) -> pd.DataFrame:
    path = os.path.join(folder, "hits.csv")
    if not os.path.isfile(path):
        sys.exit(f"目录里找不到 hits.csv: {folder}")
    df = pd.read_csv(path, encoding="utf-8-sig")
    df["__source"] = folder
    return df


def label_hits(df: pd.DataFrame, inh_cut: float, ago_cut: float) -> pd.DataFrame:
    out = df.copy()
    has_inh = "inhibition_pct" in out.columns
    has_z = "z_score" in out.columns
    if not has_inh or not has_z:
        sys.exit("hits.csv 缺少 inhibition_pct / z_score 列，无法区分两端")

    is_inh = pd.to_numeric(out["inhibition_pct"], errors="coerce") >= inh_cut
    is_ago = pd.to_numeric(out["z_score"], errors="coerce") >= ago_cut
    out["方向"] = ""
    out.loc[is_inh, "方向"] = DIRECTION_INH
    out.loc[is_ago & ~is_inh, "方向"] = DIRECTION_AGO
    out = out[out["方向"] != ""].copy()

    # 该端的强度：抑制剂看抑制率，激动剂看 z-score
    strength = pd.to_numeric(out["inhibition_pct"], errors="coerce")
    z = pd.to_numeric(out["z_score"], errors="coerce")
    out["判定强度"] = strength.where(out["方向"] == DIRECTION_INH, z)
    return out


def main():
    ap = argparse.ArgumentParser(description="把两端命中整理成一张表")
    ap.add_argument("folders", nargs="+", help="输出目录（1 个或 2 个）")
    ap.add_argument("--inh", type=float, default=50.0, help="抑制剂阈值：inhibition_pct >= 该值")
    ap.add_argument("--ago", type=float, default=2.5, help="激动剂阈值：z_score >= 该值")
    args = ap.parse_args()

    frames = [load_hits(f) for f in args.folders]
    df = pd.concat(frames, ignore_index=True, sort=False)
    df = label_hits(df, args.inh, args.ago)

    key = ["plate_id", "well"]
    for k in key:
        if k not in df.columns:
            sys.exit(f"hits.csv 缺少 {k} 列")
    # 同一孔出现多次（两遍跑）时，保留判定强度更高的那行
    df = df.sort_values("判定强度", ascending=False).drop_duplicates(subset=key, keep="first")
    df = df.sort_values(["plate_id", "方向", "判定强度"], ascending=[True, True, False])

    show = [c for c in ("plate_id", "well", "row", "col", "value", "inhibition_pct",
                        "activity_pct", "z_score", "方向", "判定强度")
            if c in df.columns]
    outdir = args.folders[0]
    p1 = os.path.join(outdir, "双向命中.csv")
    df[show].to_csv(p1, index=False, encoding="utf-8-sig")

    per = (df.groupby(["plate_id", "方向"]).size()
             .unstack(fill_value=0)
             .reindex(columns=[DIRECTION_INH, DIRECTION_AGO], fill_value=0)
             .reset_index())
    per["合计"] = per[DIRECTION_INH] + per[DIRECTION_AGO]
    p2 = os.path.join(outdir, "双向命中_按板汇总.csv")
    per.to_csv(p2, index=False, encoding="utf-8-sig")

    print(f"抑制剂端 (inhibition_pct >= {args.inh}): {int((df['方向'] == DIRECTION_INH).sum())} 孔")
    print(f"激动剂端 (z_score >= {args.ago}):       {int((df['方向'] == DIRECTION_AGO).sum())} 孔")
    print(f"合计: {len(df)} 孔，覆盖 {df['plate_id'].nunique()} 块板")
    print(f"\n已写出：\n  {p1}\n  {p2}")


if __name__ == "__main__":
    main()
