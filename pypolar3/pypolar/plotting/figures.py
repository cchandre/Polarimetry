"""Matplotlib plotting helpers for composites, sticks, histograms, fits, and calibration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib as mpl
import matplotlib.patheffects as patheffects
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import PolyCollection
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Polygon
from matplotlib.ticker import MaxNLocator
from mpl_toolkits.axes_grid1 import make_axes_locatable
from mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar

from pypolar.core.analysis import get_slice_roi
from pypolar.core.math_utils import angle_edge, image_axis_limits, rotate_points
from pypolar.core.models import COLORWHEEL_TOKEN, DataStack, Variable, resolve_colormap
from pypolar.io.pyfig import PyfigSpec, plot_options_to_dict
from pypolar.io.writers import (
    normalize_figure_extension,
    save_figure,
    save_imagej_composite_tif,
)
from pypolar.plotting.links import FigureLinkManager
from pypolar.theme import DEFAULT_FONTSIZE, HEADER_FONTSIZE, ORANGE, get_palette


SCALE_BAR_LOCATIONS: Tuple[str, ...] = (
    "lower right",
    "lower left",
    "upper right",
    "upper left",
)
SCALE_BAR_COLORS: Tuple[str, ...] = (
    "white",
    "black",
    "yellow",
    "cyan",
    "orange",
)
_SCALE_BAR_COLOR_MAP: Dict[str, str] = {
    "white": "#FFFFFF",
    "black": "#000000",
    "yellow": "#FFD60A",
    "cyan": "#00E5FF",
    "orange": ORANGE[0],
}
_SCALE_BAR_GID = "pypolar_scalebar"


@dataclass(frozen=True)
class PlotOptions:
    """Bundle of display and export options for figure generation."""

    figsize: Tuple[float, float]
    contrast: float = 1.0
    figure_rotation: float = 0.0
    colorblind: bool = False
    show_axes: bool = True
    show_colorbar: bool = True
    show_scale_bar: bool = False
    pixel_size_nm: float = 0.0
    scale_bar_length_um: float = 0.0
    scale_bar_location: str = "lower right"
    scale_bar_color: str = "white"
    nbins: int = 60
    step_x: int = 1
    step_y: int = 1
    figure_extension: str = ".pdf"


def resolve_scale_bar_color(color: str) -> str:
    """Resolve a friendly scale-bar color name or Matplotlib color string."""
    cleaned = (color or "white").strip()
    mapped = _SCALE_BAR_COLOR_MAP.get(cleaned.lower())
    if mapped is not None:
        return mapped
    try:
        to_rgb(cleaned)
        return cleaned
    except ValueError:
        return "#FFFFFF"


def format_scale_bar_label(length_nm: float) -> str:
    """Format a physical scale-bar length in ``nm``, ``µm``, or ``mm``."""
    val_nm = float(length_nm)
    if val_nm < 1000.0:
        return f"{round(val_nm, 3):g} nm"
    if val_nm < 1_000_000.0:
        return f"{round(val_nm / 1000.0, 4):g} \u00b5m"
    return f"{round(val_nm / 1_000_000.0, 4):g} mm"


def compute_scale_bar_spec(
    width_px: float,
    pixel_size_nm: float,
    *,
    length_um: float = 0.0,
) -> Optional[Tuple[float, str]]:
    """Return ``(bar_length_px, label)`` for an image of ``width_px`` and ``pixel_size_nm``.

    When ``length_um <= 0``, automatically selects a clean ``1-2-5 × 10^k``
    physical length close to ~20% of the visible field of view.
    """
    if width_px <= 0 or pixel_size_nm <= 0 or not (
        np.isfinite(width_px) and np.isfinite(pixel_size_nm)
    ):
        return None

    if length_um > 0 and np.isfinite(length_um):
        length_nm = float(length_um) * 1000.0
        return (length_nm / float(pixel_size_nm), format_scale_bar_label(length_nm))

    fov_nm = float(width_px) * float(pixel_size_nm)
    target_nm = 0.20 * fov_nm
    if target_nm <= 0:
        return None
    exp = int(np.floor(np.log10(target_nm)))
    candidates = [
        mantissa * (10.0**power)
        for power in (exp - 1, exp, exp + 1)
        for mantissa in (1.0, 2.0, 5.0)
    ]
    bounded = [c for c in candidates if 0.05 * fov_nm <= c <= 0.45 * fov_nm]
    pool = bounded if bounded else candidates
    best_nm = min(pool, key=lambda c: abs(np.log10(c / target_nm)))
    return (best_nm / float(pixel_size_nm), format_scale_bar_label(best_nm))


def _disconnect_scale_bar_callbacks(ax: plt.Axes) -> None:
    cids = getattr(ax, "_pypolar_scalebar_cids", None)
    if not cids:
        return
    callbacks = getattr(ax, "callbacks", None)
    if callbacks is not None:
        for cid in cids:
            try:
                callbacks.disconnect(cid)
            except Exception:
                pass
    ax._pypolar_scalebar_cids = ()  # type: ignore[attr-defined]


def remove_scale_bar(ax: plt.Axes, *, clear_config: bool = True) -> bool:
    """Remove any PyPOLAR scale bar previously attached to ``ax``."""
    removed = False
    existing = getattr(ax, "_pypolar_scalebar", None)
    if existing is not None:
        try:
            existing.remove()
            removed = True
        except (ValueError, NotImplementedError):
            pass
        ax._pypolar_scalebar = None  # type: ignore[attr-defined]
    for artist in list(ax.artists):
        if artist.get_gid() == _SCALE_BAR_GID:
            try:
                artist.remove()
                removed = True
            except (ValueError, NotImplementedError):
                pass
    if clear_config:
        ax._pypolar_scalebar_cfg = None  # type: ignore[attr-defined]
        _disconnect_scale_bar_callbacks(ax)
    return removed


def refresh_scale_bar_if_attached(ax: plt.Axes) -> Optional[AnchoredSizeBar]:
    """Recompute and redraw the calibrated scale bar on ``ax`` if one is active."""
    cfg = getattr(ax, "_pypolar_scalebar_cfg", None)
    if not cfg or getattr(ax, "_pypolar_scalebar_updating", False):
        return None
    pixel_size_nm, length_um, location, color = cfg
    return apply_scale_bar(
        ax,
        show=True,
        pixel_size_nm=pixel_size_nm,
        length_um=length_um,
        location=location,
        color=color,
    )


def _on_scalebar_axes_limits_changed(ax: plt.Axes) -> None:
    refresh_scale_bar_if_attached(ax)


def apply_scale_bar(
    ax: plt.Axes,
    *,
    show: bool,
    pixel_size_nm: float,
    length_um: float = 0.0,
    location: str = "lower right",
    color: str = "white",
) -> Optional[AnchoredSizeBar]:
    """Add, update, or remove a calibrated :class:`AnchoredSizeBar` on ``ax``.

    Automatically tracks ``xlim_changed`` / ``ylim_changed`` so interactive
    toolbar zoom, pan, and Home reset always keep the scale bar calibrated to
    the visible field of view.
    """
    if getattr(ax, "_pypolar_scalebar_updating", False):
        return getattr(ax, "_pypolar_scalebar", None)
    ax._pypolar_scalebar_updating = True  # type: ignore[attr-defined]
    try:
        if not show or pixel_size_nm <= 0:
            remove_scale_bar(ax, clear_config=True)
            return None

        remove_scale_bar(ax, clear_config=False)

        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        width_px = abs(float(x1) - float(x0))
        height_px = abs(float(y1) - float(y0))
        spec = compute_scale_bar_spec(width_px, pixel_size_nm, length_um=length_um)
        if spec is None:
            return None
        bar_px, label = spec

        loc_norm = (location or "lower right").strip().lower()
        if loc_norm not in SCALE_BAR_LOCATIONS:
            loc_norm = "lower right"
        fg_color = resolve_scale_bar_color(color)
        r, g, b = to_rgb(fg_color)
        luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
        stroke_color = "#000000" if luminance > 0.45 else "#FFFFFF"

        bar_height = max(0.6, 0.008 * height_px)
        scalebar = AnchoredSizeBar(
            ax.transData,
            bar_px,
            label,
            loc=loc_norm,
            pad=0.55,
            borderpad=0.6,
            sep=4,
            frameon=False,
            size_vertical=bar_height,
            color=fg_color,
            fontproperties=FontProperties(size=10, weight="bold"),
            label_top=True,
        )
        scalebar.set_gid(_SCALE_BAR_GID)
        scalebar.set_zorder(10)
        txt = getattr(getattr(scalebar, "txt_label", None), "_text", None)
        if txt is not None:
            txt.set_path_effects(
                [
                    patheffects.withStroke(
                        linewidth=2.2, foreground=stroke_color, alpha=0.65
                    )
                ]
            )
        ax.add_artist(scalebar)
        ax._pypolar_scalebar = scalebar  # type: ignore[attr-defined]
        ax._pypolar_scalebar_cfg = (  # type: ignore[attr-defined]
            float(pixel_size_nm),
            float(length_um),
            loc_norm,
            color,
        )
        if not getattr(ax, "_pypolar_scalebar_cids", None):
            callbacks = getattr(ax, "callbacks", None)
            if callbacks is not None:
                cid_x = callbacks.connect(
                    "xlim_changed", _on_scalebar_axes_limits_changed
                )
                cid_y = callbacks.connect(
                    "ylim_changed", _on_scalebar_axes_limits_changed
                )
                ax._pypolar_scalebar_cids = (cid_x, cid_y)  # type: ignore[attr-defined]
        return scalebar
    finally:
        ax._pypolar_scalebar_updating = False  # type: ignore[attr-defined]


def _apply_scale_bar_from_options(ax: plt.Axes, options: PlotOptions) -> None:
    apply_scale_bar(
        ax,
        show=options.show_scale_bar,
        pixel_size_nm=options.pixel_size_nm,
        length_um=options.scale_bar_length_um,
        location=options.scale_bar_location,
        color=options.scale_bar_color,
    )


def fit_axes_to_image(ax: plt.Axes, width: int, height: int) -> None:
    """Adjust ``ax`` x/y limits to the exact ``(width, height)`` image bounds and disable autoscale."""
    xlim, ylim = image_axis_limits(width, height)
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)
    ax.set_autoscale_on(False)


def _compute_roi_label_placement(
    vertices: np.ndarray,
    img_width: float,
    img_height: float,
    *,
    offset_pts: float = 2.5,
) -> Tuple[Tuple[float, float], Tuple[float, float], str, str]:
    """Compute ``((anchor_x, anchor_y), (dx_pt, dy_pt), ha, va)`` strictly outside an ROI.

    Places the label just outside the ROI's outer boundary so it sits close to the
    ROI while never touching or overlapping its outline at any image size or zoom.
    """
    pts = np.asarray(vertices, dtype=float)
    if pts.ndim != 2 or pts.shape[0] == 0:
        return (0.0, 0.0), (0.0, offset_pts), "center", "bottom"

    xs = pts[:, 0]
    ys = pts[:, 1]
    xmin, xmax = float(np.min(xs)), float(np.max(xs))
    ymin, ymax = float(np.min(ys)), float(np.max(ys))
    h_span = max(1.0, ymax - ymin)
    tol = max(1e-6, 0.01 * h_span)

    def _horizontal_align(ax_x: float) -> str:
        if img_width > 0:
            if ax_x < 0.06 * img_width:
                return "left"
            if ax_x > 0.94 * img_width:
                return "right"
        return "center"

    # Prefer just above the topmost boundary (in image coords, smaller y is higher)
    if img_height <= 0 or ymin >= 0.08 * img_height:
        top_xs = xs[ys <= ymin + tol]
        anchor_x = float(np.mean(top_xs)) if top_xs.size else 0.5 * (xmin + xmax)
        return (anchor_x, ymin), (0.0, offset_pts), _horizontal_align(anchor_x), "bottom"

    side_offset = max(offset_pts, 3.5)
    # If the ROI sits right against the top edge, place just below the bottommost boundary
    if ymax <= 0.92 * img_height:
        bot_xs = xs[ys >= ymax - tol]
        anchor_x = float(np.mean(bot_xs)) if bot_xs.size else 0.5 * (xmin + xmax)
        return (anchor_x, ymax), (0.0, -side_offset), _horizontal_align(anchor_x), "top"

    # Full-height ROI: place outside the left or right boundary with more room
    mid_y = 0.5 * (ymin + ymax)
    if xmin >= max(0.0, img_width - xmax):
        return (xmin, mid_y), (-side_offset, 0.0), "right", "center"
    return (xmax, mid_y), (side_offset, 0.0), "left", "center"


def add_roi_patches(
    datastack: DataStack,
    ax: plt.Axes,
    canvas: Any,
    rotation_deg: float = 0.0,
    apply_rotation: bool = True,
    highlighted_roi_indx: Optional[int] = None,
    color: str = "white",
) -> None:
    """Draw selected ROI polygon outlines and non-overlapping index labels onto ``ax``."""
    selected_rois = [r for r in datastack.rois if r.get("select")]
    if not selected_rois:
        return
    do_rotate = apply_rotation and (rotation_deg != 0)
    center = np.array([datastack.width / 2.0, datastack.height / 2.0])

    ax.set_autoscale_on(False)
    for roi in selected_rois:
        vertices = np.asarray(roi["vertices"], dtype=float).T
        if do_rotate:
            vertices = rotate_points(vertices, rotation_deg, center)
        is_highlighted = (
            highlighted_roi_indx is not None
            and roi.get("indx") == highlighted_roi_indx
        )
        edge_color = ORANGE[0] if is_highlighted else color
        line_width = 2.6 if is_highlighted else 1.2
        z_ord = 6 if is_highlighted else 4
        ax.add_patch(
            Polygon(
                vertices,
                facecolor=(ORANGE[0] if is_highlighted else "none"),
                alpha=(0.14 if is_highlighted else 1.0),
                edgecolor=edge_color,
                linewidth=line_width,
                zorder=z_ord,
            )
        )
        if is_highlighted:
            ax.add_patch(
                Polygon(
                    vertices,
                    facecolor="none",
                    edgecolor=ORANGE[0],
                    linewidth=line_width,
                    zorder=z_ord + 1,
                )
            )
        anchor_xy, offset_xy, ha, va = _compute_roi_label_placement(
            vertices, float(datastack.width), float(datastack.height)
        )
        ax.annotate(
            str(roi["indx"]),
            xy=anchor_xy,
            xytext=offset_xy,
            textcoords="offset points",
            color=(ORANGE[0] if is_highlighted else color),
            ha=ha,
            va=va,
            fontweight="bold",
            clip_on=True,
            zorder=z_ord + 2,
        )
    if canvas is not None:
        canvas.draw_idle()


class _EmptyCursorData:
    """Picklable ``format_cursor_data`` stub returning an empty string."""

    def __call__(self, _val: Any) -> str:
        return ""


class _PixelCoordFormatter:
    """Picklable ``ax.format_coord`` callback for intensity, composite, and sticks maps."""

    def __init__(
        self,
        intensity_data: np.ndarray,
        display_fmt: str,
        width: int,
        height: int,
        *,
        figure_rotation: float = 0.0,
        var_unicode: Optional[str] = None,
        var_display_style: str = "{:.0f}",
        var_unit_symbol: str = "",
        var_values: Optional[np.ndarray] = None,
        rotate_val: bool = False,
    ) -> None:
        self.intensity_data = intensity_data
        self.display_fmt = display_fmt
        self.width = int(width)
        self.height = int(height)
        self.rot = float(figure_rotation)
        self.var_unicode = var_unicode
        self.var_display_style = var_display_style
        self.var_unit_symbol = var_unit_symbol
        self.var_values = var_values
        self.rotate_val = bool(rotate_val)

    def __call__(self, x: float, y: float) -> str:
        ix, iy = canvas_xy_to_pixel(
            x, y, self.width, self.height, figure_rotation=self.rot
        )
        if not (0 <= ix < self.width and 0 <= iy < self.height):
            return f"(x={ix}, y={iy})"
        intensity = self.intensity_data[iy, ix]
        int_str = self.display_fmt.format(intensity)
        if self.var_values is None or self.var_unicode is None:
            return f"(x={ix}, y={iy})\n I={int_str}"
        val = self.var_values[iy, ix]
        if np.isfinite(val):
            if self.rotate_val:
                val = float(np.mod(2.0 * (val + self.rot), 360.0) / 2.0)
            val_str = self.var_display_style.format(val)
            return (
                f"(x={ix}, y={iy})\n  "
                f"{self.var_unicode}={val_str}{self.var_unit_symbol}  |  I={int_str}"
            )
        return f"(x={ix}, y={iy})\n I={int_str}"


class _HistCoordFormatter:
    """Picklable ``ax.format_coord`` callback displaying histogram bin value and count."""

    def __init__(
        self,
        target_ax: Any,
        hist_type: str,
        var_unicode: str,
        var_display_style: str,
        unit_symbol: str,
    ) -> None:
        self.target_ax = target_ax
        self.hist_type = hist_type
        self.var_unicode = var_unicode
        self.var_display_style = var_display_style
        self.unit_symbol = unit_symbol

    def __call__(self, x: float, _y: float) -> str:
        is_polar = self.hist_type.startswith("polar")
        for rect in self.target_ax.patches:
            if not isinstance(rect, plt.Rectangle):
                continue
            x0 = rect.get_x()
            x1 = x0 + rect.get_width()
            if x0 <= x <= x1:
                raw = np.rad2deg(x0) if is_polar else x0
                x_val = self.var_display_style.format(raw)
                return (
                    f"{self.var_unicode}={x_val}{self.unit_symbol}   |   "
                    f"Count={int(rect.get_height())}"
                )
        raw_cursor = np.rad2deg(x) if is_polar else x
        return f"{self.var_unicode}={self.var_display_style.format(raw_cursor)}{self.unit_symbol}"


def _make_pixel_coord_formatter(
    datastack: DataStack,
    var: Optional[Variable] = None,
    *,
    figure_rotation: float = 0.0,
) -> _PixelCoordFormatter:
    """Build a picklable ``ax.format_coord`` callback displaying pixel coordinates, intensity, and value."""
    rot = float(figure_rotation)
    if var is None:
        return _PixelCoordFormatter(
            datastack.intensity,
            datastack.display,
            datastack.width,
            datastack.height,
            figure_rotation=rot,
        )
    return _PixelCoordFormatter(
        datastack.intensity,
        datastack.display,
        datastack.width,
        datastack.height,
        figure_rotation=rot,
        var_unicode=var.unicode,
        var_display_style=var.display_style,
        var_unit_symbol=var.unit_symbol,
        var_values=var.values,
        rotate_val=(var.name == "Rho" and rot != 0.0),
    )


def build_sticks_collection(
    var: Variable,
    datastack: DataStack,
    step_x: int,
    step_y: int,
    rotation: float = 0.0,
    colorblind: bool = False,
) -> PolyCollection:
    """Build a Matplotlib ``PolyCollection`` representing orientation sticks."""
    length, half_width = 3.0, 0.1
    rho_grid = datastack.vars[0].values[::step_y, ::step_x]
    data_grid = var.values[::step_y, ::step_x]
    yy, xx = np.mgrid[: datastack.height : step_y, : datastack.width : step_x]
    mask = np.isfinite(data_grid)
    xx, yy = xx[mask], yy[mask]
    data_vals, rho_vals = data_grid[mask], rho_grid[mask]

    stick_colors = (
        (data_vals + rotation) % 180.0
        if var.name in ("Rho", "Rho_angle")
        else data_vals
    )
    angle_rad = np.deg2rad(rho_vals)
    cosd, sind = np.cos(angle_rad), np.sin(angle_rad)

    dx = np.array(
        [
            length * cosd + half_width * sind,
            -length * cosd + half_width * sind,
            -length * cosd - half_width * sind,
            length * cosd - half_width * sind,
        ]
    )
    dy = np.array(
        [
            -length * sind + half_width * cosd,
            length * sind + half_width * cosd,
            length * sind - half_width * cosd,
            -length * sind - half_width * cosd,
        ]
    )
    v_x = xx[:, np.newaxis] + dx.T
    v_y = yy[:, np.newaxis] + dy.T
    vertices = np.stack([v_x, v_y], axis=-1)

    if rotation != 0:
        center = np.array([datastack.width / 2.0, datastack.height / 2.0])
        vertices = rotate_points(vertices, rotation, center)

    return PolyCollection(
        vertices,
        cmap=var.get_colormap(colorblind),
        lw=2,
        array=stick_colors,
    )


def apply_matplotlib_theme(theme_mode: Optional[str] = None) -> None:
    """Update Matplotlib ``rcParams`` defaults to match PyPOLAR's active Dark/Light theme."""
    p = get_palette(theme_mode)
    bg = p.figure_bg
    fg = p.text_primary
    plt.rcParams["figure.facecolor"] = bg
    plt.rcParams["axes.facecolor"] = bg
    plt.rcParams["axes.edgecolor"] = p.text_secondary
    plt.rcParams["axes.labelcolor"] = fg
    plt.rcParams["xtick.color"] = fg
    plt.rcParams["ytick.color"] = fg
    plt.rcParams["text.color"] = fg
    plt.rcParams["grid.color"] = p.border_color
    plt.rcParams["savefig.facecolor"] = bg
    plt.rcParams["savefig.edgecolor"] = bg


