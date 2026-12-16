# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""化合物库加载与「板文件 ↔ 库板」配对。"""
from __future__ import annotations

import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

DEFAULT_COL_GUESSES = {
    "plate": ["plate", "plate_id", "plateid", "library_plate", "source_plate", "板号"],
    "well": ["well", "position", "孔位"],
    "compound_id": ["compound_id", "compoundid", "id", "cmpd_id", "化合物编号"],
    "smiles": ["smiles", "canonical_smiles", "structure"],
    "name": ["compound name", "name", "compound_name", "名称"],
    "lib_name": ["lib_name", "library", "library_name"],
    "secname": ["secname", "sec_name", "second_name"],
}


def guess_columns(df: pd.DataFrame) -> Dict[str, Optional[str]]:
    lower = {str(c).strip().lower(): c for c in df.columns}
    out = {}
    for key, cands in DEFAULT_COL_GUESSES.items():
        found = None
        for c in cands:
            if c in lower:
                found = lower[c]
                break
        out[key] = found
    return out


def load_library(path_or_file, colmap: Optional[Dict[str, str]] = None) -> pd.DataFrame:
    if str(getattr(path_or_file, "name", path_or_file)).lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(path_or_file)
    else:
        df = pd.read_csv(path_or_file)
    if colmap is None:
        colmap = guess_columns(df)
    colmap = {k: v for k, v in colmap.items() if v}
    if "well" not in colmap:
        raise ValueError("化合物库中找不到 Well 列")
    if "plate" not in colmap:
        df = df.assign(_plate="LIB")
        colmap["plate"] = "_plate"

    out = pd.DataFrame({
        "lib_plate": df[colmap["plate"]].astype(str).str.strip(),
        "well": df[colmap["well"]].astype(str).str.strip().str.upper(),
    })
    out["compound_id"] = df[colmap["compound_id"]].astype(str) if colmap.get("compound_id") else ""
    out["smiles"] = df[colmap["smiles"]].astype(str) if colmap.get("smiles") else ""
    for extra in ("name", "lib_name", "secname"):
        if colmap.get(extra):
            out[extra] = df[colmap[extra]].astype(str)
        else:
            out[extra] = ""
    return out.drop_duplicates(subset=["lib_plate", "well"]).reset_index(drop=True)


def library_plates(lib: pd.DataFrame) -> List[str]:
    return sorted(lib["lib_plate"].unique(), key=_lib_sort_key)


def _lib_sort_key(p: str):
    nums = re.findall(r"\d+", str(p))
    return (0, tuple(int(n) for n in nums), str(p)) if nums else (1, (), str(p))


def suggest_by_order(plate_ids: List[str], lib_plates: List[str]) -> List[Tuple[str, Optional[str]]]:
    """按各自的自然序一一配对（数据里已验证排序第 54 个 = plate54）。"""
    pairs = []
    for i, pid in enumerate(plate_ids):
        pairs.append((pid, lib_plates[i] if i < len(lib_plates) else None))
    return pairs


def suggest_by_number(plate_ids: List[str], lib_plates: List[str]) -> List[Tuple[str, Optional[str]]]:
    """用文件名里的数字去库板名里找同名数字。"""
    lib_by_num = {}
    for p in lib_plates:
        for n in re.findall(r"\d+", str(p)):
            lib_by_num.setdefault(int(n), p)
    pairs = []
    for pid in plate_ids:
        hit = None
        nums = [int(n) for n in re.findall(r"\d+", str(pid))]
        # 优先匹配 "plate54_" 这类显式前缀
        m = re.search(r"plate[_\-]?(\d+)", str(pid), re.I)
        if m and int(m.group(1)) in lib_by_num:
            hit = lib_by_num[int(m.group(1))]
        else:
            for n in nums:
                if n in lib_by_num:
                    hit = lib_by_num[n]
                    break
        pairs.append((pid, hit))
    return pairs


def load_mapping_table(path_or_file) -> Dict[str, str]:
    """读取用户提供的对照表：两列，板文件(或板号) → 库板名。"""
    if str(getattr(path_or_file, "name", path_or_file)).lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(path_or_file)
    else:
        df = pd.read_csv(path_or_file)
    df = df.dropna(how="all")
    if df.shape[1] < 2:
        raise ValueError("对照表至少需要两列")
    a, b = df.columns[0], df.columns[1]
    return {str(x).strip(): str(y).strip()
            for x, y in zip(df[a], df[b]) if pd.notna(x) and pd.notna(y)}


def merge_compounds(tidy: pd.DataFrame, lib: pd.DataFrame,
                    mapping: Dict[str, str]) -> pd.DataFrame:
    """把化合物信息并入板长表。mapping: {检测板ID: 库板名}

    没配对的板一律留空串：若留 NaN，整列会退化成 float64，
    再和库里的 str 列合并会抛
    「You are trying to merge on float64 and str columns」。
    """
    df = tidy.copy()
    mapped = df["plate_id"].map(mapping or {})
    df["lib_plate"] = mapped.astype("object").where(mapped.notna(), "").astype(str)
    if lib is not None and len(lib):
        lib = lib.copy()
        lib["lib_plate"] = lib["lib_plate"].astype(str)
        lib["well"] = lib["well"].astype(str)
        df["well"] = df["well"].astype(str)
        df = df.merge(lib, on=["lib_plate", "well"], how="left")
        # 未匹配到的孔留空串，别在表里显示成 "nan"
        for c in ("compound_id", "smiles", "name", "lib_name", "secname"):
            if c in df.columns:
                df[c] = df[c].fillna("").astype(str)
    else:
        for c in ("compound_id", "smiles", "name", "lib_name", "secname"):
            df[c] = ""
    return df
