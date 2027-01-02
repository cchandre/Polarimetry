# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for building standalone PyPOLAR (.app / .exe) bundles.

Usage (from repository root):
    pyinstaller --clean --noconfirm installer/pypolar.spec
or via the helper script:
    python installer/build_app.py
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT_DIR = Path(SPECPATH).resolve().parent
PKG_DIR = ROOT_DIR / "pypolar"

# Read version without importing GUI/Matplotlib backends during spec evaluation
sys.path.insert(0, str(ROOT_DIR))
from pypolar.config import __version__  # noqa: E402

IS_MACOS = sys.platform == "darwin"
IS_WINDOWS = sys.platform.startswith("win")

# Runtime asset directories & application icons bundled under pypolar/
datas = [
    (str(PKG_DIR / "icons"), "pypolar/icons"),
    (str(PKG_DIR / "fonts"), "pypolar/fonts"),
    (str(PKG_DIR / "diskcones"), "pypolar/diskcones"),
    (str(PKG_DIR / "calibration"), "pypolar/calibration"),
]
for icon_file in ("main_icon.icns", "main_icon.ico", "PyPOLAR_documentation.pdf"):
    candidate = PKG_DIR / icon_file
    if candidate.exists():
        datas.append((str(candidate), "pypolar"))

# Place macOS document icons directly at bundle resource root so LaunchServices
# resolves CFBundleTypeIconFile / UTTypeIconFile for .pyroi, .pyreg, .pyfig.
if IS_MACOS:
    for doc_icon in ("pyroi.icns", "pyreg.icns", "pyfig.icns"):
        candidate = PKG_DIR / "icons" / doc_icon
        if candidate.exists():
            datas.append((str(candidate), "."))

# Scientific package metadata / colormaps / schemas
datas += collect_data_files("colorcet")
datas += collect_data_files("skimage")

hiddenimports = [
    "matplotlib.backends.backend_qtagg",
    "matplotlib.backends.backend_pdf",
    "matplotlib.backends.backend_svg",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "scipy.ndimage",
    "scipy.optimize",
    "scipy.interpolate",
    "scipy.signal",
    "skimage.exposure",
    "skimage.filters",
    "skimage.measure",
    "colorcet",
    "roifile",
    "tifffile",
    "openpyxl",
    "joblib",
    "cv2",
]
if importlib.util.find_spec("scipy.special._cdflib") is not None:
    hiddenimports.append("scipy.special._cdflib")
hiddenimports += collect_submodules("pypolar")

# Trim unused GUI toolkits & heavy Qt modules to keep bundle size lean
excludes = [
    "tkinter",
    "_tkinter",
    "customtkinter",
    "tksheet",
    "PyQt5",
    "PyQt6",
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQml",
    "PySide6.QtSql",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
]

app_icon = None
if IS_MACOS and (PKG_DIR / "main_icon.icns").exists():
    app_icon = str(PKG_DIR / "main_icon.icns")
elif IS_WINDOWS and (PKG_DIR / "main_icon.ico").exists():
    app_icon = str(PKG_DIR / "main_icon.ico")

a = Analysis(
    [str(ROOT_DIR / "installer" / "launcher.py")],
    pathex=[str(ROOT_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PyPOLAR",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=app_icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PyPOLAR",
)

if IS_MACOS:
    app = BUNDLE(
        coll,
        name="PyPOLAR.app",
        icon=app_icon,
        bundle_identifier="fr.cnrs.fresnel.pypolar",
        version=__version__,
        info_plist={
            "CFBundleName": "PyPOLAR",
            "CFBundleDisplayName": "PyPOLAR",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": os.environ.get(
                "PYPOLAR_MACOS_MIN_VERSION", "12.0"
            ),
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "PyPOLAR ROI",
                    "CFBundleTypeExtensions": ["pyroi"],
                    "CFBundleTypeIconFile": "pyroi",
                    "CFBundleTypeIconSystemGenerated": 0,
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Owner",
                    "LSItemContentTypes": ["fr.cnrs.fresnel.pypolar.pyroi"],
                },
                {
                    "CFBundleTypeName": "PyPOLAR Registration",
                    "CFBundleTypeExtensions": ["pyreg"],
                    "CFBundleTypeIconFile": "pyreg",
                    "CFBundleTypeIconSystemGenerated": 0,
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Owner",
                    "LSItemContentTypes": ["fr.cnrs.fresnel.pypolar.pyreg"],
                },
                {
                    "CFBundleTypeName": "PyPOLAR Figure",
                    "CFBundleTypeExtensions": ["pyfig"],
                    "CFBundleTypeIconFile": "pyfig",
                    "CFBundleTypeIconSystemGenerated": 0,
                    "CFBundleTypeRole": "Viewer",
                    "LSHandlerRank": "Owner",
                    "LSItemContentTypes": ["fr.cnrs.fresnel.pypolar.pyfig"],
                },
                {
                    "CFBundleTypeName": "TIFF Image Stack",
                    "CFBundleTypeExtensions": ["tif", "tiff"],
                    "CFBundleTypeRole": "Viewer",
                    "LSHandlerRank": "Alternate",
                    "LSItemContentTypes": ["public.tiff"],
                },
            ],
            "UTExportedTypeDeclarations": [
                {
                    "UTTypeIdentifier": "fr.cnrs.fresnel.pypolar.pyroi",
                    "UTTypeDescription": "PyPOLAR ROI",
                    "UTTypeConformsTo": ["public.data"],
                    "UTTypeIconFile": "pyroi",
                    "UTTypeTagSpecification": {
                        "public.filename-extension": ["pyroi"],
                        "public.mime-type": ["application/x-pypolar-roi"],
                    },
                },
                {
                    "UTTypeIdentifier": "fr.cnrs.fresnel.pypolar.pyreg",
                    "UTTypeDescription": "PyPOLAR Registration",
                    "UTTypeConformsTo": ["public.data"],
                    "UTTypeIconFile": "pyreg",
                    "UTTypeTagSpecification": {
                        "public.filename-extension": ["pyreg"],
                        "public.mime-type": ["application/x-pypolar-registration"],
                    },
                },
                {
                    "UTTypeIdentifier": "fr.cnrs.fresnel.pypolar.pyfig",
                    "UTTypeDescription": "PyPOLAR Figure",
                    "UTTypeConformsTo": ["public.data"],
                    "UTTypeIconFile": "pyfig",
                    "UTTypeTagSpecification": {
                        "public.filename-extension": ["pyfig"],
                        "public.mime-type": ["application/x-pypolar-figure"],
                    },
                },
            ],
        },
    )
