# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""酶标仪板读数解析。

支持三种输入格式（板型自动识别，96 / 384 / 1536 等）：
  A. EnVision / PerkinElmer 风格导出：前置若干行元数据，随后是
     `,01,02,...,N` 表头 + `A,<N个数值>` 的 M 行矩阵。同一文件内可能
     重复出现多次矩阵块（校正值 / 原始值 / 占位符），默认取第一个有效块。
     96 板通常为 8×12（A–H × 1–12），384 为 16×24（A–P × 1–24），
     1536 为 32×48（A–AF × 1–48）。
  B. 纯矩阵 CSV：第一列行字母，首行列号。
  C. 长表：含 `Well` 列 + 一个数值列。
"""
from __future__ import annotations

import os
import re
import io
from dataclasses import dataclass, field
from typing import Optional, List, Dict

import numpy as np
import pandas as pd

ROW_LETTERS = [chr(ord("A") + i) for i in range(26)] + [
    f"{chr(ord('A') + i)}{chr(ord('A') + j)}"
    for i in range(26) for j in range(26)
][:32]  # A–Z, AA–AF（覆盖 1536 板 32 行）
_ROW_RE = re.compile(r"^\s*([A-Za-z]{1,3})\s*,")
_MATRIX_HDR_RE = re.compile(r"^\s*,+\s*\d{1,3}\s*,\s*\d{1,3}\s*,")
_LONG_HDR_RE = re.compile(r"\bwell\b", re.I)


@dataclass
class Plate:
    plate_id: str
    source_path: str
    matrix: pd.DataFrame          # index=行字母, columns=列号(int)
    block_titles: List[str] = field(default_factory=list)
    metadata: Dict[str, str] = field(default_factory=dict)

    @property
    def n_rows(self) -> int:
        return self.matrix.shape[0]

    @property
    def n_cols(self) -> int:
        return self.matrix.shape[1]

    @property
    def plate_format(self) -> int:
        return self.n_rows * self.n_cols

    def to_tidy(self) -> pd.DataFrame:
        """长表：plate_id, well, row, col, value"""
        m = self.matrix
        recs = []
        for r in m.index:
            for c in m.columns:
                recs.append((self.plate_id, f"{r}{c}", r, int(c), m.loc[r, c]))
        return pd.DataFrame(recs, columns=["plate_id", "well", "row", "col", "value"])


def _read_text(path_or_file) -> List[str]:
    if hasattr(path_or_file, "read"):
        raw = path_or_file.read()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        return raw.splitlines()
    with open(path_or_file, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read().splitlines()


def _parse_matrix_block(lines: List[str], start: int) -> Optional[tuple]:
    """从 start 行（表头）开始抓取矩阵，返回 (title, DataFrame, next_index)"""
    hdr = lines[start]
    cols = [c.strip() for c in hdr.split(",")[1:]]
    cols = [c for c in cols if c != ""]
    try:
        col_idx = [int(c) for c in cols]
    except ValueError:
        return None

    j = start - 1
    title = ""
    while j >= 0:
        s = lines[j].strip().strip(",").strip()
        if s:
            title = s
            break
        j -= 1

    rows, vals = [], []
    k = start + 1
    while k < len(lines):
        m = _ROW_RE.match(lines[k])
        if not m:
            break
        parts = lines[k].split(",")
        row = m.group(1).upper()
        nums = []
        for c in range(len(col_idx)):
            cell = parts[c + 1].strip() if c + 1 < len(parts) else ""
            cell = cell.strip('"').strip()
            try:
                nums.append(float(cell))
            except ValueError:
                nums.append(np.nan)
        rows.append(row)
        vals.append(nums)
        k += 1

    if len(rows) < 2:
        return None
    df = pd.DataFrame(vals, index=rows, columns=col_idx)
    return title, df, k


def _looks_numeric_matrix(df: pd.DataFrame) -> bool:
    return df.notna().sum().sum() >= 0.5 * df.size


def parse_plate_file(path_or_file, plate_id: Optional[str] = None,
                     block: str = "first") -> Plate:
    """解析单个板文件。

    block: 'first' 取第一个有效数值矩阵块；'all' 时会在 block_titles 里记录全部
           但仍使用第一个全部为数值的块（EnVision 文件里校正块与原始块数值相同）。
    """
    if plate_id is None:
        if hasattr(path_or_file, "name"):
            plate_id = os.path.splitext(os.path.basename(path_or_file.name))[0]
        else:
            plate_id = os.path.splitext(os.path.basename(str(path_or_file)))[0]

    lines = _read_text(path_or_file)

    blocks = []
    for i, line in enumerate(lines):
        if _MATRIX_HDR_RE.match(line):
            got = _parse_matrix_block(lines, i)
            if got:
                blocks.append(got)

    if blocks:
        # 过滤掉占位符块（全为 NaN）
        numeric = [b for b in blocks if _looks_numeric_matrix(b[1])]
        pool = numeric or blocks
        chosen = pool[0]
        meta = {}
        for line in lines[:12]:
            if "=" in line and "," in line:
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 2 and parts[0] and parts[1]:
                    meta[parts[0]] = parts[1]
        return Plate(plate_id=plate_id,
                     source_path=str(getattr(path_or_file, "name", path_or_file)),
                     matrix=chosen[1],
                     block_titles=[b[0] for b in blocks],
                     metadata=meta)

    # 退化为通用表格解析
    text = "\n".join(lines)
    try:
        df = pd.read_csv(io.StringIO(text))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"无法解析 {plate_id}: {exc}") from exc

    well_col = next((c for c in df.columns if str(c).strip().lower() == "well"), None)
    if well_col is not None:
        value_col = _pick_value_column(df, well_col)
        return _plate_from_long(plate_id, str(path_or_file), df, well_col, value_col)

    first = df.columns[0]
    if str(first).strip().upper() in ("", "ROW", "ROW_LETTER") or _ROW_RE.match(str(first)):
        df = df.set_index(first)
        df.columns = [int(re.sub(r"\D", "", str(c)) or i + 1)
                      for i, c in enumerate(df.columns)]
        return Plate(plate_id=plate_id, source_path=str(path_or_file), matrix=df)

    raise ValueError(f"无法识别 {plate_id} 的板格式")


def _pick_value_column(df: pd.DataFrame, well_col: str) -> str:
    for c in df.columns:
        if c == well_col:
            continue
        if pd.api.types.is_numeric_dtype(df[c]) and df[c].notna().sum() > 0:
            return c
    raise ValueError("长表中找不到数值列")


def _plate_from_long(plate_id, source, df, well_col, value_col) -> Plate:
    tmp = df[[well_col, value_col]].copy()
    tmp.columns = ["well", "value"]
    tmp["well"] = tmp["well"].astype(str).str.strip()
    tmp["row"] = tmp["well"].str.extract(r"^([A-Za-z]{1,3})")[0].str.upper()
    tmp["col"] = tmp["well"].str.extract(r"(\d{1,3})$")[0].astype(float)
    tmp = tmp.dropna(subset=["row", "col"])
    tmp["col"] = tmp["col"].astype(int)
    mat = tmp.pivot_table(index="row", columns="col", values="value", aggfunc="mean")
    mat = mat.reindex(sorted(mat.index, key=_row_sort_key))
    return Plate(plate_id=plate_id, source_path=str(source), matrix=mat)


def _row_sort_key(r: str) -> int:
    return sum((ord(ch) - 64) * (26 ** (len(r) - i - 1)) for i, ch in enumerate(r.upper()))


def parse_folder(folder: str, pattern: str = r"\.(csv|txt|xlsx|xls)$") -> List[Plate]:
    rx = re.compile(pattern, re.I)
    out = []
    for name in sorted(os.listdir(folder)):
        if not rx.search(name):
            continue
        try:
            out.append(parse_plate_file(os.path.join(folder, name)))
        except Exception:  # noqa: BLE001
            continue
    return out


def plate_id_sort_key(pid: str):
    """按文件名末尾的实验编号排序（4853 < 4861 < 4925）。

    用「最后一个数字」而非第一个，避免 `plate54_ADP-GLO_4932.csv`
    被前缀里的 54 抢走排序位置。
    """
    nums = re.findall(r"\d+", str(pid))
    last = int(nums[-1]) if nums else -1
    return (last, str(pid))


def matrix_hash(plate: "Plate") -> str:
    import hashlib
    arr = plate.matrix.to_numpy(dtype="float64", copy=False)
    return hashlib.md5(np.ascontiguousarray(arr).tobytes()).hexdigest()


def dedupe(plates: List[Plate]) -> tuple:
    """剔除读数矩阵完全相同的重复板文件，返回 (保留列表, [(被剔除, 保留的)])."""
    seen: Dict[str, str] = {}
    keep, dropped = [], []
    for pl in plates:
        h = matrix_hash(pl)
        if h in seen:
            dropped.append((pl.plate_id, seen[h]))
            continue
        seen[h] = pl.plate_id
        keep.append(pl)
    return keep, dropped


def order_wells(series) -> List[str]:
    """孔位自然序：A1, A2, ... A24, B1 ..."""
    def k(w):
        m = re.match(r"^([A-Za-z]{1,3})(\d{1,3})$", str(w))
        if not m:
            return (999, 999)
        return (_row_sort_key(m.group(1)), int(m.group(2)))
    return sorted(series, key=k)
