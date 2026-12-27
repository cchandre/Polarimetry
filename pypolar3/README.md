<a href="https://www.fresnel.fr/polarimetry"><img src="https://raw.githubusercontent.com/cchandre/Polarimetry/master/pypolar3/pypolar/icons/pypolar_title_orange.png" alt="PyPOLAR" height="46"/></a>

Analysis of polarization-resolved microscopy data (`1PF`, `CARS`, `SRS`, `SHG`, `2PF`, `4POLAR 2D`, and `4POLAR 3D`), built with **PySide6 (Qt 6)** and **Matplotlib QtAgg**.

## Package Structure

```text
pypolar3/
├── pyproject.toml
├── installer/
│   ├── launcher.py              # Frozen-app entry point for PyInstaller
│   ├── pypolar.spec             # Cross-platform PyInstaller spec (.app / .exe / Linux)
│   ├── build_app.py             # Build helper: macOS .dmg, Windows .zip, Linux .deb/.AppImage
│   ├── windows_installer.iss    # Inno Setup 6 script for Windows Setup.exe
│   └── publish_pypi.py          # PyPI validation, build, and upload helper
├── docs/
│   ├── PyPOLAR_documentation.md # Editable Markdown documentation (v3.0.0)
│   └── build_docs_pdf.py        # Generates pypolar/PyPOLAR_documentation.pdf
├── pypolar/
│   ├── __init__.py
│   ├── __main__.py
│   ├── config.py                # Version, URLs, asset paths, defaults
│   ├── theme.py                 # Modern dark charcoal palette & Qt QSS stylesheet
│   ├── core/
│   │   ├── math_utils.py        # Circular stats, edge tangents, matching, rotations
│   │   ├── models.py            # Stack, DataStack, Variable, ROI
│   │   ├── analysis.py          # Harmonic & 4POLAR physics, ROI masks, stats rows
│   │   ├── calibration.py       # 1PF disk cones, 4POLAR K-matrices, batch ranking
│   │   └── registration.py      # 4POLAR bead alignment & quadrant slicing
│   ├── io/
│   │   ├── readers.py           # TIFF, mask, ROI (.pyroi/.roi/.zip), .pyfig, .pyreg
│   │   └── writers.py           # CSV, MAT, Excel, GIF, masks, figures, batch merge
│   ├── plotting/
│   │   ├── toolbar.py           # QtAgg canvas & dark-themed NavigationToolbar2QT
│   │   └── figures.py           # Composite, sticks, histograms, fits, calibration plots
│   └── ui/
│       ├── widgets.py           # Icon tinting, ToggleSwitch, CardFrame, prompts
│       ├── roi_manager.py       # Native QTableWidget ROI Manager dialog
│       ├── dialogs.py           # Crop Manager, threaded 1PF Calibration, Registration
│       ├── platform_integration.py # QFontDatabase fonts, menus, OS associations, updates
│       └── app.py               # Main Polarimetry QMainWindow
└── tests/                       # Unit tests for core math, analysis, IO, and theme
```

## Assets

Place the existing PyPOLAR asset folders and icons directly inside `pypolar/`:
- `pypolar/icons/`
- `pypolar/fonts/`
- `pypolar/diskcones/`
- `pypolar/calibration/`
- `pypolar/main_icon.ico` / `pypolar/main_icon.icns`

All asset paths are resolved centrally via `pypolar.config`.

## Installation & Usage

### Option 1: Standalone Desktop Installers (No Python Required)

