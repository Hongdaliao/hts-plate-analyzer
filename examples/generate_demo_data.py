# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate synthetic 96/384/1536-well demo plates and a compound library.

The values are simulated. They are intended for testing and for trying the
graphical interface; they are not real screening measurements.

Usage::

    python examples/generate_demo_data.py
    python examples/generate_demo_data.py --out examples/demo_data
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


SPECS = {
    "96": (8, 12, [1], [12]),
    "384": (16, 24, [1, 2], [23, 24]),
    "1536": (32, 48, [1, 2], [47, 48]),
}

# Small, widely known structures used only as synthetic library entries.
REFERENCE_SMILES = [
    "CC(=O)Oc1ccccc1C(=O)O",
    "Cn1cnc2c1c(=O)n(C)c(=O)n2C",
    "CC(C)Cc1ccc(C(C)C(=O)O)cc1",
    "CC(=O)Nc1ccc(O)cc1",
    "O=C(O)c1ccccc1O",
    "CN1CCCC1c1cccnc1",
]


def _row_label(index: int) -> str:
    """Return A..Z, AA..AZ, BA.. for a zero-based row index (supports A-AF)."""
    out = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def _seed(tag: str, n_rows: int, n_cols: int) -> int:
    return 20261127 + n_rows * 1009 + n_cols * 37 + int(tag) % 97


def synthetic_readings(tag: str, n_rows: int, n_cols: int,
                       pos_cols: list[int], neg_cols: list[int]) -> np.ndarray:
    """Return a simulated plate with known QC-positive and activator wells.

    One mid-plate sample well is strongly reduced (simulated inhibitor) and
    one adjacent sample well is strongly increased (simulated activator).
    Controls and all other sample wells follow noisy baseline values.
    """
    rng = np.random.default_rng(_seed(tag, n_rows, n_cols))
    arr = np.empty((n_rows, n_cols), dtype=float)
    for r in range(n_rows):
        for c0 in range(n_cols):
            c = c0 + 1
            if c in pos_cols:
                value = 500.0 + rng.normal(0, 25)
            elif c in neg_cols:
                value = 10000.0 + rng.normal(0, 220)
            else:
                value = 9500.0 + rng.normal(0, 260)
            arr[r, c0] = value

    low_r, low_c = n_rows // 2, n_cols // 2
    high_r, high_c = low_r + 1, low_c + 1
    assert low_c not in pos_cols + neg_cols and high_c not in pos_cols + neg_cols
    arr[low_r - 1, low_c - 1] = 800.0 + rng.normal(0, 20)
    arr[high_r - 1, high_c - 1] = 13000.0 + rng.normal(0, 250)
    return np.round(arr).astype(int)


def write_plate_csv(path: Path, tag: str) -> Path:
    n_rows, n_cols, pos_cols, neg_cols = SPECS[tag]
    mat = synthetic_readings(tag, n_rows, n_cols, pos_cols, neg_cols)
    lines = [
        "Synthetic plate information (SIMULATED DATA)",
        f"Plate=DEMO{tag},Barcode=SYNTHETIC-{tag}",
        "Plate,Repeat,Barcode,Measurement date",
        "1,1,SYNTHETIC,2026-01-01",
        "",
        "Calculated results: simulated demo",
        "," + ",".join(f"{c:02d}" for c in range(1, n_cols + 1)) + ",",
    ]
    for r in range(n_rows):
        lines.append(_row_label(r) + "," + ",".join(map(str, mat[r])) + ",")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def make_library() -> pd.DataFrame:
    rows = []
    for tag, (n_rows, n_cols, _pos, _neg) in SPECS.items():
        for r in range(n_rows):
            for c in range(1, n_cols + 1):
                idx = (r * n_cols + c - 1) % len(REFERENCE_SMILES)
                rows.append({
                    "library_plate": f"LIB{tag}",
                    "well": f"{_row_label(r)}{c}",
                    "compound_id": f"SYN-{tag}-{r * n_cols + c:04d}",
                    "smiles": REFERENCE_SMILES[idx],
                    "name": f"Synthetic reference {idx + 1:02d}",
                })
    return pd.DataFrame(rows)


def generate(out: Path) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for tag in SPECS:
        write_plate_csv(out / f"demo_{tag}.csv", tag)
    make_library().to_csv(out / "demo_library.csv", index=False)
    print(f"Wrote synthetic demo data to {out}")
    for path in sorted(out.glob("*.csv")):
        print(f"  {path.name} ({path.stat().st_size:,} bytes)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "demo_data",
        help="output directory (default: examples/demo_data)",
    )
    args = ap.parse_args()
    generate(args.out)


if __name__ == "__main__":
    main()