def apply_figure_theme(
    fig: Figure,
    theme_mode: Optional[str] = None,
) -> None:
    """Apply PyPOLAR's Dark or Light palette to ``fig`` and all of its axes."""
    p = get_palette(theme_mode)
    bg = p.figure_bg
    fg = p.text_primary
    fg_muted = p.text_secondary
    border = p.border_color

    fig.set_facecolor(bg)
    fig.patch.set_facecolor(bg)

    suptitle = getattr(fig, "_suptitle", None)
    if suptitle is not None:
        suptitle.set_color(fg)

    is_histogram = getattr(fig, "type", None) == "Histogram"
    for ax in fig.axes:
        ax.set_facecolor(bg)
        ax.title.set_color(fg)
        ax.xaxis.label.set_color(fg)
        ax.yaxis.label.set_color(fg)
        if is_histogram:
            show_axes = getattr(ax, "_pypolar_show_axes", True)
            ax.tick_params(
                colors=fg,
                labelcolor=fg if show_axes else bg,
            )
            for txt in ax.texts:
                txt.set_color(fg)
        else:
            ax.tick_params(colors=fg)
        for spine in ax.spines.values():
            spine.set_edgecolor(fg_muted)
        if ax.name == "polar":
            ax.grid(color=border, alpha=0.55)
        for secax in getattr(ax, "child_axes", ()):
            secax.tick_params(colors=fg)
            secax.xaxis.label.set_color(fg)
            secax.yaxis.label.set_color(fg)
            for spine in secax.spines.values():
                spine.set_edgecolor(fg_muted)
        leg = ax.get_legend()
        if leg is not None:
            frame = leg.get_frame()
            if frame is not None:
                frame.set_facecolor(p.bg_card)
                frame.set_edgecolor(border)
            for txt in leg.get_texts():
                txt.set_color(fg)

    canvas = getattr(fig, "canvas", None)
    if canvas is not None:
        toolbar = getattr(getattr(canvas, "manager", None), "toolbar", None)
        if toolbar is not None and hasattr(toolbar, "_actions"):
            try:
                from pypolar.plotting.toolbar import style_matplotlib_toolbar

                style_matplotlib_toolbar(toolbar)
            except Exception:
                pass
        canvas.draw_idle()