Download the installer for your OS from the [GitHub Releases](https://github.com/cchandre/Polarimetry/releases) page:

- **macOS (`PyPOLAR-3.0.0-macOS-Silicon.dmg` for Apple Silicon or `PyPOLAR-3.0.0-macOS-Intel.dmg` for Intel):**
  1. Double-click the `.dmg` file to mount `PyPOLAR_installer`.
  2. Drag `PyPOLAR.app` onto the **Applications** folder shortcut and eject `PyPOLAR_installer`.
  3. `.pyroi`, `.pyreg`, and `.pyfig` files automatically use `pyroi.icns`, `pyreg.icns`, and `pyfig.icns` via macOS LaunchServices.
- **Windows (`PyPOLAR-3.0.0-Windows-Setup.exe` or portable `PyPOLAR-3.0.0-Windows.zip`):**
  - **Installer:** Run `PyPOLAR-3.0.0-Windows-Setup.exe` (installs Start Menu/Desktop shortcuts and associates `.pyroi`, `.pyreg`, and `.pyfig` with `pyroi.ico`, `pyreg.ico`, and `pyfig.ico`).
  - **Portable ZIP:** Extract `PyPOLAR-3.0.0-Windows.zip` and run `PyPOLAR\PyPOLAR.exe` (registers file icons for the current user automatically on first launch).
- **Linux (`PyPOLAR-3.0.0-Linux-x86_64.AppImage` or `PyPOLAR-3.0.0-Linux-amd64.deb`):**
  - **Universal AppImage (any distro, no sudo):**
    ```bash
    chmod +x PyPOLAR-3.0.0-Linux-x86_64.AppImage
    ./PyPOLAR-3.0.0-Linux-x86_64.AppImage
    ```
  - **Debian / Ubuntu / Mint (`.deb` installer):**
    ```bash
    sudo apt install ./PyPOLAR-3.0.0-Linux-amd64.deb
    pypolar
    ```

### Option 2: Install via PyPI (`Polarimetry`, Python 3.9+)

Published on PyPI under the distribution name **`Polarimetry`** (works on macOS, Windows, and Linux):

```bash
# Create and activate a virtual environment (recommended)
python3 -m venv pypolar_env
source pypolar_env/bin/activate            # macOS / Linux
# pypolar_env\Scripts\Activate.ps1         # Windows PowerShell
# pypolar_env\Scripts\activate             # Windows Command Prompt

# Install or upgrade PyPOLAR
python3 -m pip install --upgrade Polarimetry

# Launch the desktop GUI
pypolar
# or
python3 -m pypolar
```

For headless CLI batch processing (no GUI required):

```bash
pypolar --batch path/to/folder --parameters parameters.json --ilow auto:otsu --summary-csv summary.csv
```

### Option 3: Local Development from Source

```bash
git clone https://github.com/cchandre/Polarimetry.git
cd Polarimetry/pypolar3
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pypolar
```

## Running Tests

```bash
pytest
# or with standard library unittest:
python -m unittest discover -s tests -v
```

## Publishing to PyPI

### Automated via GitHub Actions (Recommended)

The workflow in `.github/workflows/publish-pypi.yml` uses **PyPI Trusted Publishing (OIDC)**—no API tokens required:

1. In PyPI (`https://pypi.org/manage/project/Polarimetry/settings/publishing/`), add a GitHub Actions Trusted Publisher for repository `cchandre/Polarimetry`, workflow `publish-pypi.yml`, environment `pypi` (and optionally repeat on TestPyPI with environment `testpypi`).
2. Bump the version in both `pyproject.toml` and `pypolar/config.py`.
3. Create and publish a GitHub Release tagged `vX.Y.Z` (e.g. `v3.0.0`)—or trigger **Publish to PyPI** manually from the GitHub Actions tab to test on **TestPyPI** first.

### Manual Upload from Laptop

```bash
pip install -e ".[release]"

# 1. Validate metadata, version sync, and assets
python installer/publish_pypi.py --check

# 2. Build sdist + wheel into dist_pypi/ and run strict twine check
python installer/publish_pypi.py --build-only

# 3. Upload to TestPyPI (dry run) or PyPI
python installer/publish_pypi.py --testpypi
python installer/publish_pypi.py --pypi
```

## Building Standalone Desktop Installers (macOS, Windows, Linux)

PyInstaller compiles native executables for the host operating system, so run each build on its target OS—or trigger `.github/workflows/release-installers.yml` on GitHub Actions to build all three platforms automatically (`.dmg`, `Setup.exe`, `.zip`, `.deb`, and `.AppImage`) and attach them to a GitHub Release.

> **Note on virtual environment names:** `pypolar_env` (above) and `.venv` (below) are both standard Python `venv` environments—only the folder name differs. `.venv` is simply the conventional hidden folder name used inside a cloned source directory (and is already listed in `.gitignore`).

### macOS (`.app` & `.dmg`)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[build]"

# Validate assets (icons, fonts, diskcones, calibration, document .icns)
python installer/build_app.py --check

# Build dist/PyPOLAR.app + styled dist/PyPOLAR-3.0.0-macOS-Silicon.dmg (or -Intel.dmg)
python installer/build_app.py --dmg

# Repackage only the .dmg if dist/PyPOLAR.app is already built
python installer/build_app.py --dmg-only
```

### Windows (`.exe`, `.zip`, & `Setup.exe`)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1    # If blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -e ".[build]"

python installer\build_app.py --check
python installer\build_app.py --zip

# Optional: build single-file Windows Setup.exe with Inno Setup 6
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\windows_installer.iss
```

Outputs: `dist\PyPOLAR\PyPOLAR.exe`, `dist\PyPOLAR-3.0.0-Windows.zip`, and `dist\PyPOLAR-3.0.0-Windows-Setup.exe`.

### Linux (`.deb`, `.AppImage`, & `.zip`)

```bash
# Install Qt6 / OpenCV runtime libraries (Ubuntu / Debian)
sudo apt-get update
sudo apt-get install -y python3-venv libgl1 libegl1 libxkbcommon0 libdbus-1-3 libxcb-cursor0

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[build]"

python installer/build_app.py --check

# Build dist/PyPOLAR/PyPOLAR + .deb installer + single-file .AppImage (requires appimagetool)
python installer/build_app.py --deb --appimage

# Or build a portable ZIP archive
python installer/build_app.py --zip
```

You can also invoke PyInstaller directly with `pyinstaller --clean --noconfirm installer/pypolar.spec`.
