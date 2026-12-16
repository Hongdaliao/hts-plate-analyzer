# Third-party notices

HTS Plate Analyzer is licensed under **GPL-3.0-or-later**. The project would
not be possible without the open-source software listed below. This file is a
summary; the complete license texts and copyright notices supplied by the
upstream projects are collected under [`LICENSES/`](LICENSES).

## Runtime dependencies

| Component | Version pinned / tested | Use in this project | License | Bundled notice text |
| --- | --- | --- | --- | --- |
| [PySide6 / Qt for Python](https://doc.qt.io/qtforpython-6/) and shiboken6 | 6.11.0 | Native desktop interface and optional Qt WebEngine chart preview | LGPL-3.0-only in the installed conda package metadata; Qt for Python is also offered under GPLv3 and commercial terms. Qt WebEngine contains additional third-party components. | [`LICENSES/LGPL-3.0-only.txt`](LICENSES/LGPL-3.0-only.txt) |
| [Qt](https://www.qt.io/licensing/open-source-lgpl-obligations) | 6.11.0 runtime | Native widgets, graphics, networking and WebEngine runtime | LGPLv3 / GPLv3 / commercial, depending on the module and distribution model | [`LICENSES/LGPL-3.0-only.txt`](LICENSES/LGPL-3.0-only.txt); also see the GPL text at [`LICENSE`](LICENSE) |
| [RDKit](https://www.rdkit.org/) | 2026.3.5 | Fingerprints, scaffolds, BRICS fragments, clustering support, PAINS filters, 2D/3D structures | BSD-3-Clause | [`LICENSES/python/rdkit/LICENSE.md`](LICENSES/python/rdkit/LICENSE.md) |
| [NumPy](https://numpy.org/) | 2.4.6 | Numerical arrays and statistics | BSD-3-Clause plus bundled component licenses | [`LICENSES/python/numpy/`](LICENSES/python/numpy/) |
| [pandas](https://pandas.pydata.org/) | 3.0.3 | Tabular data processing and expression evaluation | BSD-3-Clause | [`LICENSES/python/pandas/LICENSE`](LICENSES/python/pandas/LICENSE) |
| [Plotly.py](https://plotly.com/python/) | 6.7.0 | Interactive scientific figures and embedded plotly.js | MIT | [`LICENSES/python/plotly/LICENSE.txt`](LICENSES/python/plotly/LICENSE.txt) |
| [openpyxl](https://openpyxl.readthedocs.io/) | 3.1.5 | Reading and writing XLSX workbooks | MIT | [`LICENSES/python/openpyxl/LICENCE.rst`](LICENSES/python/openpyxl/LICENCE.rst) |
| [Pillow](https://python-pillow.org/) | 12.2.0 | Application icon generation (`make_icon.py`, development only) | MIT-CMU | [`LICENSES/python/pillow/LICENSE`](LICENSES/python/pillow/LICENSE) |

## JavaScript components embedded in reports

These unmodified distributions are vendored under `htscore/_vendor/` so that
reports can be viewed and exported without network access.

| Component | Version in bundle | Use | License | Notice |
| --- | --- | --- | --- | --- |
| [3Dmol.js](https://3dmol.org/) | `3Dmol-min.js` | Interactive 3D molecular viewer; also incorporates GLmol, Three.js and jQuery components | BSD-3-Clause | [`LICENSES/javascript/3Dmol.js-LICENSE.txt`](LICENSES/javascript/3Dmol.js-LICENSE.txt) |
| [PptxGenJS](https://gitbrent.github.io/PptxGenJS/) | 3.12.0 | Offline PowerPoint export | MIT | [`LICENSES/javascript/PptxGenJS-LICENSE.txt`](LICENSES/javascript/PptxGenJS-LICENSE.txt) |
| [JSZip](https://stuk.github.io/jszip/) | bundled inside `pptxgen.bundle.js` | ZIP container support for PPTX generation | Dual MIT / GPLv3; this project relies on the MIT option | [`LICENSES/javascript/JSZip-LICENSE.markdown`](LICENSES/javascript/JSZip-LICENSE.markdown) |
| [html2canvas](https://html2canvas.hertzen.com/) | 1.4.1 | Rendering report pages for client-side PDF export | MIT | [`LICENSES/javascript/html2canvas-LICENSE.txt`](LICENSES/javascript/html2canvas-LICENSE.txt) |

## Development and packaging tools

These are not required to run HTS Plate Analyzer from source.

| Component | Version tested | Use | License | Notice |
| --- | --- | --- | --- | --- |
| [PyInstaller](https://pyinstaller.org/) | 6.22.3 | Building the optional Windows onedir executable; its bootloader is embedded in generated executables under the bundling exception | GPL-2.0-or-later with PyInstaller exception | [`LICENSES/tools/PyInstaller-COPYING.txt`](LICENSES/tools/PyInstaller-COPYING.txt) |
| [pytest](https://pytest.org/) | 9.0.3 | Automated tests | MIT | [`LICENSES/tools/pytest-LICENSE.txt`](LICENSES/tools/pytest-LICENSE.txt) |

## Notes for people distributing binaries

The source repository does not contain prebuilt executables. If you publish a
packaged build, you are responsible for license compliance for everything
actually present in that build:

- Qt/PySide6 is offered under LGPLv3; distributing binaries requires the
  applicable notices and source-offer/relinking compliance, or an appropriate
  commercial Qt license. GPL-3.0-or-later is the license of this project, so
  distributing the combined work under GPLv3 is the intended path.
- Qt WebEngine, RDKit wheels, NumPy wheels and other binary dependencies can
  contain their own transitive components. Preserve the `*.dist-info`
  license directories when PyInstaller collects packages, and audit them
  before attaching a binary to a release.
- The vendored JavaScript files must remain unmodified and retain their
  notices.

The notices here were collected from the installed distributions and upstream
license files. They are provided for attribution and do not alter any
upstream license.
