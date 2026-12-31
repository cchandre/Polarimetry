"""Calibration data loading, disk-cone lookup tables, and 1PF calibration ranking."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.io import loadmat

from pypolar.config import CALIBRATION_DIR, DISKCONES_DIR
from pypolar.core.models import COLORWHEEL_TOKEN, resolve_colormap

logger = logging.getLogger(__name__)

NO_DISTORTION_DISK = "Disk_Ga0_Pa0_Ta0_Gb0_Pb0_Tb0_Gc0_Pc0_Tc0"

CALIBRATION_CSV_HEADER: List[str] = [
    "File",
    "ROI",
    "MeanRho",
    "StdRho",
    "MeanPsi",
    "StdPsi",
    "MeanInt",
    "StdInt",
    "ILow",
    "N",
    "Calibration",
    "dark",
    "offset",
    "polarization",
    "bin width",
    "bin height",
]


class Calibration:
    """Calibration model for 1PF disk-cone lookup tables and 4POLAR K-matrices."""

    DICT_1PF: Dict[str, Tuple[str, int]] = {
        "no distortions": (NO_DISTORTION_DISK, 0),
        "488 (August 2026)": (
            "Disk_Ga-0.1_Pa0_Ta45_Gb0.1_Pb10_Tb45_Gc-0.2_Pc0_Tc0",
            60,
        ),
        "561 (April 2026)": (
            "Disk_Ga0.1_Pa20_Ta0_Gb0_Pb10_Tb45_Gc0.2_Pc0_Tc0",
            60,
        ),
        "640 (April 2026)": (
            "Disk_Ga0.2_Pa10_Ta0_Gb-0.1_Pb20_Tb0_Gc0.2_Pc0_Tc0",
            60,
        ),
        "other": (NO_DISTORTION_DISK, 0),
    }

    DICT_4POLAR: Dict[str, Tuple[str, int]] = {
        "no distortions": ("Calib_th", 0),
        "Calib_20231009_2D": ("Calib_20231009_2D", 0),
        "other": ("Calib_th", 0),
    }

    TARGET_VARIABLES: Tuple[str, ...] = ("RoTest", "PsiTest", "NbMapValues")

    def __init__(
        self,
        method: str = "1PF",
        label: str = "no distortions",
        *,
        file_path: Optional[Path] = None,
        interactive: bool = True,
    ) -> None:
        self.name: str = " "
        self.offset_default: int = 0
        self.RhoPsi: Optional[np.ndarray] = None
        self.RhoCosSinPsi: Optional[np.ndarray] = None
        self.xy: Optional[Tuple[np.ndarray, np.ndarray]] = None
        self.Kmat: Optional[np.ndarray] = None
        self.invKmat: Optional[np.ndarray] = None

        if method == "1PF":
            self._init_1pf(label, file_path=file_path, interactive=interactive)
        elif method.startswith("4POLAR"):
            self._init_4polar(
                method, label, file_path=file_path, interactive=interactive
            )

    def _init_1pf(
        self,
        label: str,
        *,
        file_path: Optional[Path],
        interactive: bool,
    ) -> None:
        entry = self.DICT_1PF.get(label)
        if entry is None and file_path is None:
            logger.warning("Unknown 1PF calibration label: %r", label)
            return

        default_name, default_offset = entry if entry is not None else (" ", 0)
        target_file = file_path

        if target_file is None:
            if label == "other":
                if not interactive:
                    return
                from PySide6.QtWidgets import QFileDialog

                selected, _ = QFileDialog.getOpenFileName(
                    None,
                    "Select Disk Cone File",
                    str(Path.home()),
                    "MAT files (*.mat)",
                )
                if not selected:
                    return
                target_file = Path(selected)
                default_offset = 0
            else:
                target_file = DISKCONES_DIR / f"{default_name}.mat"

        try:
            self.define_disk(target_file)
            self.offset_default = default_offset
        except Exception as exc:
            logger.error("Failed to load 1PF disk cone '%s': %s", target_file, exc)
            if interactive:
                from PySide6.QtWidgets import QMessageBox

                QMessageBox.critical(
                    None,
                    "Calibration Data",
                    "Incorrect disk cone.\nPlease select another file.",
                )
            self.name = " "
            self.offset_default = 0

    def _init_4polar(
        self,
        method: str,
        label: str,
        *,
        file_path: Optional[Path],
        interactive: bool,
    ) -> None:
        entry = self.DICT_4POLAR.get(label)
        if entry is None and file_path is None:
            logger.warning("Unknown 4POLAR calibration label: %r", label)
            return

        default_name, default_offset = entry if entry is not None else (" ", 0)
        dim = int(method[-2])
        target_file = file_path

        if target_file is None:
            if label == "no distortions":
                stem = f"Calib_th_{dim}D"
                target_file = CALIBRATION_DIR / f"{stem}.txt"
            elif label == "other":
                if not interactive:
                    return
                from PySide6.QtWidgets import QFileDialog

                selected, _ = QFileDialog.getOpenFileName(
                    None,
                    "Select Calibration File",
                    str(Path.home()),
                    "TXT files (*.txt)",
                )
                if not selected:
                    return
                target_file = Path(selected)
                default_offset = 0
            else:
                target_file = CALIBRATION_DIR / f"{default_name}.txt"

        try:
            self.load_4polar_matrix(target_file, dim=dim)
            self.offset_default = default_offset
        except Exception as exc:
            logger.error(
                "Failed to load 4POLAR calibration matrix '%s': %s", target_file, exc
            )
            if interactive:
                from PySide6.QtWidgets import QMessageBox

                QMessageBox.critical(
                    None,
                    "Calibration Data",
                    "Incorrect calibration data.\nPlease select another file.",
                )
            self.name = " "
            self.offset_default = 0

    def define_disk(self, disk_file: Path) -> None:
        """Load a 1PF ``.mat`` disk-cone lookup table from ``disk_file``."""
        disk_file = Path(disk_file)
        disk = loadmat(
            str(disk_file),
            variable_names=list(self.TARGET_VARIABLES),
            squeeze_me=True,
        )
        rho_deg = np.array(disk["RoTest"], dtype=np.float64)
        psi_deg = np.array(disk["PsiTest"], dtype=np.float64)
        self.RhoPsi = np.moveaxis(np.stack((rho_deg, psi_deg)), 0, -1)
        # Precompute branch-cut-free axial representation (cos 2*rho, sin 2*rho, psi)
        # so bilinear interpolation never averages across the 0/180 deg seam.
        rad2 = np.deg2rad(2.0 * rho_deg)
        self.RhoCosSinPsi = np.stack((np.cos(rad2), np.sin(rad2), psi_deg), axis=-1)
        grid = np.linspace(-1.0, 1.0, int(disk["NbMapValues"]), dtype=np.float64)
        self.xy = (grid, grid)
        self.name = disk_file.stem

    def set_4polar_matrix(
        self,
        matrix: np.ndarray,
        dim: int,
        *,
        name: Optional[str] = None,
    ) -> None:
        """Validate and apply a 4POLAR calibration matrix of shape ``(4, dim + 1)``."""
        arr = np.asarray(matrix, dtype=np.float64)
        expected_shape = (4, dim + 1)
        if arr.shape != expected_shape:
            raise ValueError(
                f"Expected 4POLAR {dim}D calibration matrix shape {expected_shape}, got {arr.shape}"
            )
        if not np.all(np.isfinite(arr)):
            raise ValueError("Calibration matrix contains non-finite values.")
        inv_k = np.linalg.pinv(arr)
        self.Kmat = arr.copy()
        self.invKmat = inv_k
        if name is not None:
            self.name = name

    def load_4polar_matrix(self, matrix_file: Path, dim: int) -> None:
        """Load and pseudo-invert a 4POLAR calibration matrix file."""
        matrix_file = Path(matrix_file)
        raw = np.genfromtxt(str(matrix_file), dtype=np.float64, encoding="utf-8-sig")
        self.set_4polar_matrix(raw, dim=dim, name=matrix_file.stem)

    def display(self, colorblind: bool = False) -> None:
        """Display the loaded 1PF ``Rho`` and ``Psi`` disk-cone maps."""
        if self.RhoPsi is None:
            return
        import matplotlib.pyplot as plt
        from mpl_toolkits.axes_grid1 import make_axes_locatable

        fig, axs = plt.subplots(ncols=2, figsize=(13, 8))
        fig.type = "Disk Cone"  # type: ignore[attr-defined]
        fig.var = None  # type: ignore[attr-defined]
        if fig.canvas.manager is not None:
            fig.canvas.manager.set_window_title(f"Disk Cone: {self.name}")

        labels = ("Rho test", "Psi test")
        cmaps = (
            (resolve_colormap(COLORWHEEL_TOKEN), "viridis")
            if colorblind
            else ("hsv", "jet")
        )
        for idx, (label, cmap, ax) in enumerate(zip(labels, cmaps, axs)):
            h = ax.imshow(
                self.RhoPsi[:, :, idx],
                cmap=cmap,
                interpolation="nearest",
                origin="lower",
                extent=[-1, 1, -1, 1],
                vmin=0,
                vmax=180,
            )
            ax.set_title(label)
            ax.set_xlabel("$B_2$")
            ax.set_ylabel("$A_2$")
            fig.colorbar(
                h, cax=make_axes_locatable(ax).append_axes("right", size="7%", pad="2%")
            )
            h.format_cursor_data = lambda _value: ""

        plt.subplots_adjust(wspace=0.4)
        ny, nx = self.RhoPsi.shape[:2]

        def _make_formatter(channel: int, symbol: str):
            def _format(xval: float, yval: float) -> str:
                col = int(np.clip((xval + 1) / 2 * nx, 0, nx - 1))
                row = int(np.clip((yval + 1) / 2 * ny, 0, ny - 1))
                val = self.RhoPsi[row, col, channel]  # type: ignore[index]
                return f"(B2={xval:.2f}, A2={yval:.2f})\n {symbol}={val:.0f}\u00B0"

            return _format

        axs[0].format_coord = _make_formatter(0, "\u03C1")
        axs[1].format_coord = _make_formatter(1, "\u03C8")
        from pypolar.plotting.figures import apply_figure_theme

        apply_figure_theme(fig)

    @classmethod
    def list_labels(cls, method: str) -> List[str]:
        """Return available calibration preset labels for ``method``."""
        if method == "1PF":
            return list(cls.DICT_1PF.keys())
        if method == "4POLAR 3D":
            return [k for k in cls.DICT_4POLAR.keys() if not k.endswith("_2D")]
        if method.startswith("4POLAR"):
            return list(cls.DICT_4POLAR.keys())
        return [" "]

    def list(self, method: str) -> List[str]:
        """Backward-compatible alias for :meth:`list_labels`."""
        return self.list_labels(method)


def format_calibration_data(
    data: Sequence[Sequence[Any]], header: Sequence[str]
) -> Tuple[List[List[Any]], List[str]]:
    """Insert a sequential ``DiskNumber`` column right after ``Calibration``."""
    new_header = list(header)
    cal_idx = new_header.index("Calibration")
    target_idx = cal_idx + 1
    new_header.insert(target_idx, "DiskNumber")

    disk_map: Dict[str, int] = {}
    disk_index = 1
    formatted_data: List[List[Any]] = []
    for row in data:
        new_row = list(row)
        disk_name = str(new_row[cal_idx])
        if disk_name not in disk_map:
            disk_map[disk_name] = disk_index
            disk_index += 1
        new_row.insert(target_idx, disk_map[disk_name])
        formatted_data.append(new_row)
    return formatted_data, new_header


def organize_per_disk(
    data: Sequence[Sequence[Any]], header: Sequence[str]
) -> Dict[str, Dict[str, Any]]:
    """Group calibration CSV rows by disk name and compute ``std_psi`` for each disk."""
    cols = ("Calibration", "DiskNumber", "MeanPsi", "MeanRho")
    idx = {name: header.index(name) for name in cols}
    disk_data: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"index": None, "psi_values": [], "rho_values": []}
    )
    for row in data:
        name = str(row[idx["Calibration"]])
        entry = disk_data[name]
        entry["index"] = int(row[idx["DiskNumber"]])
        entry["psi_values"].append(float(row[idx["MeanPsi"]]))
        entry["rho_values"].append(float(row[idx["MeanRho"]]))

    for details in disk_data.values():
        arr = np.asarray(details["psi_values"], dtype=float)
        finite = arr[np.isfinite(arr)]
        details["std_psi"] = float(np.std(finite)) if finite.size else float("inf")
    return dict(disk_data)


def get_lowest_std_psi(
    disk_data: Dict[str, Dict[str, Any]], count: int
) -> Tuple[Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Return the ``count`` disks with lowest ``std_psi`` plus the no-distortion disk."""
    no_distortion = disk_data.get(NO_DISTORTION_DISK)

    def _rank_key(item: Tuple[str, Dict[str, Any]]) -> float:
        val = float(item[1].get("std_psi", float("inf")))
        return val if np.isfinite(val) else float("inf")

    sorted_items = sorted(disk_data.items(), key=_rank_key)
    return dict(sorted_items[:count]), no_distortion


def default_4polar_export_filename(
    dim: int, *, today: Optional[date] = None
) -> str:
    """Return the default 4POLAR calibration export filename ``Calib_YYMMDD_nD.txt``."""
    day = date.today() if today is None else today
    return f"Calib_{day:%y%m%d}_{int(dim)}D.txt"


def save_4polar_matrix(matrix: np.ndarray, file: Path) -> Path:
    """Write a 4POLAR calibration matrix to a tab-delimited ``.txt`` file."""
    arr = np.asarray(matrix, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] != 4 or arr.shape[1] not in (3, 4):
        raise ValueError(
            f"Expected 4POLAR calibration matrix shape (4, 3) or (4, 4), got {arr.shape}"
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError("Calibration matrix contains non-finite values.")
    out_path = Path(file)
    if out_path.suffix.lower() != ".txt":
        out_path = out_path.with_name(out_path.name + ".txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def _fmt(val: float) -> str:
        if val == 0.0:
            return "0"
        if abs(val - round(val, 4)) < 1e-9:
            return f"{val:.4f}"
        return f"{val:.6g}"

    lines = ["\t".join(_fmt(float(v)) for v in row) for row in arr]
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