def _new_figure_and_axes(
    figsize: Tuple[float, float], *, docked: bool
) -> Tuple[Any, Any]:
    bg = get_palette().figure_bg
    if docked:
        fig = Figure(figsize=figsize, facecolor=bg)
        ax = fig.add_subplot(111)
        ax.set_facecolor(bg)
        return fig, ax
    fig, ax = plt.subplots(figsize=figsize, facecolor=bg)
    ax.set_facecolor(bg)
    return fig, ax


def _set_window_title(fig: Any, title: str, *, docked: bool) -> None:
    if not docked and getattr(fig.canvas, "manager", None) is not None:
        fig.canvas.manager.set_window_title(title)


def plot_composite(
    var: Variable,
    datastack: DataStack,
    vmin: float,
    vmax: float,
    options: PlotOptions,
    *,
    show_ui: bool,
    save_to_disk: bool,
    docked: bool = False,
    link_manager: Optional[FigureLinkManager] = None,
) -> Optional[Tuple[Any, str]]:
    """Plot and optionally save a composite (intensity + variable overlay) figure."""
    if not (show_ui or save_to_disk):
        return None
    use_docked = bool(docked and show_ui)
    fig, ax = _new_figure_and_axes(options.figsize, docked=use_docked)
    title = f"{var.name} Composite  {datastack.stem}"
    try:
        fig.type = "Composite"  # type: ignore[attr-defined]
        fig.var = var.name  # type: ignore[attr-defined]
        fig.width = datastack.width  # type: ignore[attr-defined]
        fig.height = datastack.height  # type: ignore[attr-defined]
        fig.docked_title = title  # type: ignore[attr-defined]
        _set_window_title(fig, title, docked=use_docked)
        ax.set_axis_on() if options.show_axes else ax.set_axis_off()
        datastack.plot_intensity(
            ax, contrast=options.contrast, rotation=options.figure_rotation
        )
        handle = var.imshow(
            vmin,
            vmax,
            colorblind=options.colorblind,
            rotation=options.figure_rotation,
            ax=ax,
        )
        fit_axes_to_image(ax, datastack.width, datastack.height)
        _apply_scale_bar_from_options(ax, options)
        handle.format_cursor_data = _EmptyCursorData()
        handle.set_picker(False)
        ax.format_coord = _make_pixel_coord_formatter(
            datastack, var, figure_rotation=options.figure_rotation
        )

        if options.show_colorbar:
            cax = make_axes_locatable(ax).append_axes("right", size="7%", pad="2%")
            fig.colorbar(handle, cax=cax)
        apply_figure_theme(fig)
        fig._pypolar_spec = PyfigSpec(  # type: ignore[attr-defined]
            fig_type="Composite",
            title=title,
            stem=datastack.stem,
            width=datastack.width,
            height=datastack.height,
            display=datastack.display,
            var_name=var.name,
            vmin=float(vmin),
            vmax=float(vmax),
            options=plot_options_to_dict(options),
            xlim=tuple(float(v) for v in ax.get_xlim()),
            ylim=tuple(float(v) for v in ax.get_ylim()),
            intensity=datastack.intensity,
            var_values=var.values,
        )

        if save_to_disk:
            if options.figure_extension.strip().lower() == ".tif (imagej)":
                save_imagej_composite_tif(
                    datastack, var, colorblind=options.colorblind
                )
            else:
                ext = normalize_figure_extension(options.figure_extension)
                out_file = datastack.file.with_name(
                    f"{datastack.stem}_{var.name}Composite{ext}"
                )
                save_figure(fig, out_file, ext)

        if show_ui and link_manager is not None:
            link_manager.register(
                (datastack.stem, datastack.width, datastack.height), ax
            )
        return (fig, title) if use_docked else None
    finally:
        if not show_ui and not use_docked:
            plt.close(fig)


