# HTS Plate Analyzer

**English** | [简体中文](README.zh-CN.md)

<img src="assets/icon.png" alt="HTS Plate Analyzer icon" width="96" align="right">

An offline Windows desktop workbench that turns high-throughput screening
(HTS) plate readings into quality-controlled hit calls, cheminformatics
summaries, and shareable reports — without writing code or uploading data.

Version **4.3.0** · License **GPL-3.0-or-later** · Research use only

## Why this project

HTS teams often move between plate-reader exports, spreadsheet formulas,
quality-control plots, hit lists, and structure figures. HTS Plate Analyzer
puts that workflow in one reproducible desktop application:

- **Local and private by design.** Plate files, compound libraries, models,
  calculations, and reports stay on the workstation. The application does not
  call a server, require an account, or send telemetry.
- **From raw plates to decisions.** Automatic matrix detection, flexible
  control layouts, QC metrics, normalization, hit rules, and threshold sweeps
  live beside compound mapping and chemical analysis.
- **Reports designed for collaboration.** Single-plate and summary reports
  are interactive HTML, with bilingual Chinese/English output, PDF and PPTX
  export, Excel workbooks, and structure files.

## Features

### Plate import and layout

- Reads row-by-column plate matrices from delimited CSV and TXT files,
  including files with instrument metadata rows before the numeric block.
- Detects **96-, 384-, and 1536-well** formats (8×12, 16×24, 32×48) and
  ignores empty placeholder blocks.
- Removes duplicate plates by matrix hash and reports files that could not be
  parsed.
- Defines controls by column rule, well expressions such as `A1:B2`, an
  external well/status layout file, or per-plate automatic control detection
  (`autoctrl`).

### Quality control and normalization

- Per-plate metrics include Z-factor, Z′-factor, SSMD, signal/background
  ratio, dynamic range, control CV, and robust sample statistics.
- Normalizes each sample to activity percent, inhibition percent, and a
  z-score; a robust median/MAD variant is available.
- Optional **B-score** from Tukey median polish removes row and column
  systematic drift, which is useful for edge effects and pipetting gradients.

### Hit calling

- Threshold modes for z-score, B-score, percent inhibition, negative-control
  inhibition, MAD multiples, and custom expressions.
- One run can call both inhibitors and activators. The two-sided z-score mode
  records the direction and ranks hits by absolute effect.
- Threshold sweeps help choose a cutoff instead of fixing it by convention.
- Custom formula columns and rule expressions support readable boolean logic
  such as `(inhibition_pct >= 60) & (z_score <= -2)`.

### Cheminformatics

- Maps plates to compound libraries using compound IDs, plate order, file
  numbers, or a user-supplied mapping table.
- Morgan/ECFP4 fingerprints, PCA chemical-space views, Tanimoto/Butina
  clustering, representative structures and average similarity.
- Murcko and BRICS fragment frequencies and enrichment against the library
  background.
- PAINS, BRENK, and NIH alerts through RDKit filter catalogs.
- RDKit 2D depictions, ETKDG/MMFF 3D conformers, interactive 3Dmol.js viewer,
  and SDF export.

### Reporting

- Per-plate reports and a summary dashboard with plate heatmaps, control
  distributions, hit summaries, chemical space, clusters, structures, and
  fragment enrichment.
- Interactive Plotly figures in a single offline HTML report or linked pages.
- Chinese, English, or both; optional client-side PDF export, editable PPTX
  brief, and Excel result workbooks with formula notes.

## Requirements

- **Tested platform:** Windows 11 x64 with Python 3.13. The code uses PySide6
  and Windows-oriented packaging scripts; Linux and macOS are not tested.
- **Runtime:** Python 3.11 or newer (3.13.0 was used for the pinned
  dependencies).
- **Hardware:** any modern x64 PC; large plates and 3D conformer generation
  benefit from additional RAM and CPU cores.

## Installation from source

