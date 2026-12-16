# Contributing to HTS Plate Analyzer

Thank you for improving an open research tool. Contributions of bug reports,
documentation, tests, and focused code changes are welcome.

## Ground rules

- Be respectful and constructive. Science benefits from careful disagreement,
  not personal attacks.
- Only upload **synthetic, public-domain, or appropriately licensed** test
  data. Never post real screening results, compound libraries, participant
  information, or unpublished assay details in an issue or pull request.
- By submitting a contribution you confirm that you wrote it or have the right
  to submit it, and you agree to license it under the project's
  GPL-3.0-or-later license. Do not copy code from a source with an
  incompatible license.

## Development setup

The verified development environment is Windows x64 with Python 3.13.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

If you change a pinned dependency, explain why and run the whole suite. Do not
commit `.venv/`, `build/`, `dist*/`, caches, compiled files, or generated
reports.

## What to work on

- Reproducible calculation or parsing bugs with a minimal synthetic example.
- Regression tests for the analysis core (formats, metrics, normalization,
  hit rules, report outputs).
- Documentation corrections and English/Chinese consistency.
- Portability or packaging improvements that keep the desktop app offline.
- Usability improvements that do not change default numerical behavior. For
  intentional numerical changes, describe the impact on existing results.

For a bug report, include the version, Windows/Python version, exact steps,
what you expected, what happened, and the smallest non-confidential input that
reproduces it. Attach a screenshot only if it contains no private data.

## Pull requests

1. Fork the repository and create a focused branch.
2. Add or update tests when behavior changes.
3. Run `python -m pytest -q` and make sure it passes.
4. Update `README*.md`, `docs/`, or `CHANGELOG.md` when user-visible behavior
   or setup changes.
5. Explain what changed, why, and how you tested it. Keep unrelated formatting
   or refactoring out of the same pull request.

There is no enforced formatter at this release; match the surrounding style
and keep changes readable. New functions that implement scientific methods
should include a short docstring and, where practical, a literature reference.

## Reporting security issues

Do not open a public issue for a vulnerability. Follow
[`SECURITY.md`](SECURITY.md).