def plot_sticks(
    var: Variable,
    datastack: DataStack,
    vmin: float,
    vmax: float,
    options: PlotOptions,
    *,
    show_ui: bool,
    save_to_disk: bool,
    docked: bool = False,
    link_manager: Optional[FigureLinkManager] = None,
) -> Optional[Tuple[Any, str]]:
    """Plot and optionally save an orientation sticks figure."""
    if not (show_ui or save_to_disk):
        return None
    use_docked = bool(docked and show_ui)
    fig, ax = _new_figure_and_axes(options.figsize, docked=use_docked)
    title = f"{var.name} Sticks  {datastack.stem}"
    try:
        fig.type = "Sticks"  # type: ignore[attr-defined]
        fig.var = var.name  # type: ignore[attr-defined]
        fig.width = datastack.width  # type: ignore[attr-defined]
        fig.height = datastack.height  # type: ignore[attr-defined]
        fig.docked_title = title  # type: ignore[attr-defined]
        _set_window_title(fig, title, docked=use_docked)
        ax.set_axis_on() if options.show_axes else ax.set_axis_off()
        handle = datastack.plot_intensity(
            ax, contrast=options.contrast, rotation=options.figure_rotation
        )
        sticks = build_sticks_collection(
            var,
            datastack,
            step_x=options.step_x,
            step_y=options.step_y,
            rotation=options.figure_rotation,
            colorblind=options.colorblind,
        )
        sticks.set_clim([vmin, vmax])
        ax.add_collection(sticks)
        fit_axes_to_image(ax, datastack.width, datastack.height)
        _apply_scale_bar_from_options(ax, options)
        handle.format_cursor_data = _EmptyCursorData()
        handle.set_picker(False)
        ax.format_coord = _make_pixel_coord_formatter(
            datastack, var, figure_rotation=options.figure_rotation
        )

        if options.show_colorbar:
            cax = make_axes_locatable(ax).append_axes("right", size="7%", pad="2%")
            fig.colorbar(sticks, cax=cax)
        apply_figure_theme(fig)
        rho_vals = (
            datastack.vars[0].values
            if datastack.vars and datastack.vars[0].name != var.name
            else None
        )
        fig._pypolar_spec = PyfigSpec(  # type: ignore[attr-defined]
            fig_type="Sticks",
            title=title,
            stem=datastack.stem,
            width=datastack.width,
            height=datastack.height,
            display=datastack.display,
            var_name=var.name,
            vmin=float(vmin),
            vmax=float(vmax),
            options=plot_options_to_dict(options),
            xlim=tuple(float(v) for v in ax.get_xlim()),
            ylim=tuple(float(v) for v in ax.get_ylim()),
            intensity=datastack.intensity,
            var_values=var.values,
            rho_values=rho_vals,
        )

        if save_to_disk:
            ext = normalize_figure_extension(options.figure_extension)
            out_file = datastack.file.with_name(
                f"{datastack.stem}_{var.name}_Sticks{ext}"
            )
            save_figure(fig, out_file, ext)

        if show_ui and link_manager is not None:
            link_manager.register(
                (datastack.stem, datastack.width, datastack.height), ax
            )
        return (fig, title) if use_docked else None
    finally:
        if not show_ui and not use_docked:
            plt.close(fig)


