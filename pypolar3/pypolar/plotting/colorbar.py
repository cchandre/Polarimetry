"""Standalone PyPOLAR colorbar figure builder and transparent exporter.

Reproduces all options of the PyPOLAR Colorbars notebook (vertical, horizontal,
``polar90``, and ``polar180`` colorbars for every polarimetry variable) without
mutating Matplotlib's global ``rcParams``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

import matplotlib as mpl
import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure

from pypolar.config import FONTS_DIR
from pypolar.core.models import COLORWHEEL_TOKEN, resolve_colormap

_BUNDLED_FONTS_REGISTERED: bool = False


def _ensure_bundled_fonts_registered() -> None:
    """Register bundled PyPOLAR fonts (e.g. Nunito) with Matplotlib once per process."""
    global _BUNDLED_FONTS_REGISTERED
    if _BUNDLED_FONTS_REGISTERED:
        return
    _BUNDLED_FONTS_REGISTERED = True
    try:
        from matplotlib import font_manager

        if FONTS_DIR.is_dir():
            for font_path in sorted(FONTS_DIR.glob("*.ttf")):
                font_manager.fontManager.addfont(str(font_path))
    except Exception:
        pass


@dataclass(frozen=True)
class ColorbarVariableInfo:
    """Metadata for a polarimetry variable supported by the colorbar generator."""

    name: str
    allowed_types: Tuple[str, ...]
    latex: str
    colormaps: Tuple[str, str]  # (standard, colorblind)
    default_range: Tuple[float, float]
    allowed_range: Tuple[float, float]


COLORBAR_VARIABLES: Dict[str, ColorbarVariableInfo] = {
    "Rho": ColorbarVariableInfo(
        name="Rho",
        allowed_types=("vertical", "horizontal", "polar180"),
        latex=r"$\rho$",
        colormaps=("hsv", COLORWHEEL_TOKEN),
        default_range=(0.0, 180.0),
        allowed_range=(0.0, 180.0),
    ),
    "Rho_contour": ColorbarVariableInfo(
        name="Rho_contour",
        allowed_types=("vertical", "horizontal", "polar180", "polar90"),
        latex=r"$\rho_c$",
        colormaps=("hsv", COLORWHEEL_TOKEN),
        default_range=(0.0, 180.0),
        allowed_range=(0.0, 180.0),
    ),
    "Rho_angle": ColorbarVariableInfo(
        name="Rho_angle",
        allowed_types=("vertical", "horizontal", "polar180", "polar90"),
        latex=r"$\rho_a$",
        colormaps=("hsv", COLORWHEEL_TOKEN),
        default_range=(0.0, 180.0),
        allowed_range=(0.0, 180.0),
    ),
    "Psi": ColorbarVariableInfo(
        name="Psi",
        allowed_types=("vertical", "horizontal"),
        latex=r"$\psi$",
        colormaps=("jet", "viridis"),
        default_range=(40.0, 180.0),
        allowed_range=(0.0, 180.0),
    ),
    "Eta": ColorbarVariableInfo(
        name="Eta",
        allowed_types=("vertical", "horizontal", "polar90"),
        latex=r"$\eta$",
        colormaps=("plasma", "plasma"),
        default_range=(0.0, 90.0),
        allowed_range=(0.0, 90.0),
    ),
    "S2": ColorbarVariableInfo(
        name="S2",
        allowed_types=("vertical", "horizontal"),
        latex=r"$S_2$",
        colormaps=("jet", "viridis"),
        default_range=(0.0, 1.0),
        allowed_range=(0.0, 1.0),
    ),
    "S4": ColorbarVariableInfo(
        name="S4",
        allowed_types=("vertical", "horizontal"),
        latex=r"$S_4$",
        colormaps=("jet", "viridis"),
        default_range=(-1.0, 1.0),
        allowed_range=(-1.0, 1.0),
    ),
    "S_SHG": ColorbarVariableInfo(
        name="S_SHG",
        allowed_types=("vertical", "horizontal"),
        latex=r"$S_\mathrm{SHG}$",
        colormaps=("jet", "viridis"),
        default_range=(-1.0, 1.0),
        allowed_range=(-1.0, 1.0),
    ),
}

COLORBAR_TYPES: Tuple[str, ...] = ("vertical", "horizontal", "polar90", "polar180")
COLORBAR_COLORS: Tuple[str, ...] = ("black", "white")
COLORBAR_LABEL_SIDES: Tuple[str, ...] = ("bottom", "top", "left", "right", "none")
COLORBAR_FONTS: Tuple[str, ...] = (
    "Nunito",
    "STIXGeneral",
    "DejaVu Sans",
    "DejaVu Sans Mono",
    "Liberation Sans",
    "Liberation Sans Narrow",
)
COLORBAR_FONT_STYLES: Tuple[str, ...] = ("bold", "normal")
COLORBAR_EXTENSIONS: Tuple[str, ...] = (".tif", ".png", ".pdf", ".svg")
COLORBAR_RESOLUTIONS: Tuple[int, ...] = (150, 300, 600)


@dataclass(frozen=True)
class ColorbarSpec:
    """Complete specification for generating a PyPOLAR colorbar figure."""

    variable: str = "Rho"
    colorbar_type: str = "horizontal"
    color: str = "black"
    label_side: str = "bottom"
    colorblind: bool = True
    nbr_ticks: int = 10
    figsize: float = 5.0
    aspect_ratio: int = 20
    font_size: int = 12
    font: str = "Nunito"
    font_style: str = "bold"
    save_extension: str = ".tif"
    resolution: int = 150
    value_range: Optional[Tuple[float, float]] = None

    def allowed_bounds(self) -> Tuple[float, float]:
        """Return the physical ``(min_allowed, max_allowed)`` bounds for this variable/type."""
        if self.colorbar_type == "polar90":
            return (0.0, 90.0)
        return COLORBAR_VARIABLES[self.variable].allowed_range

    def effective_range(self) -> Tuple[float, float]:
        """Return ``(vmin, vmax)`` honoring explicit overrides and ``polar90`` defaults."""
        if self.value_range is not None:
            return (float(self.value_range[0]), float(self.value_range[1]))
        if self.colorbar_type == "polar90":
            return (0.0, 90.0)
        return COLORBAR_VARIABLES[self.variable].default_range

    def default_filename(self) -> str:
        """Return the default export filename matching the Colab notebook convention."""
        ext = self.save_extension if self.save_extension.startswith(".") else f".{self.save_extension}"
        return f"{self.variable}Colorbar{ext}"


def _is_light_color(color: str) -> bool:
    """Return True when ``color`` is bright (so dark preview background gives good contrast)."""
    try:
        r, g, b = to_rgb(color)
        luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
        return luminance > 0.65
    except ValueError:
        return False


def _format_tick_labels(variable: str, values: np.ndarray) -> list[str]:
    if not variable.startswith("S"):
        return [f"{int(round(val))}\u00b0" for val in values]
    return [f"{val:.1f}" for val in values]


def build_colorbar_figure(
    spec: ColorbarSpec,
    *,
    preview_bg: Optional[str] = None,
) -> Figure:
    """Build and return a Matplotlib :class:`Figure` for ``spec``.

    Parameters
    ----------
    spec:
        Colorbar options (variable, geometry, ticks, typography, palette).
    preview_bg:
        Optional figure/axes background color for interactive on-screen viewing.
        When ``None``, automatically chooses a contrasting background (dark charcoal
        for bright tick colors such as ``'w'``, light white for dark tick colors
        such as ``'k'``). Saved files exported via :func:`save_colorbar_figure`
        remain transparent by default.
    """
    if spec.variable not in COLORBAR_VARIABLES:
        raise ValueError(
            f"Colorbar for variable {spec.variable!r} is not available. "
            f"Expected one of {tuple(COLORBAR_VARIABLES)}."
        )
    info = COLORBAR_VARIABLES[spec.variable]
    if spec.colorbar_type not in info.allowed_types:
        raise ValueError(
            f"Colorbar type {spec.colorbar_type!r} is not available for {spec.variable!r}. "
            f"Expected one of {info.allowed_types}."
        )
    try:
        to_rgb(spec.color)
    except ValueError as exc:
        raise ValueError(f"Invalid Matplotlib color {spec.color!r}: {exc}") from exc

    lim_lo, lim_hi = spec.allowed_bounds()
    vmin_check, vmax_check = spec.effective_range()
    if vmin_check >= vmax_check:
        raise ValueError(
            f"Value range minimum ({vmin_check:g}) must be strictly less than maximum ({vmax_check:g})."
        )
    if vmin_check < lim_lo or vmax_check > lim_hi:
        raise ValueError(
            f"Value range [{vmin_check:g}, {vmax_check:g}] for {spec.variable!r} "
            f"must stay within [{lim_lo:g}, {lim_hi:g}]."
        )

    nbr_ticks = max(2, int(spec.nbr_ticks))
    figsize = max(1.0, float(spec.figsize))
    aspect_input = max(1, int(spec.aspect_ratio))
    font_size = max(4, int(spec.font_size))
    label_side = (spec.label_side or "none").lower()

    cmap_token = info.colormaps[1] if spec.colorblind else info.colormaps[0]
    colormap = resolve_colormap(cmap_token)
    var_range = spec.effective_range()
    if var_range[1] <= var_range[0]:
        var_range = (var_range[0], var_range[0] + 1.0)

    ticks_raw = np.linspace(var_range[0], var_range[1], nbr_ticks)
    labels = (
        [""] * len(ticks_raw)
        if label_side == "none"
        else _format_tick_labels(spec.variable, ticks_raw)
    )

    if preview_bg is None:
        preview_bg = "#1B1E24" if _is_light_color(spec.color) else "#FFFFFF"

    _ensure_bundled_fonts_registered()

    rc_overrides = {
        "axes.linewidth": 2.0,
        "axes.labelsize": font_size,
        "xtick.labelsize": font_size,
        "ytick.labelsize": font_size,
        "axes.edgecolor": spec.color,
        "font.family": spec.font,
        "font.sans-serif": [spec.font, "DejaVu Sans"],
        "font.weight": spec.font_style,
    }

    with mpl.rc_context(rc_overrides):
        fig = Figure(figsize=(figsize, figsize), facecolor=preview_bg)

        if not spec.colorbar_type.startswith("polar"):
            ax = fig.add_subplot(111)
            ax.set_facecolor(preview_bg)
            gradient = np.linspace(0.0, 1.0, 256)
            gradient_2d = np.vstack((gradient, gradient))
            ax.tick_params("both", colors=spec.color, width=2, length=6, direction="in")
            for spine in ax.spines.values():
                spine.set_edgecolor(spec.color)
                spine.set_linewidth(2.0)

            ticks_norm = np.linspace(0.0, 1.0, nbr_ticks)

            if spec.colorbar_type == "vertical":
                if label_side == "right":
                    ax.tick_params(labelright=True, labelleft=False)
                elif label_side == "none":
                    ax.tick_params(labelright=False, labelleft=False)
                else:
                    ax.tick_params(labelleft=True, labelright=False)
                ax.tick_params(
                    axis="x",
                    which="both",
                    bottom=False,
                    top=False,
                    labelbottom=False,
                    labeltop=False,
                )
                ax.tick_params(axis="y", which="both", right=True, left=True)
                ax.pcolormesh(
                    np.linspace(0.0, 1.0, 2),
                    np.linspace(0.0, 1.0, 256),
                    gradient_2d.T,
                    cmap=colormap,
                    shading="auto",
                )
                ax.set_yticks(ticks_norm)
                ax.set_yticklabels(
                    labels,
                    color=spec.color,
                    fontsize=font_size,
                    fontweight=spec.font_style,
                    fontfamily=spec.font,
                )
                ax.set_xlim(0.0, 1.0)
                ax.set_ylim(0.0, 1.0)
                ax.set_aspect(float(aspect_input))
            else:
                if label_side == "top":
                    ax.tick_params(labeltop=True, labelbottom=False)
                elif label_side == "none":
                    ax.tick_params(labeltop=False, labelbottom=False)
                else:
                    ax.tick_params(labelbottom=True, labeltop=False)
                ax.tick_params(axis="x", which="both", bottom=True, top=True)
                ax.tick_params(
                    axis="y",
                    which="both",
                    left=False,
                    right=False,
                    labelleft=False,
                    labelright=False,
                )
                ax.pcolormesh(
                    np.linspace(0.0, 1.0, 256),
                    np.linspace(0.0, 1.0, 2),
                    gradient_2d,
                    cmap=colormap,
                    shading="auto",
                )
                ax.set_xticks(ticks_norm)
                ax.set_xticklabels(
                    labels,
                    color=spec.color,
                    fontsize=font_size,
                    fontweight=spec.font_style,
                    fontfamily=spec.font,
                )
                ax.set_xlim(0.0, 1.0)
                ax.set_ylim(0.0, 1.0)
                ax.set_aspect(1.0 / float(aspect_input))
        else:
            ax = fig.add_subplot(111, projection="polar")
            ax.set_facecolor(preview_bg)
            theta_loc, theta_dir = ("N", -1) if spec.variable == "Eta" else ("E", 1)
            ax.set_theta_zero_location(theta_loc)
            ax.set_theta_direction(theta_dir)
            ax.set_thetamin(var_range[0])
            ax.set_thetamax(var_range[1])

            outer_radius, rorigin = 20.0, -10.0
            theta_min_rad = np.deg2rad(var_range[0])
            theta_max_rad = np.deg2rad(var_range[1])
            theta_grid, r_grid = np.meshgrid(
                np.linspace(theta_min_rad, theta_max_rad, 360),
                np.linspace(0.0, outer_radius, 32),
            )
            color_vmin = (
                0.0
                if spec.variable.startswith("Rho") and spec.colorbar_type == "polar90"
                else theta_min_rad
            )
            color_vmax = (
                np.deg2rad(180.0)
                if spec.variable.startswith("Rho") and spec.colorbar_type == "polar90"
                else theta_max_rad
            )
            ax.pcolormesh(
                theta_grid,
                r_grid,
                theta_grid,
                cmap=colormap,
                vmin=color_vmin,
                vmax=color_vmax,
                shading="auto",
            )
            ax.set_rticks([])
            ax.set_rorigin(rorigin)

            polar_labels = list(labels)
            if label_side != "none" and polar_labels:
                if spec.colorbar_type == "polar180":
                    polar_labels[-1] = polar_labels[-1] + "   "
                if theta_dir == -1:
                    polar_labels[-1] = "   " + polar_labels[-1]

            _lines, text_labels = ax.set_thetagrids(
                ticks_raw,
                labels=polar_labels,
                color=spec.color,
                horizontalalignment="center",
            )
            for txt in text_labels:
                txt.set_fontsize(font_size)
                txt.set_fontweight(spec.font_style)
                txt.set_fontfamily(spec.font)
            ax.grid(False)
            for spine in ax.spines.values():
                spine.set_edgecolor(spec.color)
                spine.set_linewidth(2.0)

            for angle_rad in np.deg2rad(ticks_raw):
                ax.plot(
                    [angle_rad, angle_rad],
                    [outer_radius, outer_radius - 5.0],
                    lw=2.0,
                    color=spec.color,
                )
                ax.plot([angle_rad, angle_rad], [0.0, 5.0], lw=2.0, color=spec.color)
            ax.set_rmax(outer_radius)

        try:
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                fig.tight_layout()
        except Exception:
            pass
    return fig


def save_colorbar_figure(
    fig: Figure,
    path: Path,
    *,
    dpi: int = 150,
    transparent: bool = True,
) -> Path:
    """Export ``fig`` to ``path`` with ``bbox_inches='tight'`` and optional transparency."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    prev_fig_fc = fig.get_facecolor()
    prev_ax_fcs = [ax.get_facecolor() for ax in fig.axes]
    try:
        if transparent:
            fig.patch.set_alpha(0.0)
            for ax in fig.axes:
                ax.patch.set_alpha(0.0)
        fig.savefig(
            dest,
            dpi=max(36, int(dpi)),
            transparent=transparent,
            bbox_inches="tight",
        )
    finally:
        fig.set_facecolor(prev_fig_fc)
        fig.patch.set_alpha(1.0)
        for ax, fc in zip(fig.axes, prev_ax_fcs):
            ax.set_facecolor(fc)
            ax.patch.set_alpha(1.0)
    return dest
