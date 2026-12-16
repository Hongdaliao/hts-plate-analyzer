# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""会话状态：界面各步骤共享的数据，不依赖任何 UI 框架。"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from htscore import compound_map as cm
from htscore import hits as H
from htscore import layout as L
from htscore import plate_parser as P

PLATE_EXTS = (".csv", ".txt", ".xlsx", ".xls")
_RX = re.compile(r"\.(csv|txt|xlsx|xls)$", re.I)


def list_plate_files(folder: str) -> List[str]:
    """列出文件夹里可解析的板文件（按文件名自然顺序）。"""
    if not folder or not os.path.isdir(folder):
        return []
    files = [os.path.join(folder, f) for f in os.listdir(folder) if _RX.search(f)]
    return sorted(files, key=lambda p: P.plate_id_sort_key(os.path.basename(p)))


@dataclass
class Session:
    """一次分析会话的全部输入。界面只负责往里填，运行线程只负责读。"""

    # ① 导入
    folder: str = ""
    file_paths: List[str] = field(default_factory=list)
    plates: List = field(default_factory=list)          # List[htscore.plate_parser.Plate]
    parse_errors: List[str] = field(default_factory=list)
    dup_info: List = field(default_factory=list)

    # ② 布局
    layout_mode: str = "colrule"                        # colrule | welllist | file | autoctrl
    layout_cfg: Dict = field(default_factory=lambda: {
        "pos_cols": [1, 2], "neg_cols": [23, 24], "blank_cols": []})

    # ③ 化合物库
    lib_path: Optional[str] = None
    lib_raw: Optional[pd.DataFrame] = None
    lib_colmap: Optional[dict] = None
    lib: Optional[pd.DataFrame] = None
    lib_plates: List[str] = field(default_factory=list)
    mapping: Dict[str, str] = field(default_factory=dict)

    # ④ 规则
    robust: bool = False
    formulas: List[tuple] = field(default_factory=list)
    hit_rule: H.HitRule = field(default_factory=H.HitRule)

    # ⑤ 输出选项
    outdir: str = ""
    make_zip: bool = True
    self_contained: bool = True
    do_3d: bool = True
    do_pca: bool = True
    max_2d: int = 0
    max_3d: int = 0
    pca_bg: int = 6000
    frag_struct: int = 0
    enrich_bg: int = 6000
    do_frag: bool = True
    frag_modes: str = "both"
    frag_min_hit: int = 2
    report_lang: str = "zh"
    qc_show_warnings: bool = False
    do_bscore: bool = True
    do_pains: bool = True
    do_cluster: bool = True
    cluster_cutoff: float = 0.4

    # 运行结果
    result: Optional[dict] = None

    # ------------------------------------------------------------ 派生信息
    @property
    def n_rows(self) -> int:
        return self.plates[0].n_rows if self.plates else 16

    @property
    def n_cols(self) -> int:
        return self.plates[0].n_cols if self.plates else 24

    @property
    def plate_ids(self) -> List[str]:
        """按文件名自然顺序排列的板 id（与报告顺序一致）。"""
        return sorted([str(p.plate_id) for p in self.plates], key=P.plate_id_sort_key)

    def status_map(self, plate=None):
        """按当前布局配置生成孔位状态表；配置非法时抛异常，由界面提示。

        autoctrl（按板自动判定）是逐块板计算的，需要传入具体某块板；
        不传时取第一块（界面预览用）。
        """
        if self.layout_mode == "autoctrl":
            plate = plate or (self.plates[0] if self.plates else None)
            if plate is None:
                return {}
            return L.status_from_autoctrl(plate.matrix, self.layout_cfg)
        return L.build_status_map(self.layout_mode, self.n_rows, self.n_cols,
                                  self.layout_cfg)

    def plate_by_id(self, pid: str):
        for p in self.plates:
            if str(p.plate_id) == str(pid):
                return p
        return None

    def guess_lib_columns(self) -> dict:
        if self.lib_raw is None:
            return {}
        return cm.guess_columns(self.lib_raw)

    def load_library(self) -> pd.DataFrame:
        """按当前列映射重新解析化合物库。"""
        self.lib = cm.load_library(self.lib_path, self.lib_colmap)
        self.lib_plates = cm.library_plates(self.lib)
        return self.lib

    def suggest_mapping(self, how: str = "order") -> Dict[str, str]:
        if not (self.plates and self.lib_plates):
            return {}
        pids = self.plate_ids
        if how == "number":
            self.mapping = dict(cm.suggest_by_number(pids, self.lib_plates))
        else:
            self.mapping = dict(cm.suggest_by_order(pids, self.lib_plates))
        return self.mapping

    def reset_plates(self):
        self.plates = []
        self.parse_errors = []
        self.dup_info = []
        self.mapping = {}
        self.result = None
