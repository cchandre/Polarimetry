# <img src="https://raw.githubusercontent.com/cchandre/Polarimetry/master/pypolar3/pypolar/icons/blur_circular_orange.png" alt="PyPOLAR Icon" valign="middle" width="50"/> [PyPOLAR](https://www.fresnel.fr/polarimetry)

![Version](https://img.shields.io/badge/version-v3.0.0-orange)
![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Windows%20%7C%20Linux-blue)
[![PyPI](https://img.shields.io/badge/PyPI-Polarimetry-green)](https://pypi.org/project/Polarimetry/)
[![License](https://img.shields.io/badge/license-BSD--2--Clause-lightgray)](https://github.com/cchandre/Polarimetry/blob/master/LICENSE)
[![SWH](https://archive.softwareheritage.org/badge/swh:1:dir:fc8dc8178cb109c4990a92415a6c120fe00a55fb/)](https://archive.softwareheritage.org/swh:1:dir:fc8dc8178cb109c4990a92415a6c120fe00a55fb;origin=https://pypi.org/project/Polarimetry/;visit=swh:1:snp:b3e860dea4f01231ffe5921daa53aa245c2cb84a;anchor=swh:1:rel:7154b6e6d40eee2fd834a31fe5d7422916f9d83b;path=/polarimetry-2.8.0.0/)

**PyPOLAR** is a Python-based desktop and command-line application for analyzing polarization-resolved microscopy data (`1PF`, `2PF`, `SHG`, `CARS`, `SRS`, `4POLAR 2D`, `4POLAR 3D`), measuring molecular orientation and order in biological samples.

> **PyPOLAR v3.0.0 (PySide6 / Qt 6)** lives in [`pypolar3/`](https://github.com/cchandre/Polarimetry/tree/master/pypolar3). The legacy CustomTkinter v2.x source remains archived under [`pypolar/`](https://github.com/cchandre/Polarimetry/tree/master/pypolar).

---

### 🚀 Getting Started (v3.0.0)

**Desktop Installers (no Python required):** Download the standalone installer for your OS from [GitHub Releases](https://github.com/cchandre/Polarimetry/releases):
* **macOS:** `PyPOLAR-3.0.0-macOS-Silicon.dmg` (Apple Silicon) or `PyPOLAR-3.0.0-macOS-Intel.dmg` (Intel) — drag `PyPOLAR.app` to Applications
* **Windows:** `PyPOLAR-3.0.0-Windows-Setup.exe` (or portable `PyPOLAR-3.0.0-Windows.zip`)
* **Linux:** `PyPOLAR-3.0.0-Linux-x86_64.AppImage` or `PyPOLAR-3.0.0-Linux-amd64.deb`

**Via PyPI (Python 3.9+):**
```bash
python3 -m venv pypolar_env
source pypolar_env/bin/activate        # Windows: pypolar_env\Scripts\activate
pip install --upgrade Polarimetry
pypolar                                # launch GUI (or pass --batch for headless CLI)
```

---

### ✨ Key Highlights in v3.0.0

* **Modern PySide6 (Qt 6) UI:** Dark & Light themes, collapsible left sidebar, drag-and-drop loading (TIFFs, folders, `.pyfig`, ROIs, `.png` masks, `.pyreg`, `.json`), and native menus & shortcuts.
* **Interactive Thresholding, Masks & ROIs:** Fast `Ilow` & `Transparency` controls, synchronized figure rotation, ImageJ-style ROI tools (`Polygon`, `Rectangle`, `Ellipse`, hover handles, `Specify`, transforms, `.zip`/`.roi` round-tripping), and multi-step **ROI Undo / Redo**.
* **4POLAR Registration & Calibration Matrix Editor:** Unified 2×2 zoom/pan **Registration Quality** viewer, two-stage Pearson/Manders optimization, and interactive **4POLAR Calibration Matrix** editor with live condition number $\kappa(K)$ and $K^+$ pseudo-inverse view.
* **In-App Colorbar Generator, Results Table & Headless CLI:** Live-preview colorbar designer, optional docked **Results** (with click-to-highlight ROI on canvas) and **Figures** tabs (drag-to-reorder, Undock/Redock, synchronized zoom/pan), shareable `.json` analysis parameters, and Qt-free `--batch` CLI processing (with `--ilow auto:otsu` etc.).

---

### 🛠 Resources

* **Documentation (v3.0.0):** [PDF Guide](https://github.com/cchandre/Polarimetry/blob/master/pypolar3/pypolar/PyPOLAR_documentation.pdf) · [Markdown Guide](https://github.com/cchandre/Polarimetry/blob/master/pypolar3/docs/PyPOLAR_documentation.md)
* **Source Code (v3.0.0):** [`pypolar3/`](https://github.com/cchandre/Polarimetry/tree/master/pypolar3) ([README](https://github.com/cchandre/Polarimetry/blob/master/pypolar3/README.md))
* **Wiki & Tutorials:** [PyPOLAR Wiki](https://github.com/cchandre/Polarimetry/wiki)
* **How to cite PyPOLAR:** [Citation Guide](https://github.com/cchandre/Polarimetry/wiki/cite-pypolar)
* **Official Website:** [fresnel.fr/polarimetry](https://www.fresnel.fr/polarimetry)
* **Post-processing:** [Data Post-processing Guide](https://github.com/cchandre/Polarimetry/blob/master/AdditionalFiles/README.md)
* **Research:** [Publications using PyPOLAR](https://github.com/cchandre/Polarimetry/wiki/Publications)

---
**Contact:** [cristel.chandre@cnrs.fr](mailto:cristel.chandre@cnrs.fr) · [manos.mavrakis@cnrs.fr](mailto:manos.mavrakis@cnrs.fr) · [sophie.brasselet@fresnel.fr](mailto:sophie.brasselet@fresnel.fr)

