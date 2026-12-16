# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os
from pathlib import Path

import pytest

from examples.generate_demo_data import SPECS
from htscore import plate_parser as P


@pytest.mark.gui
def test_main_window_constructs_and_layout_defaults_follow_plate(demo_dir: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from client import theme
    from client.main_window import MainWindow, STEPS

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    win = MainWindow()
    try:
        assert win.stack.count() == 5
        assert len(STEPS) == 5
        for tag, (n_rows, n_cols, pos, neg) in SPECS.items():
            plate = P.parse_plate_file(str(demo_dir / f"demo_{tag}.csv"))
            win.session.plates = [plate]
            win.page_layout.on_enter()
            cfg = win.session.layout_cfg
            assert cfg["pos_cols"] == pos
            assert cfg["neg_cols"] == neg
            control_cols = win.page_layout.ed_ctrl_cols.text()
            assert control_cols.replace(" ", "") == ",".join(
                str(c) for c in sorted(pos + neg)
            )
            assert win.page_layout.ed_pos_wells.text() == ",".join(str(c) for c in pos)

        # Configure the preview path through the GUI state and run only the
        # lightweight tidy/compute stages (no report files written).
        from htscore import pipeline as PL

        win.session.plates = [P.parse_plate_file(str(demo_dir / "demo_96.csv"))]
        win.page_layout.on_enter()
        win.page_run.ed_out.setText(str(Path(os.environ.get("TEMP", ".")) / "hts_gui_smoke_out"))
        if hasattr(win.page_run, "ck_3d"):
            win.page_run.ck_3d.setChecked(False)
        cfg = win.page_run._cfg()
        tidy = PL.build_tidy(win.session.plates, cfg)
        df = PL.compute(tidy, cfg)
        assert len(df) == 96
        assert int((df["status"] == "Sample").sum()) == 80
        assert df["is_hit"].any()
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()
