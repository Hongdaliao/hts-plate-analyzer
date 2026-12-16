# User guide

This guide describes the main workflow of HTS Plate Analyzer 4.3.0. The
application is intended for research use with trusted laboratory files.

## 1. Import plate files

Open the first page and select a folder or individual files. Each plate is
normally one file.

- **Wide matrix files** (CSV/TXT): row labels are well letters (`A`–`H`,
  `A`–`P`, or `A`–`AF`); column labels are well numbers. Metadata rows before
  the numeric matrix are allowed. The parser takes the first usable numeric
  block.
- **Long tables:** a table with a `well` column and a numeric value column can
  also be read.

Raw plate files are read as delimited text in v4.3.0. Excel workbooks are
supported for layout files, compound libraries, and result export, but an
`.xlsx`/`.xls` plate should first be exported as CSV or TXT. (Some file-picker
filters still list spreadsheet extensions; that does not add a raw-plate Excel
reader in this release.)

Duplicate plates with an identical reading matrix are detected and reported.
Use the heatmap to confirm that the expected plate size and orientation were
detected.

## 2. Define controls and samples

Supported layouts:

| Mode | Meaning |
| --- | --- |
| Column rule (`colrule`) | Whole columns are assigned to Positive, Negative, blank, or sample roles. Defaults adapt to the plate width. |
| Well list (`wellspec`) | Positive and negative wells are listed explicitly, for example `A1:A2, B1:B2`. Ranges and lists are supported. |
| Layout file (`file`) | A table with well identifiers and status values. |
| Per-plate automatic (`autoctrl`) | Candidate control columns are classified on each plate independently by comparing each column with the plate's sample median. The default positive threshold is 50% below the median. Review the preview before using it at scale. |

For a 384-well plate the default column rule is Positive `1–2`, Negative
`23–24`, Sample `3–22`. A 96-well plate uses Positive `1`, Negative `12`; a
1536-well plate uses Positive `1–2`, Negative `47–48`.

## 3. Map the compound library

Load a CSV or Excel compound library with identifiers and, when structures
are wanted, SMILES. Auto-detect the column mapping or set it manually. Plates
can be paired with library plates by natural order, by number in the file
name, or with a user-provided mapping table.

Library mapping is optional for QC-only runs. Without SMILES, chemical-space,
structure, and fragment analyses are skipped gracefully.

## 4. Choose rules

### Normalization

For a well with reading `x`, positive-control mean `pos`, and negative-control
mean `neg`:

```text
activity_pct    = 100 × (x − pos) / (neg − pos)
inhibition_pct  = 100 − activity_pct
z_score         = (x − sample_center) / sample_scale
```

The negative-control reference is activity 100%; the positive-control
reference is activity 0%. Ordinary normalization uses the sample mean and
standard deviation. Robust normalization uses the sample median and a
consistent MAD-based scale. `add_robust_z` always reports a separate
median/MAD z-score (`robust_z`).

### Hit rules

| Mode | Typical use |
| --- | --- |
| `zscore` | Call samples below a negative z threshold for inhibitors or above the mirrored threshold for activators. |
| `bscore` | Same directional idea using the B-score corrected for row/column drift. |
| `inhibition` | Threshold on normalized percent inhibition or activation. |
| `negonly` | Percent effect relative to the negative-control mean only. |
| `mad` | Threshold on the robust median/MAD z-score. |
| `custom` | Boolean expression over available numeric columns. Use `&`, `\|`, `~`; `and`, `or`, Chinese `且`, `或` and full-width operators are normalized. Parentheses are recommended. |
| `both` | Simultaneous inhibitor call by percent inhibition and activator call by positive z-score. `hit_direction` records the endpoint. |
| `zboth` | Symmetric two-sided z-score call; hits are ranked by `abs(z_score)`. |

Only wells assigned to Sample can be hits. Control wells are used to compute
metrics and are never called.

### Optional analyses and output

- B-score correction, PCA chemical space, Butina clustering, Murcko/BRICS
  fragment enrichment, PAINS/BRENK/NIH alerts, 2D depictions, and 3D
  conformers can each be controlled. Disable expensive options for a quick
  preview.
- The report can be generated in Chinese, English, or both. Output options
  include ZIP packaging, self-contained HTML, PDF/PPTX export from the report
  page, and Excel result workbooks.

## 5. Preview, run, and inspect results

Run a preview first to verify plate count, control classification, well
counts, QC values, and hit count. Then run the full pipeline. Depending on
selected options the output folder contains:

- `summary.html`, `summary_EN.html`, per-plate HTML reports, and an entry
  `index.html`;
- `all_wells.csv`, `qc_summary.csv`, and `hits.csv`;
- Excel workbooks with per-plate, QC, hit, and formula notes;
- structure files (SDF) and optional PDF/PPTX reports.

The report is a static local artifact. Review it for the intended audience and
remove study-specific metadata before sharing it externally.

## Scientific notes and cautions

- Z′-factor, Z-factor, SSMD, signal/background, CV, and robust statistics are
  descriptive QC quantities. Acceptable thresholds depend on the assay; the
  application does not certify an assay as fit for a particular purpose.
- The automatic control detector (`autoctrl`) is a heuristic based on the
  within-plate sample median. It can be useful when control positions move
  between plates, but it should be validated against the experimental design.
- B-score uses iterative median polish on sample wells. Plates with too few
  samples or without usable row/column structure are left uncorrected and
  should be reviewed.
- Expressions are powerful shortcuts for trusted local rules. See
  [`../SECURITY.md`](../SECURITY.md) for the security boundary.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| A plate fails to parse | Use a CSV/TXT export rather than an Excel workbook; check delimiter and remove thousands separators; confirm there is one clear numeric matrix. |
| Wrong controls | Check detected plate format and chosen layout. Do not rely on 384-well defaults for a 96- or 1536-well file; the app derives defaults from the matrix size, so verify the matrix shape is right. |
| Chemical analyses missing | Confirm the library was matched and the SMILES column was mapped correctly. |
| Slow run | Disable or limit 3D conformer generation, reduce background sampling, or run fewer plates in the preview. |
| Blank/Chinese boxes in a report | Use a browser/font with CJK glyphs; the bundled reports include text labels from the selected language. |
