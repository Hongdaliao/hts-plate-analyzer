# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from pathlib import Path

import openpyxl

from htscore import hits as H
from htscore import pipeline as PL


def test_library_mapping_excel_export_and_bilingual_reports(tmp_path: Path, demo_dir: Path) -> None:
    outdir = tmp_path / "out_library"
    cfg = PL.RunConfig(
        outdir=str(outdir),
        library_path=str(demo_dir / "demo_library.csv"),
        mapping={"demo_96": "LIB96"},
        report_lang="both",
        hit_rule=H.HitRule(mode="both", both_inh_cut=50.0, both_ago_z=2.5),
        do_3d=False, do_pca=False, do_frag=False, do_cluster=False,
        do_bscore=False, do_pains=False, excel_export=True,
    )
    res = PL.run(cfg, [str(demo_dir / "demo_96.csv")])

    df = res["all_df"]
    assert len(df) == 96
    assert (df["compound_id"].astype(str).str.startswith("SYN-96-")).all()
    assert (df["smiles"].astype(str).str.len() > 0).all()
    assert res["summary_html_en"] and Path(res["summary_html_en"]).is_file()
    assert len(res["plate_htmls_en"]) == 1

    assert res["excel"] and Path(res["excel"]).is_file()
    wb = openpyxl.load_workbook(res["excel"], read_only=True)
    try:
        assert len(wb.sheetnames) >= 3
        assert any("公式" in name or "说明" in name for name in wb.sheetnames)
    finally:
        wb.close()

    # Both language reports and the bundled JS templates use neutral wording.
    combined = (outdir / "summary.html").read_text(encoding="utf-8")
    combined += (outdir / "summary_EN.html").read_text(encoding="utf-8")
    for old in ("内" + "部存档简版", "仅限" + "授权范围传阅", "禁止" + "复制与外发",
                "authorized " + "circulation only",
                "no copying " + "or external distribution"):
        assert old not in combined


def test_source_templates_have_no_removed_internal_wording() -> None:
    root = Path(__file__).resolve().parents[1]
    forbidden = (
        "内部存" + "档简版",
        "仅限授" + "权范围传阅",
        "禁止复" + "制与外发",
        "authorized " + "circulation only",
    )
    for folder in ("htscore", "client"):
        for path in (root / folder).rglob("*.py"):
            if "_vendor" in path.parts:
                continue
            text = path.read_text(encoding="utf-8-sig")
            for phrase in forbidden:
                assert phrase not in text, (path.relative_to(root), phrase)
