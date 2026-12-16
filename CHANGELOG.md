# Changelog

All notable public releases are documented here. The project follows
[Semantic Versioning](https://semver.org/).

## [4.3.0] - 2026-12-16

First public source release, corresponding to the author's internal `c4.3`
build.

### Highlights

- Offline PySide6 desktop client with a five-step workflow: import, plate
  layout, compound-library mapping, analysis rules, run and report.
- Plate formats for 96-, 384-, and 1536-well data, with automatic matrix and
  layout detection.
- Plate quality-control metrics: Z-factor, Z'-factor, SSMD, signal/background,
  dynamic range, CV, and robust statistics.
- Activity/inhibition normalization, robust z-scores, B-score row/column
  median-polish correction, and configurable hit rules.
- Bidirectional hit calling for inhibitors and activators, including a
  two-sided z-score mode.
- RDKit-based chemical analysis: Morgan/ECFP4 fingerprints, PCA chemical
  space, Butina clustering, Murcko/BRICS fragment enrichment, PAINS/BRENK/NIH
  alerts, 2D depictions, and 3D conformer viewing.
- Interactive HTML reports, bilingual Chinese/English output, PDF and PPTX
  export, Excel result workbooks, SDF structures, and self-contained reports.
- Public-preparation changes: removed internal-only report wording and project
  placeholders, added curated documentation, pinned dependencies, license and
  third-party notices, synthetic demo-data tests, CI, and per-file copyright /
  SPDX headers.
