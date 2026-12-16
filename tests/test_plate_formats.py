# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from examples.generate_demo_data import SPECS, write_plate_csv
from htscore import hits as H
from htscore import layout as L
from htscore import pipeline as PL
from htscore import plate_parser as P


@pytest.mark.parametrize("tag", list(SPECS))
def test_parse_shape_and_default_control_columns(tmp_path: Path, tag: str) -> None:
    n_rows, n_cols, pos, neg = SPECS[tag]
    path = write_plate_csv(tmp_path / f"demo_{tag}.csv", tag)
    plate = P.parse_plate_file(str(path))
    assert plate.matrix.shape == (n_rows, n_cols)
    assert plate.plate_format == n_rows * n_cols

    dpos, dneg, dctrl = L.default_control_cols(n_cols)
    assert dpos == pos and dneg == neg
    assert dctrl == sorted(pos + neg)

    smap = L.build_status_map("colrule", n_rows, n_cols,
                              L.default_layout_cfg(n_rows, n_cols))
    counts = pd.Series(list(smap.values())).value_counts().to_dict()
    assert counts["Positive"] == len(pos) * n_rows
    assert counts["Negative"] == len(neg) * n_rows
    if tag == "1536":
        assert "AF48" in smap


@pytest.mark.parametrize("tag", list(SPECS))
def test_default_and_autoctrl_layouts_follow_plate_format(tmp_path: Path, tag: str) -> None:
    n_rows, n_cols, pos, neg = SPECS[tag]
    path = write_plate_csv(tmp_path / f"demo_{tag}.csv", tag)
    plates = [P.parse_plate_file(str(path))]

    tidy = PL.build_tidy(plates, PL.RunConfig())
    counts = tidy["status"].value_counts().to_dict()
    assert len(tidy) == n_rows * n_cols
    assert counts["Positive"] == len(pos) * n_rows
    assert counts["Negative"] == len(neg) * n_rows

    auto = PL.build_tidy(plates, PL.RunConfig(layout_mode="autoctrl", layout_cfg={}))
    auto_counts = auto["status"].value_counts().to_dict()
    assert auto_counts["Positive"] == len(pos) * n_rows
    assert auto_counts["Negative"] == len(neg) * n_rows


@pytest.mark.parametrize("tag", list(SPECS))
def test_pipeline_reports_and_bidirectional_hits(tmp_path: Path, tag: str) -> None:
    n_rows, n_cols, _pos, _neg = SPECS[tag]
    path = write_plate_csv(tmp_path / f"demo_{tag}.csv", tag)
    outdir = tmp_path / f"out_{tag}"
    cfg = PL.RunConfig(
        outdir=str(outdir),
        hit_rule=H.HitRule(mode="both", both_inh_cut=50.0, both_ago_z=2.5),
        do_3d=False, do_pca=False, do_frag=False, do_cluster=False,
        do_bscore=False, do_pains=False, excel_export=False,
    )
    res = PL.run(cfg, [str(path)])
    df, qc, hits = res["all_df"], res["qc_df"], res["hits_df"]
    assert len(df) == n_rows * n_cols
    assert set(df["status"]) == {"Positive", "Negative", "Sample"}
    assert len(qc) == 1
    assert qc["Z_prime"].iloc[0] > 0.5
    assert len(hits) == 2, hits[["well", "hit_direction"]]
    directions = set(hits["hit_direction"])
    assert directions == {"抑制剂", "激动剂"}
    summary = outdir / "summary.html"
    assert summary.is_file()
    html = summary.read_text(encoding="utf-8")
    assert f"{tag} 孔板检测" in html
    for filename in ("index.html", "all_wells.csv", "qc_summary.csv", "hits.csv"):
        assert (outdir / filename).is_file(), filename
    assert res["plate_htmls"], "per-plate HTML reports were not produced"


def test_two_sided_z_mode_flags_both_directions(tmp_path: Path) -> None:
    path = write_plate_csv(tmp_path / "demo_96.csv", "96")
    cfg = PL.RunConfig(
        outdir=str(tmp_path / "out_z"),
        hit_rule=H.HitRule(mode="zboth", both_ago_z=2.5),
        do_3d=False, do_pca=False, do_frag=False, do_cluster=False,
        do_bscore=False, do_pains=False, excel_export=False,
    )
    res = PL.run(cfg, [str(path)])
    hits = res["hits_df"]
    assert set(hits["hit_direction"]) == {"抑制剂", "激动剂"}
    assert hits["z_abs"].notna().all()
    assert len(hits) == 2
