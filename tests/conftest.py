# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared pytest setup. All fixtures are synthetic and offline."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def demo_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Session-scoped directory with freshly generated synthetic demo files."""
    from examples.generate_demo_data import generate

    out = tmp_path_factory.mktemp("hts_synthetic_demo")
    generate(out)
    return out