```powershell
git clone https://github.com/Hongdaliao/hts-plate-analyzer.git
cd hts-plate-analyzer

py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

The versions in [`requirements.txt`](requirements.txt) pin the direct and
transitive runtime packages of the tested v4.3.0 environment. For development
and tests use `python -m pip install -r requirements-dev.txt`.

> If `python` is not Python 3.13 on your machine, invoke your interpreter
> explicitly (for example `py -3.13`) for both environment creation and the
> commands above.

## Quick start

The application guides you through five steps:

1. **Import** one plate per file and inspect the raw-reading heatmap.
2. **Layout** controls and samples; defaults follow the detected plate format.
3. **Library** map compound identifiers and SMILES to library plates.
4. **Rules** choose normalization, hit mode, thresholds, and optional analyses.
5. **Run** a preview or the full pipeline, then open the report or output
   folder.

Start with a small subset of plates and preview before running 3D conformer
generation or large background sampling. See [`docs/USAGE.md`](docs/USAGE.md)
(English) or [`docs/USAGE.zh-CN.md`](docs/USAGE.zh-CN.md) (简体中文) for the
workflow, rules, and output details.

## Reproducing the checks

The test suite creates its own synthetic 96-, 384-, and 1536-well plates in a
temporary directory. It does not need, download, or bundle screening data from
any laboratory.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The tests cover format detection and layout defaults, QC and normalization,
B-score, custom expressions, bidirectional hit calling, report generation,
and an offscreen PySide6 smoke test. GUI tests run with
`QT_QPA_PLATFORM=offscreen`; no display is required.

## Building a Windows executable (optional)

```powershell
python -m pip install -r requirements-dev.txt
python build_exe.py --clean
```

The script uses PyInstaller in onedir mode and writes the application under
`dist\HTS板数据分析_客户端\`. Distribute the **entire folder**, not just the
`.exe`. Built artifacts are intentionally ignored by Git; see
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for obligations that apply
when you redistribute binaries.

## Project layout

| Path | Purpose |
| --- | --- |
| `main.py` | Qt application entry point |
| `client/` | PySide6 UI, state, workers, thematic widgets, and five workflow pages |
| `htscore/` | Framework-independent analysis core: parsing, QC, statistics, chemistry, reporting |
| `htscore/_vendor/` | Unmodified offline JavaScript libraries for reports |
| `tests/` | Synthetic, self-contained pytest suite |
| `docs/` | User guides in English and Chinese |
| `assets/` | Application icons |
| `make_icon.py` | Reproducible icon generator |
| `build_exe.py` | PyInstaller build helper |
| `tools/` | Optional helper utilities |

## Provenance and validation

This is the author's independent research-software project. The original
calculation core was developed for the author's earlier Streamlit prototype;
the native desktop client in `client/` wraps that core in a local PySide6
workflow. The public release keeps the source in one tree so results can be
audited and reproduced. Original Python source carries the 2026 copyright and
`GPL-3.0-or-later` SPDX notice of the author listed in [`AUTHORS.md`](AUTHORS.md).

The software implements published HTS concepts but has not been certified as
medical or diagnostic software. See [Validation and limitations](#validation-and-limitations).

## Validation and limitations

- **Research use only.** Hit calls and QC flags are decision support for
  research scientists. They are not a substitute for assay-specific
  validation, dose–response experiments, or expert review.
- **Review before acting on results.** Plate-file parsing selects the first
  usable numeric matrix; nonstandard delimiters and complex workbook layouts
  may need preprocessing. Confirm control columns and hit thresholds on a
  preview before a full run.
- **Raw plate matrices are read as delimited text** (CSV/TXT) in v4.3.0.
  Excel workbooks are supported for layout files, compound libraries, and
  results, but not yet as direct raw-plate inputs; export such plates to CSV
  or TXT before importing.
- **Custom expressions** are evaluated locally and are intended for trusted
  user input. They are not a security boundary; do not execute formulas from
  untrusted sources. See [`SECURITY.md`](SECURITY.md).
- **3D conformer generation** is the most time-consuming step; cap the number
  of 3D structures or disable it for very large hit sets.

## Contributing

Bug reports, reproducible examples, documentation fixes, and focused pull
requests are welcome. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening
a pull request. Please report security issues as described in
[`SECURITY.md`](SECURITY.md), and never attach confidential screening data to
a public issue.

## License

HTS Plate Analyzer is free software: you can redistribute it and/or modify it
under the terms of the **GNU General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your option) any
later version**. See [`LICENSE`](LICENSE) for the full text.

Third-party components remain under their own licenses. See
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and [`LICENSES/`](LICENSES).

## Citation

If this software supports a publication, presentation, or dataset release,
please cite it using [`CITATION.cff`](CITATION.cff). Git hosting services can
read this metadata directly; a machine-readable reference is:

> Liao, H. (2026). *HTS Plate Analyzer* (Version 4.3.0) [Computer software].
> https://github.com/Hongdaliao/hts-plate-analyzer