def plot_histogram(
    var: Variable,
    datastack: DataStack,
    roi_map: np.ndarray,
    vmin: float,
    vmax: float,
    options: PlotOptions,
    *,
    show_ui: bool,
    save_to_disk: bool,
    roi: Optional[Dict[str, Any]] = None,
    docked: bool = False,
) -> List[Tuple[Any, str]]:
    """Plot and optionally save linear/polar histogram(s) for ``var``."""
    if not (show_ui or save_to_disk):
        return []
    use_docked = bool(docked and show_ui)
    mask = get_slice_roi(roi_map, roi["indx"] if roi is not None else None)
    symbol = var.unit_symbol
    docked_figs: List[Tuple[Any, str]] = []

    for htype in var.type_histo:
        fig = Figure(figsize=options.figsize) if use_docked else plt.figure(figsize=options.figsize)
        try:
            fig.type = "Histogram"  # type: ignore[attr-defined]
            fig.var = var.name  # type: ignore[attr-defined]
            title_suffix = f"for ROI {roi['indx']} " if roi is not None else ""
            title = f"{var.name} Histogram  {title_suffix}{datastack.stem}"
            fig.docked_title = title  # type: ignore[attr-defined]
            _set_window_title(fig, title, docked=use_docked)
            var.histo(
                mask,
                htype=htype,
                vmin=vmin,
                vmax=vmax,
                colorblind=options.colorblind,
                rotation=options.figure_rotation,
                nbins=options.nbins,
                fig=fig if use_docked else None,
            )
            ax = fig.axes[0]
            ax._pypolar_show_axes = options.show_axes  # type: ignore[attr-defined]
            apply_figure_theme(fig)
            ax.format_coord = _HistCoordFormatter(
                ax, htype, var.unicode, var.display_style, symbol
            )
            fig._pypolar_spec = PyfigSpec(  # type: ignore[attr-defined]
                fig_type="Histogram",
                title=title,
                stem=datastack.stem,
                width=datastack.width,
                height=datastack.height,
                display=datastack.display,
                var_name=var.name,
                vmin=float(vmin),
                vmax=float(vmax),
                htype=htype,
                roi_indx=int(roi["indx"]) if roi is not None else None,
                options=plot_options_to_dict(options),
                hist_values=np.asarray(getattr(ax, "values", np.array([])), dtype=float),
            )

            if save_to_disk:
                ext = normalize_figure_extension(options.figure_extension)
                roi_suffix = f"_perROI_{roi['indx']}" if roi is not None else ""
                histo_tag = "(0-90)" if htype == "polar3" else ""
                out_file = datastack.file.with_name(
                    f"{datastack.stem}_Histo{histo_tag}{var.name}"
                    f"{roi_suffix}{ext}"
                )
                save_figure(fig, out_file, ext)

            if use_docked:
                docked_figs.append((fig, title))
        finally:
            if not show_ui and not use_docked:
                plt.close(fig)
    return docked_figs


