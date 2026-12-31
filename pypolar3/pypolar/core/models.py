"""Core domain models for PyPOLAR (Stack, DataStack, Variable, ROI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.ndimage import rotate, uniform_filter

from pypolar.config import DEFAULT_DARK_CELL_SIZE
from pypolar.core.math_utils import (
    adjust,
    circularmean,
    image_axis_limits,
    wrapto180,
)
from pypolar.theme import DEFAULT_FONTSIZE

# Symbolic name resolved lazily to colorcet.m_colorwheel so core models can
# be imported without requiring matplotlib/colorcet at import time.
COLORWHEEL_TOKEN = "colorcet:m_colorwheel"


def resolve_colormap(cmap_spec: Any) -> Any:
    """Resolve a colormap specification (name, token, or Colormap object)."""
    if cmap_spec == COLORWHEEL_TOKEN:
        from colorcet import m_colorwheel

        return m_colorwheel
    if isinstance(cmap_spec, str):
        import matplotlib as mpl

        return mpl.colormaps[cmap_spec]
    return cmap_spec


def roi_imagej_to_pypolar(roi: Any, indx: int) -> Dict[str, Any]:
    """Convert an ImageJ ROI object (from ``roifile``) to a PyPOLAR ROI dict."""
    raw_coords = roi.coordinates()
    if raw_coords is None:
        raise ValueError(f"ImageJ ROI '{getattr(roi, 'name', '')}' has no coordinates.")
    coords = np.asarray(raw_coords, dtype=float)
    if coords.ndim != 2 or coords.shape[0] == 0 or coords.shape[1] < 2:
        raise ValueError(
            f"ImageJ ROI '{getattr(roi, 'name', '')}' has invalid coordinates shape {coords.shape}."
        )
    vertices = np.asarray([coords[:, 0], coords[:, 1]])
    label = (float(coords[0, 0]), float(coords[0, 1]))
    return {
        "indx": indx,
        "label": label,
        "vertices": vertices,
        "ILow": 0,
        "label 1": getattr(roi, "name", "") or "",
        "label 2": "",
        "label 3": "",
        "select": True,
    }


@dataclass(frozen=True)
class VariableSpec:
    """Static metadata describing a polarimetry output variable."""

    indx: int
    type_histo: Tuple[str, ...]
    latex: str
    colormap: Tuple[str, str]
    unicode: str


class Stack:
    """Raw polarimetry image stack loaded from a TIFF file."""

    def __init__(self, file: Path) -> None:
        self.file: Path = Path(file)
        self.folder: Path = self.file.parent
        self.name: str = self.file.name
        self.stem: str = self.file.stem
        self.height: int = 0
        self.width: int = 0
        self.nangle: int = 0
        self.display: str = "{:.0f}"
        self.dark: float = 0.0
        self.values: np.ndarray = np.array([])
        self.intensity: np.ndarray = np.array([])

    def get_intensity(
        self,
        dark: float = 0.0,
        bin_size: Sequence[int] = (1, 1),
    ) -> np.ndarray:
        """Compute total dark-subtracted intensity with optional spatial binning."""
        intensity = np.sum(np.maximum(self.values.astype(float) - dark, 0.0), axis=0)
        bw, bh = int(bin_size[0]), int(bin_size[1])
        if bw <= 1 and bh <= 1:
            return intensity
        return uniform_filter(intensity, size=(bh, bw), mode="reflect")

    def compute_dark(self, size_cell: int = DEFAULT_DARK_CELL_SIZE) -> float:
        """Estimate the dark background level from the darkest image cell across all angles.

        Uses the angle-averaged intensity per cell (avoiding bias from structures
        polarized along angle 0) and the median of non-zero pixels inside the
        darkest cell (robust to hot pixels and cosmic rays).
        """
        if self.values.size == 0:
            return 0.0
        cell = min(size_cell, self.height, self.width)
        if cell <= 0:
            return 0.0
        ny, nx = self.height // cell, self.width // cell
        view = self.values[:, : ny * cell, : nx * cell]
        blocks = view.reshape(self.nangle, ny, cell, nx, cell)
        masked_blocks = np.ma.masked_equal(blocks, 0)
        m_im_cg = masked_blocks.mean(axis=(0, 2, 4))
        if np.ma.is_masked(m_im_cg) and m_im_cg.count() == 0:
            return 0.0
        ind_i, ind_j = np.unravel_index(int(np.argmin(m_im_cg)), m_im_cg.shape)
        darkest_block_all_angles = blocks[:, ind_i, :, ind_j, :]
        final_mask = np.ma.masked_equal(darkest_block_all_angles, 0)
        if final_mask.count() == 0:
            return 0.0
        return float(np.ma.median(final_mask))


class DataStack:
    """Processed polarimetry stack holding computed variables, ROIs, and fit data."""

    def __init__(self, stack: Stack) -> None:
        self.file: Path = stack.file
        self.folder: Path = stack.folder
        self.name: str = stack.name
        self.stem: str = stack.stem
        self.method: str = ""
        self.height: int = stack.height
        self.width: int = stack.width
        self.nangle: int = stack.nangle
        self.display: str = stack.display
        self.dark: float = stack.dark
        self.intensity: np.ndarray = stack.intensity
        self.field: np.ndarray = np.array([])
        self.field_fit: np.ndarray = np.array([])
        self.chi2: np.ndarray = np.array([])
        self.rois: List[Dict[str, Any]] = []
        self.vars: List[Variable] = []
        self.added_vars: List[Variable] = []
        self.xmap: np.ndarray = np.array([])
        self.ymap: np.ndarray = np.array([])
        self.xct: np.ndarray = np.array([])
        self.yct: np.ndarray = np.array([])
        self.intmap: np.ndarray = np.array([])

    def get_var(self, name: str) -> Optional[Variable]:
        """Look up a computed :class:`Variable` by name, or return ``None``."""
        return next((var for var in self.vars if var.name == name), None)

    def plot_intensity(
        self, ax: Any, contrast: float, rotation: float = 0
    ) -> Any:
        """Render the contrast-adjusted, optionally rotated intensity image onto ``ax``."""
        vmin = float(np.amin(self.intensity))
        vmax = float(np.amax(self.intensity))
        field = adjust(self.intensity, contrast, vmin, vmax)
        if rotation:
            field = rotate(field, rotation, reshape=False, mode="constant", cval=vmin)
        handle = ax.imshow(
            field, cmap="gray", interpolation="nearest", vmin=vmin, vmax=vmax
        )
        xlim, ylim = image_axis_limits(field.shape[1], field.shape[0])
        ax.set_xlim(xlim)
        ax.set_ylim(ylim)
        ax.set_autoscale_on(False)
        return handle


def _format_degree_tick(x: float, _pos: Any = None) -> str:
    return f"{x:.0f}\u00B0"


class _PolarHistCoord:
    """Picklable polar histogram cursor formatter."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol

    def __call__(self, t: float, r: float) -> str:
        return f"{self.symbol}={np.degrees(t):.0f}\u00B0, count={r:.0f}"


