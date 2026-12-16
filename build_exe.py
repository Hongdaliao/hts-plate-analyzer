# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""PyInstaller packaging helper for a Windows onedir build.

    python -m pip install -r requirements-dev.txt
    python build_exe.py            # build
    python build_exe.py --clean    # clean previous build output, then build

Output: dist/HTS板数据分析_客户端/HTS板数据分析_客户端.exe

Only source and pinned dependencies belong in the build environment. The
exclusion list keeps unrelated packages installed in a shared developer
environment out of the application bundle.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "HTS板数据分析_客户端"
DIST = os.environ.get("HTS_DIST") or os.path.join(HERE, "dist")
BUILD = os.path.join(HERE, "build", "client")

HIDDEN = [
    # 注：PySide6-Essentials 不含 WebEngine；界面预览用原生 QPainter，
    # plotly 图表通过系统浏览器打开报告查看
    "rdkit.Chem.rdMolDescriptors", "rdkit.Chem.rdFingerprintGenerator",
    "rdkit.Chem.Scaffolds", "rdkit.Chem.BRICS", "rdkit.Chem.rdMolAlign",
    "rdkit.Chem.AllChem", "rdkit.Chem.rdmolfiles", "rdkit.Chem.rdDepictor",
    "htscore", "client",
]
COLLECT = ["rdkit"]
EXCLUDE = [
    # Plotting/widget stacks not used by the native client.
    "matplotlib", "mpl_toolkits", "tkinter", "kaleido",
    # Scientific extras not imported by the runtime code. Keeping these out
    # avoids shipping unused MKL, LLVM and compiler-sized binaries.
    "scipy", "sklearn", "scikit-learn", "skimage", "statsmodels", "seaborn",
    "sympy", "networkx", "xarray", "numba", "llvmlite",
    # Web dashboards and cloud SDKs that may exist in a shared conda env.
    "streamlit", "altair", "pyarrow", "pydeck", "panel", "bokeh", "holoviews",
    "dash", "flask", "werkzeug", "itsdangerous", "markupsafe", "jinja2",
    "cryptography", "boto3", "botocore", "s3transfer", "requests", "tqdm",
    # Test, notebook and documentation tooling.
    "pytest", "_pytest", "IPython", "jupyter", "ipykernel", "ipywidgets",
    "jupyterlab", "jupyterlab_widgets", "widgetsnbextension", "notebook",
    "nbconvert", "nbformat", "zmq", "anywidget", "sphinx", "docutils", "babel",
    # Keep PySide6 only: some shared environments also have PyQt installed,
    # which makes PyInstaller's Qt hooks ambiguous.
    "PyQt5", "PyQt6", "PySide2", "qtpy",
]


def conda_qt_binaries():
    """conda 版 PySide6 把 Qt6 / shiboken DLL 放在 Library/bin，PyInstaller hook
    找不到它们；显式收集到 bundle 里，否则 exe 启动时报 ImportError。"""
    prefix = os.path.dirname(sys.executable)
    libbin = os.path.join(prefix, "Library", "bin")
    if not os.path.isdir(libbin):
        return []
    out = []
    for pattern, dest in ((os.path.join(libbin, "Qt6*.dll"), "PySide6"),
                          (os.path.join(libbin, "pyside6*.dll"), "PySide6"),
                          (os.path.join(libbin, "shiboken6*.dll"), "shiboken6")):
        out += [(dll, dest) for dll in glob.glob(pattern)]
    # QtCore/QtGui 的递归依赖（conda 版都在 Library/bin）
    deps = ["charset.dll", "freetype.dll", "glib-2.0-0.dll", "graphite2.dll",
            "harfbuzz.dll", "iconv.dll", "icudt78.dll", "icuin78.dll",
            "icuuc78.dll", "intl-8.dll", "libcrypto-3-x64.dll",
            "libssl-3-x64.dll", "libpng16.dll", "pcre2-16.dll", "pcre2-8.dll",
            "zlib.dll", "zstd.dll"]
    for name in deps:
        src = os.path.join(libbin, name)
        if os.path.isfile(src):
            out.append((src, "PySide6"))
    return out


def clean():
    for p in (os.path.join(DIST, NAME), BUILD):
        if os.path.isdir(p):
            print("清理", p)
            shutil.rmtree(p, ignore_errors=True)


def copy_notices(dest: str) -> None:
    """Include project and third-party notices with redistributed binaries."""
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        src = os.path.join(HERE, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(dest, name))
    src_dir = os.path.join(HERE, "LICENSES")
    if os.path.isdir(src_dir):
        shutil.copytree(src_dir, os.path.join(dest, "LICENSES"), dirs_exist_ok=True)


def build() -> int:
    opts = [
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name", NAME,
        "--distpath", DIST,
        "--workpath", os.path.join(HERE, "build", os.path.basename(DIST)),
        "--icon", os.path.join(HERE, "assets", "app.ico"),
        "--add-data", os.path.join(HERE, "htscore", "_vendor") + os.pathsep + "htscore/_vendor",
        "--collect-all", "rdkit",
    ]
    for src, dest in conda_qt_binaries():
        opts += ["--add-binary", src + os.pathsep + dest]
    for h in HIDDEN:
        opts += ["--hidden-import", h]
    for e in EXCLUDE:
        opts += ["--exclude-module", e]
    opts += [os.path.join(HERE, "main.py")]

    # 用 `python -m PyInstaller` 而不是可执行文件路径，跨环境更稳
    print(">>> 打包中（首次约 2–5 分钟）…")
    return subprocess.call([sys.executable, "-m", "PyInstaller", *opts], cwd=HERE)


if __name__ == "__main__":
    if "--clean" in sys.argv:
        clean()
    code = build()
    exe = os.path.join(DIST, NAME, f"{NAME}.exe")
    if code == 0 and os.path.isfile(exe):
        copy_notices(os.path.join(DIST, NAME))
        mb = os.path.getsize(exe) / 1e6
        total = sum(os.path.getsize(os.path.join(r, f))
                    for r, _, fs in os.walk(os.path.join(DIST, NAME)) for f in fs)
        print(f"OK  {exe}  ({mb:.1f} MB exe / {total / 1e6:.0f} MB 目录)")
    else:
        print("FAILED")
    sys.exit(code)