def plot_intensity(
    datastack: DataStack,
    options: PlotOptions,
    *,
    show_ui: bool,
    save_to_disk: bool,
    edge_contours: Optional[Sequence[np.ndarray]] = None,
    docked: bool = False,
    link_manager: Optional[FigureLinkManager] = None,
) -> Optional[Tuple[Any, str]]:
    """Plot and optionally save the intensity figure (with ROIs and optional contours)."""
    if not (show_ui or save_to_disk):
        return None
    use_docked = bool(docked and show_ui)
    fig, ax = _new_figure_and_axes(options.figsize, docked=use_docked)
    title = f"Intensity  {datastack.stem}"
    try:
        fig.type = "Intensity"  # type: ignore[attr-defined]
        fig.var = None  # type: ignore[attr-defined]
        fig.width = datastack.width  # type: ignore[attr-defined]
        fig.height = datastack.height  # type: ignore[attr-defined]
        fig.docked_title = title  # type: ignore[attr-defined]
        _set_window_title(fig, title, docked=use_docked)
        ax.axis("on" if options.show_axes else "off")

        handle = datastack.plot_intensity(
            ax, contrast=options.contrast, rotation=options.figure_rotation
        )
        add_roi_patches(
            datastack,
            ax,
            None if use_docked else fig.canvas,
            rotation_deg=options.figure_rotation,
        )
        handle.format_cursor_data = _EmptyCursorData()
        ax.format_coord = _make_pixel_coord_formatter(
            datastack, figure_rotation=options.figure_rotation
        )

        scatter_handle = None
        if edge_contours:
            cmap = (
                resolve_colormap(COLORWHEEL_TOKEN) if options.colorblind else "hsv"
            )
            center = np.array([datastack.width / 2.0, datastack.height / 2.0])
            for contour in edge_contours:
                angles = angle_edge(contour)[0] % 180.0
                pts = contour
                if options.figure_rotation:
                    angles = (angles + options.figure_rotation) % 180.0
                    pts = rotate_points(contour, options.figure_rotation, center)
                scatter_handle = ax.scatter(
                    pts[:, 0], pts[:, 1], c=angles, cmap=cmap, s=4, vmin=0, vmax=180
                )
        fit_axes_to_image(ax, datastack.width, datastack.height)
        _apply_scale_bar_from_options(ax, options)

        if options.show_colorbar and scatter_handle is not None:
            cax = make_axes_locatable(ax).append_axes("right", size="7%", pad="2%")
            fig.colorbar(scatter_handle, cax=cax)
        apply_figure_theme(fig)
        fig._pypolar_spec = PyfigSpec(  # type: ignore[attr-defined]
            fig_type="Intensity",
            title=title,
            stem=datastack.stem,
            width=datastack.width,
            height=datastack.height,
            display=datastack.display,
            options=plot_options_to_dict(options),
            xlim=tuple(float(v) for v in ax.get_xlim()),
            ylim=tuple(float(v) for v in ax.get_ylim()),
            rois=list(datastack.rois),
            intensity=datastack.intensity,
            edge_contours=(
                [np.asarray(c, dtype=float) for c in edge_contours]
                if edge_contours
                else None
            ),
        )

        if save_to_disk:
            ext = normalize_figure_extension(options.figure_extension)
            out_file = datastack.file.with_name(
                f"{datastack.stem}_Intensity{ext}"
            )
            save_figure(fig, out_file, ext)

        if show_ui and link_manager is not None:
            link_manager.register(
                (datastack.stem, datastack.width, datastack.height), ax
            )
        return (fig, title) if use_docked else None
    finally:
        if not show_ui and not use_docked:
            plt.close(fig)


@dataclass(frozen=True)
class PixelModulationData:
    """Measured vs. fitted polarization modulation curve and metrics for one pixel."""

    x: int
    y: int
    slices: np.ndarray
    angles_deg: np.ndarray
    signal: np.ndarray
    signal_fit: np.ndarray
    residuals: np.ndarray
    sigma_band: np.ndarray
    chi2: float
    r_squared: float
    intensity: float
    intensity_str: str
    var_values: Tuple[Tuple[str, str, float, str], ...]
    stem: str = ""
    method: str = ""


def canvas_xy_to_pixel(
    x_disp: float,
    y_disp: float,
    width: int,
    height: int,
    *,
    figure_rotation: float = 0.0,
) -> Tuple[int, int]:
    """Map displayed canvas coordinates ``(x_disp, y_disp)`` back to integer stack pixel ``(ix, iy)``."""
    x, y = float(x_disp), float(y_disp)
    if figure_rotation != 0.0:
        theta = np.deg2rad(figure_rotation)
        x0, y0 = width / 2.0, height / 2.0
        x, y = (
            x0 + (x - x0) * np.cos(theta) - (y - y0) * np.sin(theta),
            y0 + (x - x0) * np.sin(theta) + (y - y0) * np.cos(theta),
        )
    return int(round(x)), int(round(y))


def extract_pixel_modulation(
    datastack: DataStack,
    x: int,
    y: int,
    *,
    polar_dir: str = "clockwise",
    offset_angle: float = 0.0,
    figure_rotation: float = 0.0,
) -> Optional[PixelModulationData]:
    """Extract measured vs. fitted modulation curve and fit metrics for pixel ``(x, y)``.

    Returns ``None`` if the pixel is out of bounds, masked (``NaN``), or if fit
    arrays have not been computed on ``datastack``.
    """
    if (
        not datastack.vars
        or datastack.field.ndim != 3
        or datastack.field_fit.ndim != 3
        or not (0 <= y < datastack.height and 0 <= x < datastack.width)
    ):
        return None
    if (
        y >= datastack.field.shape[1]
        or x >= datastack.field.shape[2]
        or y >= datastack.field_fit.shape[1]
        or x >= datastack.field_fit.shape[2]
    ):
        return None
    rho_raw = float(datastack.vars[0].values[y, x])
    if not np.isfinite(rho_raw):
        return None

    signal = np.asarray(datastack.field[:, y, x], dtype=float)
    signal_fit = np.asarray(datastack.field_fit[:, y, x], dtype=float)
    nangle = int(signal.shape[0])
    if (
        nangle <= 0
        or signal_fit.shape[0] != nangle
        or not np.all(np.isfinite(signal))
        or not np.all(np.isfinite(signal_fit))
    ):
        return None

    slices = np.arange(1, nangle + 1, dtype=float)
    polardir = -1 if polar_dir == "clockwise" else 1
    angles_deg = polardir * 180.0 / nangle * (slices - 1.0) + float(offset_angle)
    residuals = signal - signal_fit
    sigma_band = 2.0 * np.sqrt(np.maximum(signal_fit, 0.0))

    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((signal - np.mean(signal)) ** 2))
    r_squared = float(1.0 - ss_res / ss_tot) if ss_tot > 1e-12 else float("nan")

    chi2 = (
        float(datastack.chi2[y, x])
        if datastack.chi2.ndim == 2
        and y < datastack.chi2.shape[0]
        and x < datastack.chi2.shape[1]
        else float("nan")
    )
    intensity = (
        float(datastack.intensity[y, x])
        if datastack.intensity.ndim == 2
        and y < datastack.intensity.shape[0]
        and x < datastack.intensity.shape[1]
        else float(np.sum(signal))
    )
    intensity_str = datastack.display.format(intensity)

    rho = float(np.mod(2.0 * (rho_raw + figure_rotation), 360.0) / 2.0)
    var_entries: List[Tuple[str, str, float, str]] = [
        (
            datastack.vars[0].name,
            datastack.vars[0].unicode or datastack.vars[0].name,
            rho,
            datastack.vars[0].unit_symbol,
        )
    ]
    for var in datastack.vars[1:]:
        if var.name == "Rho":
            continue
        val = float(var.values[y, x])
        var_entries.append(
            (var.name, var.unicode or var.name, val, var.unit_symbol)
        )

    return PixelModulationData(
        x=int(x),
        y=int(y),
        slices=slices,
        angles_deg=angles_deg,
        signal=signal,
        signal_fit=signal_fit,
        residuals=residuals,
        sigma_band=sigma_band,
        chi2=chi2,
        r_squared=r_squared,
        intensity=intensity,
        intensity_str=intensity_str,
        var_values=tuple(var_entries),
        stem=datastack.stem,
        method=datastack.method,
    )


