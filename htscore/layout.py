# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""板布局 / 对照孔位定义。

四种模式（支持 96 / 384 / 1536 等任意行列板型，默认对照列随板宽自动推导）：
  1. colrule  按列区间划分（384: 1-2=Positive, 23-24=Negative；
              1536: 1-2 / 47-48；96: 1 / 12；其余为 Sample）
  2. welllist 显式孔位列表，如 "A1,A2,B1" 支持区间 "A1:P2"（1536 可写 A1:AF48）
  3. file     上传 layout 表（CSV/Excel），需含 Well 与 Status 列
  4. autoctrl 按板自动判定：每块板用自己的样品中位值判断对照列里的孔是阳性还是阴性
              （候选对照列默认同 colrule；明显低于中位值→Positive，与中位值相近→Negative）

输出统一为长表 status：Sample / Positive / Negative / Reference / Blank
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

VALID_STATUS = ["Sample", "Positive", "Negative", "Reference", "Blank", "Excluded"]
_STATUS_ALIAS = {
    "sample": "Sample", "s": "Sample", "cmpd": "Sample", "compound": "Sample",
    "positive": "Positive", "pos": "Positive", "p": "Positive",
    "negative": "Negative", "neg": "Negative", "n": "Negative",
    "reference": "Reference", "ref": "Reference",
    "blank": "Blank", "b": "Blank", "empty": "Blank",
    "excluded": "Excluded", "ex": "Excluded",
}

_WELL_RE = re.compile(r"^\s*([A-Za-z]{1,3})\s*(\d{1,3})\s*$")


def row_label(index: int) -> str:
    """0-based 行号 → 孔板行字母：0→A, 25→Z, 26→AA, 31→AF, 52→BA。"""
    n = int(index) + 1
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def default_control_cols(n_cols: int):
    """按板宽推导默认 (阳性列, 阴性列, 候选对照列)。

    96(12列): 1 / 12；384(24列): 1-2 / 23-24；1536(48列): 1-2 / 47-48。
    其它板宽沿用同一思路：宽板两端各两列，窄板两端各一列。
    """
    n = max(1, int(n_cols))
    if n == 1:
        pos = neg = [1]
    elif n <= 12:
        pos, neg = [1], [n]
    else:
        pos = [1, 2] if n >= 4 else [1]
        neg = [n - 1, n] if n >= 4 else [n]
    return pos, neg, sorted(set(pos + neg))


def default_layout_cfg(n_rows: int, n_cols: int) -> dict:
    """给一块板生成完整的默认布局配置（界面与程序化调用共用）。"""
    pos, neg, ctrl = default_control_cols(n_cols)
    return {
        "pos_cols": pos,
        "neg_cols": neg,
        "blank_cols": [],
        "pos_wells": ",".join(str(c) for c in pos),
        "neg_wells": ",".join(str(c) for c in neg),
        "blank_wells": "",
        "ref_wells": "",
        "ctrl_cols": ctrl,
        "pos_ratio": CTRL_POS_RATIO_DEFAULT,
        "_auto_for": f"{int(n_rows)}x{int(n_cols)}",
    }


def normalize_status(x) -> Optional[str]:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    s = str(x).strip().lower()
    if not s or s in ("nan", "-", "--", "none"):
        return None
    return _STATUS_ALIAS.get(s, str(x).strip().capitalize())


def well_to_rowcol(well: str):
    m = _WELL_RE.match(str(well))
    if not m:
        return None
    return m.group(1).upper(), int(m.group(2))


def expand_well_spec(spec: str, n_rows: int = 16, n_cols: int = 24) -> List[str]:
    """解析孔位表达式。

    支持：
      A1            单孔
      A1,A2,B3      逗号分隔
      A1:P3         矩形区间（含端点）
      1-2 / 1:2     整列（所有行）
      A / A:P       整行（所有列）
      P23-P24       混合
    """
    if spec is None:
        return []
    out: List[str] = []
    letters = [row_label(i) for i in range(n_rows)]
    cols = list(range(1, n_cols + 1))

    for token in re.split(r"[;,\s]+", str(spec).strip()):
        token = token.strip()
        if not token:
            continue
        if ":" in token or "-" in token:
            sep = ":" if ":" in token else "-"
            a, b = token.split(sep, 1)
            a, b = a.strip(), b.strip()
            ra, ca = _split_rc(a)
            rb, cb = _split_rc(b)
            if ra is not None and rb is not None and ca is None and cb is None:
                rows = letters[letters.index(ra): letters.index(rb) + 1]
                out += [f"{r}{c}" for r in rows for c in cols]
            elif ca is not None and cb is not None and ra is None and rb is None:
                out += [f"{r}{c}" for r in letters for c in range(ca, cb + 1)]
            elif ra is not None and rb is not None and ca is not None and cb is not None:
                rows = letters[letters.index(ra): letters.index(rb) + 1]
                out += [f"{r}{c}" for r in rows for c in range(ca, cb + 1)]
            else:
                out += [a, b]
        else:
            r, c = _split_rc(token)
            if r is not None and c is None:
                out += [f"{r}{x}" for x in cols]
            elif c is not None and r is None:
                out += [f"{x}{c}" for x in letters]
            else:
                out.append(f"{r}{c}" if r and c else token)
    # 去重保序
    seen, uniq = set(), []
    for w in out:
        if w not in seen:
            seen.add(w)
            uniq.append(w)
    return uniq


