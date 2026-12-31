"""Central configuration, metadata, and asset path definitions for PyPOLAR."""

from __future__ import annotations

import platform
import sys
from datetime import date
from pathlib import Path
from typing import Dict, Tuple

__version__ = "3.0.1"

VERSION_DATES: Dict[str, str] = {
    "2.1": "December 5, 2022",
    "2.2": "January 22, 2023",
    "2.3": "January 28, 2023",
    "2.4": "February 2, 2023",
    "2.4.1": "February 25, 2023",
    "2.4.2": "March 2, 2023",
    "2.4.3": "March 13, 2023",
    "2.4.4": "March 29, 2023",
    "2.4.5": "May 10, 2023",
    "2.5": "May 23, 2023",
    "2.5.3": "October 11, 2023",
    "2.6": "October 16, 2023",
    "2.6.2": "April 4, 2024",
    "2.6.3": "July 18, 2024",
    "2.6.4": "October 21, 2024",
    "2.7.0": "January 6, 2025",
    "2.7.1": "February 21, 2025",
    "2.8.0": "May 10, 2025",
    "2.8.1": "May 24, 2025",
    "2.9.0": "January 6, 2026",
    "2.9.1": "January 17, 2026",
    "2.9.2": "April 29, 2026",
    "2.9.3": "June 22, 2026",
    "2.9.4": "August 24, 2026",
    "3.0.0": "December 29, 2026",
    "3.0.1": "December 31, 2026",
}

__version_date__ = VERSION_DATES.get(
    __version__, date.today().strftime("%B %d, %Y")
)

# Platform
OS_NAME: str = platform.system()


def resolve_package_dir() -> Path:
    """Resolve the ``pypolar`` package/asset directory in source or PyInstaller frozen builds."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass is not None:
            bundled = Path(meipass) / "pypolar"
            if bundled.exists():
                return bundled
    return Path(__file__).resolve().parent


# Package & asset paths
PACKAGE_DIR: Path = resolve_package_dir()
ICONS_DIR: Path = PACKAGE_DIR / "icons"
FONTS_DIR: Path = PACKAGE_DIR / "fonts"
DISKCONES_DIR: Path = PACKAGE_DIR / "diskcones"
CALIBRATION_DIR: Path = PACKAGE_DIR / "calibration"
PDF_DOC_PATH: Path = PACKAGE_DIR / "PyPOLAR_documentation.pdf"

# User configuration directory
APP_DIR: Path = Path.home() / ".pypolar"

# External links & contacts
URL_GITHUB: str = "https://github.com/cchandre/Polarimetry"
URL_WIKI: str = f"{URL_GITHUB}/wiki"
URL_CITE: str = f"{URL_WIKI}/cite-pypolar"
URL_PUBLICATIONS: str = f"{URL_WIKI}/Publications"
URL_RELEASES_API: str = (
    "https://api.github.com/repos/cchandre/Polarimetry/releases/latest"
)
URL_PDF: str = (
    "https://cdn.jsdelivr.net/gh/cchandre/Polarimetry@master/"
    "pypolar3/pypolar/PyPOLAR_documentation.pdf"
)
URL_FRESNEL: str = "https://www.fresnel.fr/polarimetry"
URL_COLORBAR_NOTEBOOK: str = (
    "https://colab.research.google.com/drive/"
    "1Ho8kU1yYrtltQ0xPs5SB9osiB2fRG4SJ?usp=sharing"
)
CONTACT_EMAIL: str = "cristel.chandre@cnrs.fr"

# Supported polarimetry methods
POLARIMETRY_METHODS: Tuple[str, ...] = (
    "1PF",
    "CARS",
    "SRS",
    "SHG",
    "2PF",
    "4POLAR 2D",
    "4POLAR 3D",
)

# Variables eligible for concatenation / histogram merging
MERGEABLE_VARIABLES: Tuple[str, ...] = (
    "Rho",
    "Rho_contour",
    "Rho_angle",
    "Psi",
    "S2",
    "S4",
    "S_SHG",
    "Eta",
    "Int",
)

# Default UI geometry constants
SIDEBAR_WIDTH: int = 212
TOOL_RAIL_WIDTH: int = 60
DEFAULT_WINDOW_ASPECT: float = 1.45
DEFAULT_WINDOW_SIZE: Tuple[int, int] = (int(round(760 * DEFAULT_WINDOW_ASPECT)), 760)
DEFAULT_FIGSIZE_INCHES: Tuple[float, float] = (5.5, 5.5)

# Analysis defaults
DEFAULT_CHI2_THRESHOLD: float = 500.0
MIN_1PF_DARK_VALUE: float = 480.0
DEFAULT_DARK_CELL_SIZE: int = 20
DEFAULT_SIFT_CONTRAST_THRESHOLD: float = 0.04
DEFAULT_SIFT_SIGMA: float = 1.6