class _LinearHistCoord:
    """Picklable linear histogram cursor formatter."""

    def __init__(self, symbol: str, precision: str, suffix: str) -> None:
        self.symbol = symbol
        self.precision = precision
        self.suffix = suffix

    def __call__(self, x: float, y: float) -> str:
        return f"{self.symbol} = {x:{self.precision}}{self.suffix}, count = {y:.0f}"


class Variable:
    """Polarimetry observable (e.g. ``Rho``, ``Psi``, ``Eta``, ``S2``, ``S4``)."""

    DEFAULT_SPEC = VariableSpec(0, ("normal",), "", ("jet", "viridis"), "")

    DEFINITIONS: Dict[str, VariableSpec] = {
        "Rho": VariableSpec(
            0, ("polar1",), r"$\rho$", ("hsv", COLORWHEEL_TOKEN), "\u03C1"
        ),
        "Rho_contour": VariableSpec(
            0,
            ("polar1", "polar3"),
            r"$\rho_c$",
            ("hsv", COLORWHEEL_TOKEN),
            "\u03C1_c",
        ),
        "Rho_angle": VariableSpec(
            0,
            ("polar1", "polar3"),
            r"$\rho_a$",
            ("hsv", COLORWHEEL_TOKEN),
            "\u03C1_a",
        ),
        "Psi": VariableSpec(
            1, ("normal",), r"$\psi$", ("jet", "viridis"), "\u03C8"
        ),
        "Psi_contour": VariableSpec(
            1, ("normal",), r"$\psi$", ("jet", "viridis"), "\u03C8_c"
        ),
        "Eta": VariableSpec(
            2, ("polar2",), r"$\eta$", ("plasma", "plasma"), "\u03B7"
        ),
        "Eta_contour": VariableSpec(
            2, ("polar2",), r"$\eta$", ("plasma", "plasma"), "\u03B7_c"
        ),
        "S2": VariableSpec(1, ("normal",), r"$S_2$", ("jet", "viridis"), "S2"),
        "S2_contour": VariableSpec(
            1, ("normal",), r"$S_2$", ("jet", "viridis"), "S2_c"
        ),
        "S4": VariableSpec(2, ("normal",), r"$S_4$", ("jet", "viridis"), "S4"),
        "S4_contour": VariableSpec(
            2, ("normal",), r"$S_4$", ("jet", "viridis"), "S4_c"
        ),
        "S_SHG": VariableSpec(
            3, ("normal",), r"$S_\mathrm{SHG}$", ("jet", "viridis"), "Sshg"
        ),
        "S_SHG_contour": VariableSpec(
            3, ("normal",), r"$S_\mathrm{SHG}$", ("jet", "viridis"), "Sshg_c"
        ),
    }

    def __init__(
        self,
        name: str = "",
        values: Optional[np.ndarray] = None,
        datastack: Optional[DataStack] = None,
    ) -> None:
        spec = self.DEFINITIONS.get(name, self.DEFAULT_SPEC)
        self.indx: int = spec.indx
        self.type_histo: Tuple[str, ...] = spec.type_histo
        self.latex: str = spec.latex
        self.colormap: Tuple[str, str] = spec.colormap
        self.unicode: str = spec.unicode
        self.name: str = name
        if values is not None:
            self.values: np.ndarray = np.asarray(values, dtype=float)
        elif datastack is not None:
            self.values = np.full(
                (datastack.height, datastack.width), np.nan, dtype=float
            )
        else:
            self.values = np.array([], dtype=float)
        self.display_style: str = "{:.2f}" if self.name.startswith("S") else "{:.0f}"

    @property
    def is_angle(self) -> bool:
        """Return ``True`` if this variable represents an angular quantity in degrees."""
        return self.name.startswith(("Rho", "Psi", "Eta"))

    @property
    def unit_symbol(self) -> str:
        """Return the degree sign for angular variables, else an empty string."""
        return "\u00B0" if self.is_angle else ""

    def get_colormap(self, colorblind: bool = False) -> Any:
        """Return the resolved Matplotlib colormap for this variable."""
        return resolve_colormap(self.colormap[int(bool(colorblind))])

    def imshow(
        self,
        vmin: float,
        vmax: float,
        colorblind: bool = False,
        rotation: float = 0.0,
        ax: Any = None,
    ) -> Any:
        """Display the 2D variable map on ``ax`` (or the current Matplotlib axes)."""
        if ax is None:
            import matplotlib.pyplot as plt

            ax = plt.gca()
        field = self.values.copy()
        if self.name == "Rho":
            field = np.mod(2 * (field + rotation), 360) / 2
        if rotation:
            field = rotate(
                field, rotation, reshape=False, order=0, mode="constant", cval=np.nan
            )
        handle = ax.imshow(
            field,
            vmin=vmin,
            vmax=vmax,
            cmap=self.get_colormap(colorblind),
            interpolation="nearest",
        )
        xlim, ylim = image_axis_limits(field.shape[1], field.shape[0])
        ax.set_xlim(xlim)
        ax.set_ylim(ylim)
        ax.set_autoscale_on(False)
        return handle

    def histo(
        self,
        mask: Optional[np.ndarray] = None,
        htype: str = "normal",
        vmin: float = 0.0,
        vmax: float = 180.0,
        colorblind: bool = False,
        rotation: float = 0.0,
        nbins: int = 60,
        fig: Any = None,
    ) -> None:
        """Plot a linear or polar histogram of this variable on ``fig`` (or the current figure)."""
        import matplotlib as mpl
        import matplotlib.pyplot as plt

        if mask is not None:
            valid = np.asarray(mask, dtype=bool) & np.isfinite(self.values)
            data_vals = self.values[valid].copy()
        else:
            data_vals = self.values[np.isfinite(self.values)].copy()

        if self.name == "Rho":
            data_vals = np.mod(2 * (data_vals + rotation), 360) / 2

        vmin_, vmax_ = (0.0, 180.0) if self.name.startswith("Rho") else (vmin, vmax)
        norm_color = mpl.colors.Normalize(vmin=vmin_, vmax=vmax_)
        cmap = self.get_colormap(colorblind)

        if htype == "normal":
            xy = (0.5, 1.04)
            meandata = float(np.mean(data_vals)) if data_vals.size else float("nan")
            std = float(np.std(data_vals)) if data_vals.size else float("nan")
        elif htype == "polar1":
            xy = (0.5, 0.95)
            meandata = circularmean(data_vals)
            std = (
                float(np.std(wrapto180(2 * (data_vals - meandata)) / 2))
                if data_vals.size
                else float("nan")
            )
        elif htype == "polar2":
            xy = (0.5, 0.95)
            meandata = float(np.mean(data_vals)) if data_vals.size else float("nan")
            std = float(np.std(data_vals)) if data_vals.size else float("nan")
        elif htype == "polar3":
            xy = (0.5, 0.95)
            data_vals[data_vals >= 90] = 180 - data_vals[data_vals >= 90]
            meandata = circularmean(data_vals)
            std = (
                float(np.std(wrapto180(2 * (data_vals - meandata)) / 2))
                if data_vals.size
                else float("nan")
            )
        else:
            raise ValueError(f"Unsupported histogram type: {htype!r}")

        is_polar = htype.startswith("polar")
        proj = "polar" if is_polar else None
        ax = (
            fig.add_subplot(111, projection=proj)
            if fig is not None
            else plt.subplot(111, projection=proj)
        )
        nbins = max(1, int(nbins))
        vmin_plot = 0.0 if htype == "polar3" else float(vmin)
        vmax_plot = 90.0 if htype == "polar3" else float(vmax)
        if vmax_plot <= vmin_plot:
            vmax_plot = vmin_plot + 1.0
        bins = np.linspace(vmin_plot, vmax_plot, nbins + 1)
        distribution, bin_edges = np.histogram(
            data_vals, bins=bins, range=(vmin_plot, vmax_plot)
        )
        bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
        plot_centers = np.deg2rad(bin_centers) if is_polar else bin_centers
        width = (
            np.deg2rad(bins[1] - bins[0]) if is_polar else (bins[1] - bins[0])
        )
        colors = cmap(norm_color(bin_centers))

        ax.bar(
            plot_centers,
            distribution,
            width=width,
            color=colors,
            edgecolor="k",
            linewidth=0.5,
        )
        max_count = int(np.amax(distribution)) if distribution.size else 0
        ax.set_ylim(0, max(1.0, max_count * 1.1))
        text = fr"{self.latex} = {meandata:.2f} $\pm$ {std:.2f}"
        ax.annotate(
            text,
            xy=xy,
            xycoords="axes fraction",
            ha="center",
            va="bottom",
            fontsize=DEFAULT_FONTSIZE,
        )
        ax.values = data_vals  # type: ignore[attr-defined]

        if is_polar:
            if max_count > 0:
                num = 10 ** max(0, len(str(max_count)) - 2)
                ax.set_rticks(
                    np.floor(np.linspace(0, max_count, 3) / num) * num
                )
            ax.set_thetamin(vmin)
            ax.set_thetamax(vmax_plot)
            if htype == "polar2":
                ax.set_theta_zero_location("N")
                ax.set_theta_direction(-1)
            elif htype == "polar3":
                ax.set_theta_zero_location("E")
            ax.format_coord = _PolarHistCoord(self.unicode)
        else:
            ax.set_xlim((vmin_, vmax_))
            ax.set_xlabel(self.latex, fontsize=20, labelpad=6)
            is_psi = self.name in ("Psi", "Psi_contour")
            suffix = "\u00B0" if is_psi else ""
            precision = ".0f" if is_psi else ".2f"
            ax.format_coord = _LinearHistCoord(self.unicode, precision, suffix)
            if is_psi:
                ax.xaxis.set_major_formatter(
                    mpl.ticker.FuncFormatter(_format_degree_tick)
                )
            target_fig = ax.figure
            if target_fig is not None:
                import warnings

                target_fig.subplots_adjust(
                    left=0.15, right=0.95, bottom=0.18, top=0.89
                )
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", UserWarning)
                        target_fig.tight_layout(rect=(0.0, 0.02, 1.0, 0.93))
                except Exception:
                    pass


@dataclass
class ROI:
    """Mutable interactive drawing state for a polygon/freeform ROI or measurement line."""

    start_point: List[float] = field(default_factory=list)
    end_point: List[float] = field(default_factory=list)
    previous_point: List[float] = field(default_factory=list)
    x: List[float] = field(default_factory=list)
    y: List[float] = field(default_factory=list)
    lines: List[Any] = field(default_factory=list)
