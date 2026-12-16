# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import pandas as pd

from htscore import fragments, pains, structures

SMILES = [
    "CC(=O)Oc1ccccc1C(=O)O",
    "Cn1cnc2c1c(=O)n(C)c(=O)n2C",
    "CC(C)Cc1ccc(C(C)C(=O)O)cc1",
    "CC(=O)Nc1ccc(O)cc1",
]


def test_scaffold_and_fragment_extraction() -> None:
    scaf = fragments.murcko(SMILES[0])
    assert scaf and "." not in scaf
    frags = fragments.brics_fragments(SMILES[0])
    assert len(frags) >= 2
    table = fragments.fragment_table(SMILES, "murcko")
    assert len(table) >= 2


def test_pains_annotation_keeps_expected_columns() -> None:
    out = pains.annotate(pd.DataFrame({"compound_id": [f"C{i}" for i in range(len(SMILES))],
                                       "smiles": SMILES}))
    assert "pains_alerts" in out.columns
    assert "n_alerts" in out.columns
    assert len(out) == len(SMILES)
    assert out["n_alerts"].notna().all()


def test_inline_svg_and_vendored_viewer_available() -> None:
    svg = structures.mol_svg(SMILES[0])
    assert svg is not None and "<svg" in svg
    assert structures.has_3dmol()
    js = structures.threedmol_js()
    assert len(js) > 100_000