def plot_individual_fit(
    datastack: DataStack,
    x: int,
    y: int,
    *,
    polar_dir: str,
    offset_angle: float,
    figure_rotation: float,
) -> None:
    """Plot measured vs fitted polarization modulation and residuals for pixel ``(x, y)``."""
    data = extract_pixel_modulation(
        datastack,
        x,
        y,
        polar_dir=polar_dir,
        offset_angle=offset_angle,
        figure_rotation=figure_rotation,
    )
    if data is None:
        return

    fig, axs = plt.subplots(2, 1, figsize=(12, 8))
    fig.type = "Individual Fit"  # type: ignore[attr-defined]
    fig.var = None  # type: ignore[attr-defined]
    _set_fig_title(fig, f"Individual Fit : {datastack.stem}")

    order = np.argsort(data.angles_deg)
    angles_sorted = data.angles_deg[order]
    signal_sorted = data.signal[order]
    fit_sorted = data.signal_fit[order]
    residuals_sorted = data.residuals[order]
    sigma_sorted = data.sigma_band[order]

    parts = [f"{datastack.vars[0].latex} = {data.var_values[0][2]:.2f}"]
    for var in datastack.vars:
        if var.name != "Rho":
            parts.append(f"{var.latex} = {var.values[y, x]:.2f}")
    titles = [
        ", ".join(parts),
        (
            r"$\chi_2$ = "
            f"{data.chi2:.2f}"
            r",   $I$ =  "
            f"{data.intensity_str}"
        ),
    ]
    ylabels = ("counts", "residuals")

    axs[0].plot(
        angles_sorted, signal_sorted, "*", angles_sorted, fit_sorted, "r-", lw=2
    )
    axs[1].plot(
        angles_sorted,
        residuals_sorted,
        "+",
        angles_sorted,
        sigma_sorted,
        "r-",
        angles_sorted,
        -sigma_sorted,
        "r-",
        lw=2,
    )

    polardir = -1 if polar_dir == "clockwise" else 1
    nangle = int(data.slices.shape[0])

    def indx2alpha(k: np.ndarray) -> np.ndarray:
        return polardir * 180.0 / nangle * (k - 1) + offset_angle

    def alpha2indx(a: np.ndarray) -> np.ndarray:
        return polardir * nangle / 180.0 * (a - offset_angle) + 1

    x_min = float(angles_sorted[0])
    x_max = float(angles_sorted[-1])
    if x_max == x_min:
        x_min, x_max = x_min - 10.0, x_max + 10.0

    for title, ylabel, ax_ in zip(titles, ylabels, axs):
        ax_.set_xlabel(r"Polarization angle $\alpha$ ($^\circ$)", fontsize=DEFAULT_FONTSIZE)
        ax_.set_ylabel(ylabel, fontsize=DEFAULT_FONTSIZE)
        ax_.set_xlim((x_min, x_max))
        ax_.xaxis.set_major_formatter(lambda val, _pos: f"{val:.0f}\u00B0")
        ax_.set_title(title, fontsize=HEADER_FONTSIZE, pad=36)
        secax = ax_.secondary_xaxis("top", functions=(alpha2indx, indx2alpha))
        secax.set_xlabel("slice", fontsize=DEFAULT_FONTSIZE)
        secax.xaxis.set_major_locator(MaxNLocator(integer=True))

    plt.subplots_adjust(hspace=0.95, top=0.88)
    axs[0].format_coord = (
        lambda xv, yv: f"(\u03B1={xv:.0f}\u00B0, slice={round(float(alpha2indx(xv)))})\n"
        f" count={datastack.display.format(yv)}"
    )
    axs[1].format_coord = (
        lambda xv, yv: f"(\u03B1={xv:.0f}\u00B0, slice={round(float(alpha2indx(xv)))})\n"
        f" residual={datastack.display.format(yv)}"
    )
    apply_figure_theme(fig)


def plot_registration_quality(
    overlay_images: Sequence[np.ndarray],
    beads_stem: str,
    manders: Sequence[float],
    pearson: Sequence[float],
    contrast_threshold: float,
    sigma: float,
) -> None:
    """Display the 2x2 quadrant registration overlay and quality metrics."""
    fig, axs = plt.subplots(2, 2, sharex=True, sharey=True)
    fig.type = "Calibration"  # type: ignore[attr-defined]
    fig.var = None  # type: ignore[attr-defined]
    _set_fig_title(fig, f"Quality of calibration: {beads_stem}")
    fig.suptitle(
        f"Manders = {np.amin(manders):.2f}   Pearson = {np.amin(pearson):.2f}   "
        f"(for contrast = {contrast_threshold:.2f} and sigma = {sigma:.2f})",
        fontsize=10,
        x=0.45,
    )
    titles = ("UL", "UR", "LL", "LR")
    for im, title, ax in zip(overlay_images, titles, axs.ravel()):
        h = ax.imshow(im)
        fit_axes_to_image(ax, im.shape[1], im.shape[0])
        h.format_cursor_data = lambda _val: ""
        ax.set_title(title)
        ax.set_axis_off()
        ax.format_coord = lambda x, y: f"(x={x:.0f}, y={y:.0f})"
    apply_figure_theme(fig)
    fig.show()