def _split_rc(tok: str):
    m = _WELL_RE.match(tok)
    if m:
        return m.group(1).upper(), int(m.group(2))
    if re.match(r"^[A-Za-z]{1,3}$", tok):
        return tok.upper(), None
    if re.match(r"^\d{1,3}$", tok):
        return None, int(tok)
    return None, None


def status_from_colrule(n_rows: int, n_cols: int,
                        pos_cols: Sequence[int] = (1, 2),
                        neg_cols: Sequence[int] = (23, 24),
                        blank_cols: Sequence[int] = ()) -> Dict[str, str]:
    pos = set(int(c) for c in pos_cols)
    neg = set(int(c) for c in neg_cols)
    blk = set(int(c) for c in blank_cols)
    out = {}
    for i in range(n_rows):
        r = row_label(i)
        for c in range(1, n_cols + 1):
            if c in pos:
                out[f"{r}{c}"] = "Positive"
            elif c in neg:
                out[f"{r}{c}"] = "Negative"
            elif c in blk:
                out[f"{r}{c}"] = "Blank"
            else:
                out[f"{r}{c}"] = "Sample"
    return out


def status_from_wellspec(pos_spec: str, neg_spec: str,
                         blank_spec: str = "", ref_spec: str = "",
                         n_rows: int = 16, n_cols: int = 24) -> Dict[str, str]:
    out = {f"{row_label(i)}{c}": "Sample"
           for i in range(n_rows) for c in range(1, n_cols + 1)}
    for spec, status in ((pos_spec, "Positive"), (neg_spec, "Negative"),
                         (blank_spec, "Blank"), (ref_spec, "Reference")):
        for w in expand_well_spec(spec, n_rows, n_cols):
            w = w.upper()
            if w in out:
                out[w] = status
    return out


def status_from_layout_file(path_or_file, well_col: Optional[str] = None,
                            status_col: Optional[str] = None,
                            sheet_name=0) -> Dict[str, str]:
    if str(path_or_file).lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(path_or_file, sheet_name=sheet_name)
    else:
        df = pd.read_csv(path_or_file)
    if well_col is None:
        well_col = next((c for c in df.columns if str(c).strip().lower() == "well"), df.columns[0])
    if status_col is None:
        status_col = next((c for c in df.columns
                           if str(c).strip().lower() in ("status", "type", "group")), None)
    if status_col is None:
        raise ValueError("layout 文件中找不到 Status 列")
    out = {}
    for w, s in zip(df[well_col], df[status_col]):
        st = normalize_status(s)
        if st is None:
            continue
        rc = well_to_rowcol(w)
        if rc is None:
            continue
        out[f"{rc[0]}{rc[1]}"] = st
    return out


CTRL_COLS_DEFAULT = (1, 2, 23, 24)
CTRL_POS_RATIO_DEFAULT = 0.5


def parse_cols(spec) -> List[int]:
    """解析列号表达式："1,2,23,24" / "1,2,23-24" / "1 2 23 24" → [1, 2, 23, 24]"""
    if spec is None:
        return []
    if isinstance(spec, (list, tuple, set)):
        return sorted({int(c) for c in spec if str(c).strip().isdigit()})
    out: List[int] = []
    for tok in re.split(r"[;,、\s]+", str(spec).strip()):
        if not tok:
            continue
        m = re.match(r"^(\d{1,3})\s*[-:]\s*(\d{1,3})$", tok)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out += list(range(min(a, b), max(a, b) + 1))
        elif tok.isdigit():
            out.append(int(tok))
    return sorted({c for c in out if c >= 1})


