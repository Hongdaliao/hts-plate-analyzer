# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htscore import bscore as BS
from htscore import hits as H
from htscore import metrics as M


def test_normalization_reference_points() -> None:
    df = pd.DataFrame({
        "status": ["Positive", "Positive", "Negative", "Negative", "Sample", "Sample"],
        "value": [90.0, 110.0, 900.0, 1100.0, 550.0, 100.0],
    })
    ctrl = M.compute_controls(df)
    out = M.add_normalized(df, pos_mean=ctrl["positive_mean"],
                           neg_mean=ctrl["negative_mean"])
    assert out.loc[4, "activity_pct"] == pytest.approx(50.0)
    assert out.loc[4, "inhibition_pct"] == pytest.approx(50.0)
    assert out.loc[5, "activity_pct"] == pytest.approx(0.0)
    assert out.loc[5, "inhibition_pct"] == pytest.approx(100.0)
    assert out["z_score"].notna().all()


def test_robust_z_uses_sample_median_and_mad() -> None:
    values = [100.0, 102.0, 98.0, 101.0, 99.0, 100.0, 10.0]
    df = pd.DataFrame({"plate_id": ["p"] * len(values), "status": ["Sample"] * len(values),
                       "value": values})
    out = H.add_robust_z(df)
    assert out.loc[6, "robust_z"] < -5
    assert out["robust_z"].abs().max() < 100


def test_custom_formula_and_rule_expression_precedence() -> None:
    df = pd.DataFrame({"value": [550.0, 100.0], "neg_mean": [1000.0, 1000.0],
                       "pos_mean": [100.0, 100.0]})
    out = M.apply_custom_formula(df, "nice_pct",
                                 "(neg_mean - value) / (neg_mean - pos_mean) * 100")
    assert out["nice_pct"].tolist() == pytest.approx([50.0, 100.0])

    scored = pd.DataFrame({"inhibition_pct": [70.0, 40.0, 65.0, 30.0],
                           "z_score": [-3.0, -1.0, 0.5, -4.0]})
    env = {c: scored[c] for c in scored.columns}
    # pandas engine gives comparisons precedence over &, matching user intent.
    mask = H.eval_custom_expr("inhibition_pct >= 60 & z_score <= -2", env, len(scored))
    assert mask.tolist() == [True, False, False, False]
    mask_cn = H.eval_custom_expr("inhibition_pct >= 60 且 z_score <= -2", env, len(scored))
    assert mask_cn.tolist() == [True, False, False, False]


def test_custom_formula_rejects_unknown_names() -> None:
    df = pd.DataFrame({"value": [1.0, 2.0]})
    with pytest.raises(ValueError, match="公式求值失败"):
        M.apply_custom_formula(df, "bad", "__import__('os').getcwd()")


def test_only_sample_wells_can_be_hits() -> None:
    df = pd.DataFrame({
        "status": ["Positive", "Negative", "Sample", "Sample"],
        "z_score": [-9.0, 8.0, -4.0, 3.0],
        "inhibition_pct": [99.0, 0.0, 80.0, 10.0],
    })
    down = H.call_hits(df, H.HitRule(mode="zscore", direction="down", zscore_cut=-3.0))
    assert down["is_hit"].tolist() == [False, False, True, False]
    both = H.call_hits(df, H.HitRule(mode="both", both_inh_cut=50, both_ago_z=2.5))
    assert both["is_hit"].tolist() == [False, False, True, True]
    assert both["hit_direction"].tolist() == ["", "", "抑制剂", "激动剂"]
    zboth = H.call_hits(df, H.HitRule(mode="zboth", both_ago_z=2.5))
    assert zboth.loc[1, "is_hit"] == False  # negative control is never a hit
    assert zboth.loc[2, "hit_direction"] == "抑制剂"
    assert zboth.loc[3, "hit_direction"] == "激动剂"


def test_median_polish_reconstructs_matrix_and_removes_gradients() -> None:
    rng = np.random.default_rng(7)
    nr, nc = 8, 10
    row = np.linspace(-400, 400, nr)[:, None]
    col = np.linspace(-250, 250, nc)[None, :]
    m = 9000 + row + col + rng.normal(0, 15, size=(nr, nc))
    resid, row_eff, col_eff, grand = BS.median_polish(m)
    reconstructed = resid + row_eff[:, None] + col_eff[None, :] + grand
    assert np.max(np.abs(reconstructed - m)) < 1e-8
    # Row means of residuals are near zero after the polish.
    assert np.max(np.abs(np.mean(resid, axis=1))) < 25

    # add_bscore works on tidy sample wells and leaves controls uncorrected.
    records = []
    for r in range(nr):
        for c in range(nc):
            records.append({"plate_id": "p1", "row": r, "col": c + 3,
                            "well": f"{chr(65 + r)}{c + 3}",
                            "status": "Sample", "value": float(m[r, c])})
    records.append({"plate_id": "p1", "row": 0, "col": 1, "well": "A1",
                    "status": "Positive", "value": 500.0})
    out = BS.add_bscore(pd.DataFrame(records))
    assert out.loc[out["status"] == "Sample", "b_score"].notna().all()
    assert np.isnan(out.loc[out["status"] == "Positive", "b_score"].iloc[0])