def plot_calibration_results(
    disks: Dict[str, Dict[str, Any]],
    *,
    show_detailed: bool = False,
) -> None:
    """Plot 1PF calibration ``Std(Psi)`` (and detailed ``Psi``/``Rho`` scatter plots)."""
    disks_indx = [int(details["index"]) for details in disks.values()]
    ncolors = max(1, len(disks_indx))
    cmap_psi = plt.get_cmap("hsv", ncolors)
    colors = cmap_psi(np.arange(ncolors))

    # 1. Std(Psi) vs Disk #
    fig, ax = plt.subplots(figsize=(12, 6))
    fig.type = "CalibrationPlot"  # type: ignore[attr-defined]
    fig.var = None  # type: ignore[attr-defined]
    _set_fig_title(fig, "StdPsi function of Disk Cone")
    ax.set_xticks(np.arange(len(disks_indx)))
    ax.set_xticklabels(disks_indx, rotation=90, ha="left")
    ax.set_xlabel("Disk #", fontsize=25)
    ax.set_ylabel(r"Std $\psi$", fontsize=30)
    x_std = list(range(len(disks)))
    y_std = [float(details["std_psi"]) for details in disks.values()]
    ax.scatter(x_std, y_std, color=colors[: len(disks)], s=25, marker="o")
    apply_figure_theme(fig)

    if show_detailed:
        # 2. Psi vs Disk #
        fig, ax = plt.subplots(figsize=(12, 6))
        fig.type, fig.var = "CalibrationPlot", None  # type: ignore[attr-defined]
        _set_fig_title(fig, "Psi function of Disk Cone")
        ax.set_xticks(np.arange(len(disks_indx)))
        ax.set_xticklabels(disks_indx, rotation=90, ha="left")
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax.set_xlabel("Disk #", fontsize=22)
        ax.set_ylabel(r"$\psi$", fontsize=25)
        xs, ys, cs = [], [], []
        for idx, details in enumerate(disks.values()):
            vals = details["psi_values"]
            xs.extend([idx] * len(vals))
            ys.extend(vals)
            cs.extend([colors[idx]] * len(vals))
        ax.scatter(xs, ys, color=cs, s=25, marker="o")
        apply_figure_theme(fig)

        # 3. Rho vs Disk #
        fig, ax = plt.subplots(figsize=(12, 6))
        fig.type, fig.var = "CalibrationPlot", None  # type: ignore[attr-defined]
        _set_fig_title(fig, "Rho function of Disk Cone")
        ax.set_xticks(np.arange(len(disks_indx)))
        ax.set_xticklabels(disks_indx, rotation=90, ha="left")
        ax.set_xlabel("Disk #", fontsize=22)
        ax.set_ylabel(r"$\rho$", fontsize=25)
        ax.set_ylim(0, 180)
        xs, ys, cs = [], [], []
        for idx, details in enumerate(disks.values()):
            vals = details["rho_values"]
            xs.extend([idx] * len(vals))
            ys.extend(vals)
            cs.extend([colors[idx]] * len(vals))
        ax.scatter(xs, ys, color=cs, s=25, marker="o")
        apply_figure_theme(fig)

        # 4. Psi vs Rho
        fig, ax = plt.subplots(figsize=(8, 6))
        fig.type, fig.var = "CalibrationPlot", None  # type: ignore[attr-defined]
        _set_fig_title(fig, "Psi function of Rho")
        ax.set_xlabel(r"$\rho$", fontsize=25)
        ax.set_ylabel(r"$\psi$", fontsize=25)
        ax.set_xlim(0, 180)
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        xs, ys, cs = [], [], []
        for idx, details in enumerate(disks.values()):
            vals_p = details["psi_values"]
            xs.extend(details["rho_values"])
            ys.extend(vals_p)
            cs.extend([colors[idx]] * len(vals_p))
        ax.scatter(xs, ys, color=cs, s=25, marker="o")
        apply_figure_theme(fig)

    plt.show()


def _set_fig_title(fig: Any, title: str) -> None:
    mgr = getattr(getattr(fig, "canvas", None), "manager", None)
    if mgr is not None:
        mgr.set_window_title(title)


def _get_fig_title(fig: Any) -> str:
    docked_title = getattr(fig, "docked_title", None)
    if docked_title:
        return str(docked_title)
    mgr = getattr(getattr(fig, "canvas", None), "manager", None)
    return mgr.get_window_title() if mgr is not None else ""


def update_histogram_bins_on_figures(
    datastack: Optional[DataStack],
    nbins: int,
    colorblind: bool,
    figures: Optional[Sequence[Any]] = None,
    *,
    include_standalone: bool = False,
) -> None:
    """Re-bin open histogram figures (floating or docked) matching ``datastack`` or reopened ``.pyfig``s."""
    from matplotlib import _pylab_helpers

    fig_list = (
        list(figures)
        if figures is not None
        else [mgr.canvas.figure for mgr in _pylab_helpers.Gcf.get_all_fig_managers()]
    )
    for fig in fig_list:
        if getattr(fig, "type", None) != "Histogram" or not getattr(fig, "axes", None):
            continue
        title = _get_fig_title(fig)
        matches_stack = datastack is not None and datastack.stem in title
        if not matches_stack and not include_standalone:
            continue
        var_name = getattr(fig, "var", "") or ""
        var = datastack.get_var(var_name) if (datastack is not None and matches_stack) else None
        if var is None and var_name:
            var = Variable(var_name)
        if var is None:
            continue
        cmap = var.get_colormap(colorblind)
        ax = fig.axes[0]
        data_vals = getattr(ax, "values", np.array([]))
        is_polar = ax.name == "polar"
        vmin, vmax = np.rad2deg(ax.get_xlim()) if is_polar else ax.get_xlim()
        vmin_, vmax_ = (0.0, 180.0) if var.name.startswith("Rho") else (vmin, vmax)
        norm = mpl.colors.Normalize(vmin=vmin_, vmax=vmax_)

        for patch in list(ax.patches):
            patch.remove()
        nbins_safe = max(1, int(nbins))
        bins = np.linspace(vmin, vmax, nbins_safe + 1)
        distribution, bin_edges = np.histogram(
            data_vals, bins=bins, range=(vmin, vmax)
        )
        bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
        width = np.deg2rad(bins[1] - bins[0]) if is_polar else (bins[1] - bins[0])
        colors = cmap(norm(bin_centers))
        plot_centers = np.deg2rad(bin_centers) if is_polar else bin_centers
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
        if is_polar and max_count > 0:
            num = 10 ** max(0, len(str(max_count)) - 2)
            ax.set_rticks(np.floor(np.linspace(0, max_count, 3) / num) * num)
        spec = getattr(fig, "_pypolar_spec", None)
        if spec is not None:
            spec.options["nbins"] = nbins_safe
            spec.options["colorblind"] = bool(colorblind)
        fig.canvas.draw_idle()