def status_from_autoctrl(matrix: pd.DataFrame, cfg: Optional[dict] = None) -> Dict[str, str]:
    """按「每块板自己的样品中位值」自动判定对照孔（逐板独立）。

    规则：
      1. 样品孔 = 候选对照列以外的孔，取这些孔读数的中位值 m；
      2. 候选对照列（按板宽推导：96→1/12，384→1/2/23/24，1536→1/2/47/48）内逐个孔判断：
             读数 <  m × pos_ratio  → Positive（明显偏低，完全抑制）
             读数 >= m × pos_ratio  → Negative（与中位值相近，未受抑制）
      3. 候选列以外的孔 → Sample；读数为空的孔 → Excluded

    matrix : 该板读数矩阵（行索引=行字母，列索引=列号，值=读数）
    cfg    : {"ctrl_cols": "1,2,47,48" 或 [1,2,47,48], "pos_ratio": 0.5}
             不填 ctrl_cols 时按 matrix 的列数自动推导默认候选对照列
    """
    cfg = dict(cfg or {})
    raw_ctrl = cfg.get("ctrl_cols")
    if raw_ctrl in (None, "", [], ()):
        raw_ctrl = default_control_cols(matrix.shape[1])[2]
    ctrl_cols = set(parse_cols(raw_ctrl))
    ratio = cfg.get("pos_ratio", CTRL_POS_RATIO_DEFAULT)
    try:
        ratio = float(ratio)
    except (TypeError, ValueError):
        ratio = CTRL_POS_RATIO_DEFAULT
    ratio = min(max(ratio, 0.01), 0.999)

    rows = [str(r) for r in matrix.index]
    cols = [int(c) for c in matrix.columns]
    if not rows or not cols:
        return {}

    sample_cols = [c for c in cols if c not in ctrl_cols] or cols
    sample_vals = pd.to_numeric(
        pd.Series(matrix[sample_cols].to_numpy(dtype=float).ravel()), errors="coerce"
    ).to_numpy(dtype=float)
    sample_vals = sample_vals[np.isfinite(sample_vals)]
    if sample_vals.size == 0:
        raise ValueError("按板自动判定需要每块板都有可读数值，但该板读数全为空")
    median = float(np.median(sample_vals))
    threshold = median * ratio

    data = matrix.to_numpy(dtype=float)
    out: Dict[str, str] = {}
    for i, r in enumerate(rows):
        for j, c in enumerate(cols):
            well = f"{r}{c}"
            if c not in ctrl_cols:
                out[well] = "Sample"
                continue
            v = data[i, j]
            if not np.isfinite(v):
                out[well] = "Excluded"
            elif v < threshold:
                out[well] = "Positive"
            else:
                out[well] = "Negative"
    return out


def build_status_map(mode: str, n_rows: int, n_cols: int, cfg: dict) -> Dict[str, str]:
    """按模式生成 well -> status 映射（整批共用一张表）。"""
    if mode == "colrule":
        dpos, dneg, _ = default_control_cols(n_cols)
        return status_from_colrule(n_rows, n_cols,
                                   cfg.get("pos_cols", dpos),
                                   cfg.get("neg_cols", dneg),
                                   cfg.get("blank_cols", []))
    if mode == "welllist":
        return status_from_wellspec(cfg.get("pos_wells", ""), cfg.get("neg_wells", ""),
                                    cfg.get("blank_wells", ""), cfg.get("ref_wells", ""),
                                    n_rows, n_cols)
    if mode == "file":
        path = cfg.get("path") or cfg.get("layout_file") or cfg.get("file")
        if not path:
            raise ValueError(
                "「上传 layout 文件」模式需要先选一个 layout 文件（含 Well 与 Status 列）。"
                "要么上传文件，要么改用「按列区间 / 按孔位列表」定义对照。")
        return status_from_layout_file(path,
                                       cfg.get("well_col"), cfg.get("status_col"),
                                       cfg.get("sheet_name", 0))
    if mode == "autoctrl":
        raise ValueError(
            "「按板自动判定」是逐块板计算的，不能生成整批共用的一张对照表；"
            "请把 layout_mode 设为 autoctrl，由流水线对每块板调用 status_from_autoctrl。")
    raise ValueError(f"未知的布局模式: {mode}")


def attach_status(tidy: pd.DataFrame, status_map: Dict[str, str]) -> pd.DataFrame:
    df = tidy.copy()
    df["status"] = df["well"].map(lambda w: status_map.get(str(w).upper(), "Sample"))
    return df
