# Synthetic demo data

The CSV files in `demo_data/` are **simulated**, deterministic data generated
by [`generate_demo_data.py`](generate_demo_data.py). No laboratory
measurements are included.

- `demo_96.csv`, `demo_384.csv`, `demo_1536.csv` — one demonstration plate per
  supported format. Each contains simulated control wells plus one strongly
  reduced and one strongly increased sample well.
- `demo_library.csv` — a generated compound library with simple reference
  SMILES for exercising mapping and chemical-analysis features.

Regenerate them at any time:

```powershell
python examples/generate_demo_data.py
```

To try the GUI, start `python main.py`, point the import page to
`examples/demo_data`, and load `demo_library.csv` on the library page. The
three plates and the three library plates sort in the same order for
order-based pairing. Disable 3D conformer generation for the quickest demo.

The automated tests call the same generator with temporary output directories;
they do not rely on these committed copies.
