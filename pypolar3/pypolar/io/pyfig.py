"""Portable, compressed, versioned ``.pyfig`` figure serialization for PyPOLAR.

Modern PyPOLAR v3 ``.pyfig`` files are standard ZIP archives containing:

- ``manifest.json``: figure type, variable metadata, display options, axes
  limits, ROIs, and schema version.
- ``arrays.npz``: NumPy arrays required to reconstruct the interactive figure
  (intensity, variable map, optional ``Rho`` orientation field for sticks,
  histogram values, and optional edge contours).

This avoids the fragility, bloat, and security risks of raw Matplotlib pickles
while restoring full v3 interactivity (docked/undocked display, Light/Dark
theme, live colorblind/scale-bar/axes/colorbar/stick-spacing/bin-count updates,
Crop Manager, and synchronized zoom/pan). Legacy pickled ``.pyfig`` files remain
readable via an automatic fallback path.
"""

from __future__ import annotations

import gzip
import io
import json
import os
import pickle
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from pypolar.config import __version__
from pypolar.core.models import DataStack, Stack, Variable

PYFIG_FORMAT = "pypolar-pyfig"
PYFIG_FORMAT_VERSION = 1
_ZIP_MAGIC = b"PK\x03\x04"
_GZIP_MAGIC = b"\x1f\x8b"


@dataclass
class PyfigSpec:
    """Self-contained data and display specification for a PyPOLAR figure."""

    fig_type: str
    title: str
    stem: str
    width: int = 0
    height: int = 0
    display: str = "{:.0f}"
    var_name: Optional[str] = None
    vmin: float = 0.0
    vmax: float = 180.0
    htype: Optional[str] = None
    roi_indx: Optional[int] = None
    options: Dict[str, Any] = field(default_factory=dict)
    xlim: Optional[Tuple[float, float]] = None
    ylim: Optional[Tuple[float, float]] = None
    rois: List[Dict[str, Any]] = field(default_factory=list)
    intensity: Optional[np.ndarray] = None
    var_values: Optional[np.ndarray] = None
    rho_values: Optional[np.ndarray] = None
    hist_values: Optional[np.ndarray] = None
    edge_contours: Optional[List[np.ndarray]] = None

    def make_datastack(self) -> DataStack:
        """Build a lightweight :class:`DataStack` suitable for plotting and live edits."""
        stack = Stack(Path(f"{self.stem or 'figure'}.tif"))
        if self.intensity is not None and self.intensity.ndim == 2:
            stack.height, stack.width = (
                int(self.intensity.shape[0]),
                int(self.intensity.shape[1]),
            )
            stack.intensity = np.asarray(self.intensity, dtype=float)
        else:
            stack.width = int(self.width)
            stack.height = int(self.height)
            stack.intensity = np.zeros(
                (max(1, stack.height), max(1, stack.width)), dtype=float
            )
        stack.display = self.display or "{:.0f}"

        ds = DataStack(stack)
        ds.rois = _clone_rois(self.rois)

        vars_list: List[Variable] = []
        if self.rho_values is not None:
            vars_list.append(Variable("Rho", values=self.rho_values))
        if self.var_name:
            if self.var_values is not None:
                v = Variable(self.var_name, values=self.var_values)
            elif self.hist_values is not None:
                v = Variable(self.var_name, values=self.hist_values)
            else:
                v = Variable(self.var_name)
            if not vars_list and self.var_name == "Rho":
                vars_list.append(v)
            elif all(existing.name != v.name for existing in vars_list):
                vars_list.append(v)
        ds.vars = vars_list
        return ds


def _serialize_rois(rois: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for roi in rois:
        verts = roi.get("vertices")
        verts_list = (
            np.asarray(verts, dtype=float).tolist() if verts is not None else [[], []]
        )
        label = roi.get("label")
        label_list = list(label) if isinstance(label, (tuple, list)) else None
        out.append(
            {
                "indx": int(roi.get("indx", len(out) + 1)),
                "label": label_list,
                "vertices": verts_list,
                "ILow": float(roi.get("ILow", 0.0)),
                "label 1": str(roi.get("label 1", "")),
                "label 2": str(roi.get("label 2", "")),
                "label 3": str(roi.get("label 3", "")),
                "select": bool(roi.get("select", True)),
            }
        )
    return out


def _deserialize_rois(raw_rois: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idx, roi in enumerate(raw_rois, start=1):
        verts = np.asarray(roi.get("vertices", [[], []]), dtype=float)
        raw_label = roi.get("label")
        label = (
            (float(raw_label[0]), float(raw_label[1]))
            if isinstance(raw_label, (list, tuple)) and len(raw_label) >= 2
            else (
                (float(verts[0, 0]), float(verts[1, 0]))
                if verts.ndim == 2 and verts.shape[0] >= 2 and verts.shape[1] >= 1
                else (0.0, 0.0)
            )
        )
        out.append(
            {
                "indx": int(roi.get("indx", idx)),
                "label": label,
                "vertices": verts,
                "ILow": float(roi.get("ILow", 0.0)),
                "label 1": str(roi.get("label 1", "")),
                "label 2": str(roi.get("label 2", "")),
                "label 3": str(roi.get("label 3", "")),
                "select": bool(roi.get("select", True)),
            }
        )
    return out


def _clone_rois(rois: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return _deserialize_rois(_serialize_rois(rois))


def plot_options_to_dict(options: Any) -> Dict[str, Any]:
    """Convert a :class:`PlotOptions` instance into a JSON-serializable dict."""
    return {
        "figsize": [float(options.figsize[0]), float(options.figsize[1])],
        "contrast": float(options.contrast),
        "figure_rotation": float(options.figure_rotation),
        "colorblind": bool(options.colorblind),
        "show_axes": bool(options.show_axes),
        "show_colorbar": bool(options.show_colorbar),
        "show_scale_bar": bool(options.show_scale_bar),
        "pixel_size_nm": float(options.pixel_size_nm),
        "scale_bar_length_um": float(options.scale_bar_length_um),
        "scale_bar_location": str(options.scale_bar_location),
        "scale_bar_color": str(options.scale_bar_color),
        "nbins": int(options.nbins),
        "step_x": int(options.step_x),
        "step_y": int(options.step_y),
    }


def snapshot_pyfig_spec(fig: Any) -> Optional[PyfigSpec]:
    """Capture the live state of a PyPOLAR figure into a :class:`PyfigSpec`."""
    base = getattr(fig, "_pypolar_spec", None)
    if not isinstance(base, PyfigSpec):
        return None

    opts = dict(base.options)
    try:
        fw, fh = fig.get_size_inches()
        if np.isfinite(fw) and np.isfinite(fh) and fw > 0 and fh > 0:
            opts["figsize"] = [float(fw), float(fh)]
    except Exception:
        pass

    xlim = base.xlim
    ylim = base.ylim
    axes = getattr(fig, "axes", ())
    if axes:
        ax = axes[0]
        if base.fig_type in ("Composite", "Sticks", "Intensity"):
            try:
                x0, x1 = ax.get_xlim()
                y0, y1 = ax.get_ylim()
                xlim = (float(x0), float(x1))
                ylim = (float(y0), float(y1))
            except Exception:
                pass
            opts["show_axes"] = bool(getattr(ax, "axison", opts.get("show_axes", True)))
            opts["show_colorbar"] = len(axes) >= 2
        elif base.fig_type == "Histogram":
            opts["show_axes"] = bool(
                getattr(ax, "_pypolar_show_axes", opts.get("show_axes", True))
            )
            if getattr(ax, "patches", None):
                opts["nbins"] = int(len(ax.patches))

    title = str(getattr(fig, "docked_title", "") or base.title)
    return PyfigSpec(
        fig_type=base.fig_type,
        title=title,
        stem=base.stem,
        width=int(getattr(fig, "width", base.width) or base.width),
        height=int(getattr(fig, "height", base.height) or base.height),
        display=base.display,
        var_name=base.var_name,
        vmin=float(base.vmin),
        vmax=float(base.vmax),
        htype=base.htype,
        roi_indx=base.roi_indx,
        options=opts,
        xlim=xlim,
        ylim=ylim,
        rois=_clone_rois(base.rois),
        intensity=base.intensity,
        var_values=base.var_values,
        rho_values=base.rho_values,
        hist_values=base.hist_values,
        edge_contours=base.edge_contours,
    )


def _write_structured_pyfig(spec: PyfigSpec, file: Path) -> Path:
    """Atomically write ``spec`` to ``file`` as a compressed ZIP ``.pyfig`` container."""
    target = Path(file)
    target.parent.mkdir(parents=True, exist_ok=True)

    arrays: Dict[str, np.ndarray] = {}
    if spec.intensity is not None:
        arrays["intensity"] = np.asarray(spec.intensity)
    if spec.var_values is not None:
        arrays["var_values"] = np.asarray(spec.var_values)
    if spec.rho_values is not None:
        arrays["rho_values"] = np.asarray(spec.rho_values)
    if spec.hist_values is not None:
        arrays["hist_values"] = np.asarray(spec.hist_values)
    contour_count = 0
    if spec.edge_contours:
        contour_count = len(spec.edge_contours)
        for idx, contour in enumerate(spec.edge_contours):
            arrays[f"edge_contour_{idx}"] = np.asarray(contour, dtype=float)

    manifest: Dict[str, Any] = {
        "format": PYFIG_FORMAT,
        "format_version": PYFIG_FORMAT_VERSION,
        "pypolar_version": __version__,
        "fig_type": spec.fig_type,
        "title": spec.title,
        "stem": spec.stem,
        "width": int(spec.width),
        "height": int(spec.height),
        "display": spec.display,
        "var_name": spec.var_name,
        "vmin": float(spec.vmin),
        "vmax": float(spec.vmax),
        "htype": spec.htype,
        "roi_indx": spec.roi_indx,
        "options": spec.options,
        "xlim": [float(spec.xlim[0]), float(spec.xlim[1])]
        if spec.xlim is not None
        else None,
        "ylim": [float(spec.ylim[0]), float(spec.ylim[1])]
        if spec.ylim is not None
        else None,
        "rois": _serialize_rois(spec.rois),
        "edge_contour_count": contour_count,
    }

    npz_buf = io.BytesIO()
    np.savez(npz_buf, **arrays)

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target.parent),
            prefix=".pyfig_tmp_",
            suffix=".pyfig",
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            with zipfile.ZipFile(
                tf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zf:
                zf.writestr(
                    "manifest.json",
                    json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"),
                )
                zf.writestr("arrays.npz", npz_buf.getvalue())
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return target


def _write_fallback_pickle_pyfig(fig: Any, file: Path) -> Path:
    """Atomically write a gzip-compressed pickle for non-PyPOLAR Matplotlib figures."""
    target = Path(file)
    target.parent.mkdir(parents=True, exist_ok=True)

    saved_callbacks: List[Tuple[Any, str, Any]] = []
    for ax in getattr(fig, "axes", ()):
        fc = getattr(ax, "format_coord", None)
        if fc is not None and "<locals>" in getattr(fc, "__qualname__", ""):
            saved_callbacks.append((ax, "format_coord", fc))
            delattr(ax, "format_coord")
        for img in getattr(ax, "images", ()):
            fcd = getattr(img, "format_cursor_data", None)
            if fcd is not None and "<locals>" in getattr(fcd, "__qualname__", ""):
                saved_callbacks.append((img, "format_cursor_data", fcd))
                delattr(img, "format_cursor_data")

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target.parent),
            prefix=".pyfig_tmp_",
            suffix=".pyfig",
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            with gzip.GzipFile(fileobj=tf, mode="wb", compresslevel=6) as gz:
                pickle.dump(fig, gz, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        for obj, attr, val in saved_callbacks:
            setattr(obj, attr, val)
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return target


def save_pyfig(fig: Any, file: Path) -> Path:
    """Save a PyPOLAR figure to ``file`` using the structured v3 ZIP container.

    Falls back to an atomic gzip-compressed pickle for arbitrary Matplotlib
    figures that do not carry a :class:`PyfigSpec`.
    """
    spec = snapshot_pyfig_spec(fig)
    if spec is not None:
        return _write_structured_pyfig(spec, Path(file))
    return _write_fallback_pickle_pyfig(fig, Path(file))


def is_structured_pyfig(file: Path) -> bool:
    """Return ``True`` if ``file`` is a v3 structured ZIP ``.pyfig`` archive."""
    path = Path(file)
    try:
        with path.open("rb") as fh:
            if fh.read(4) != _ZIP_MAGIC:
                return False
        with zipfile.ZipFile(path, mode="r") as zf:
            if "manifest.json" not in zf.namelist():
                return False
            meta = json.loads(zf.read("manifest.json").decode("utf-8"))
            return meta.get("format") == PYFIG_FORMAT
    except Exception:
        return False


def read_pyfig_spec(file: Path) -> Optional[PyfigSpec]:
    """Read a structured v3 ``.pyfig`` archive into a :class:`PyfigSpec`, or ``None`` if legacy."""
    path = Path(file)
    with path.open("rb") as fh:
        magic = fh.read(4)
    if magic != _ZIP_MAGIC:
        return None

    with zipfile.ZipFile(path, mode="r") as zf:
        if "manifest.json" not in zf.namelist():
            return None
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        if manifest.get("format") != PYFIG_FORMAT:
            return None

        arrays: Dict[str, np.ndarray] = {}
        if "arrays.npz" in zf.namelist():
            with np.load(io.BytesIO(zf.read("arrays.npz")), allow_pickle=False) as npz:
                for key in npz.files:
                    arrays[key] = npz[key]

    contour_count = int(manifest.get("edge_contour_count", 0) or 0)
    edge_contours: Optional[List[np.ndarray]] = None
    if contour_count > 0:
        edge_contours = [
            arrays[f"edge_contour_{idx}"]
            for idx in range(contour_count)
            if f"edge_contour_{idx}" in arrays
        ]

    raw_xlim = manifest.get("xlim")
    raw_ylim = manifest.get("ylim")
    xlim = (
        (float(raw_xlim[0]), float(raw_xlim[1]))
        if isinstance(raw_xlim, (list, tuple)) and len(raw_xlim) == 2
        else None
    )
    ylim = (
        (float(raw_ylim[0]), float(raw_ylim[1]))
        if isinstance(raw_ylim, (list, tuple)) and len(raw_ylim) == 2
        else None
    )

    return PyfigSpec(
        fig_type=str(manifest.get("fig_type", "")),
        title=str(manifest.get("title", path.stem)),
        stem=str(manifest.get("stem", path.stem)),
        width=int(manifest.get("width", 0) or 0),
        height=int(manifest.get("height", 0) or 0),
        display=str(manifest.get("display", "{:.0f}")),
        var_name=manifest.get("var_name"),
        vmin=float(manifest.get("vmin", 0.0)),
        vmax=float(manifest.get("vmax", 180.0)),
        htype=manifest.get("htype"),
        roi_indx=manifest.get("roi_indx"),
        options=dict(manifest.get("options") or {}),
        xlim=xlim,
        ylim=ylim,
        rois=_deserialize_rois(manifest.get("rois") or []),
        intensity=arrays.get("intensity"),
        var_values=arrays.get("var_values"),
        rho_values=arrays.get("rho_values"),
        hist_values=arrays.get("hist_values"),
        edge_contours=edge_contours,
    )


def load_pyfig_payload(file: Path) -> Tuple[Optional[PyfigSpec], Optional[Any]]:
    """Load ``file`` as either ``(PyfigSpec, None)`` or ``(None, legacy_figure)``."""
    path = Path(file)
    spec = read_pyfig_spec(path)
    if spec is not None:
        return spec, None

    with path.open("rb") as fh:
        head = fh.read(2)
    if head == _GZIP_MAGIC:
        with gzip.open(path, "rb") as gz:
            return None, pickle.load(gz)
    with path.open("rb") as fh:
        return None, pickle.load(fh)


def _options_from_spec(spec: PyfigSpec) -> Any:
    from pypolar.plotting.figures import PlotOptions

    d = spec.options or {}
    raw_fs = d.get("figsize", (5.5, 5.5))
    figsize = (
        (float(raw_fs[0]), float(raw_fs[1]))
        if isinstance(raw_fs, (list, tuple)) and len(raw_fs) == 2
        else (5.5, 5.5)
    )
    return PlotOptions(
        figsize=figsize,
        contrast=float(d.get("contrast", 1.0)),
        figure_rotation=float(d.get("figure_rotation", 0.0)),
        colorblind=bool(d.get("colorblind", False)),
        show_axes=bool(d.get("show_axes", True)),
        show_colorbar=bool(d.get("show_colorbar", True)),
        show_scale_bar=bool(d.get("show_scale_bar", False)),
        pixel_size_nm=float(d.get("pixel_size_nm", 0.0)),
        scale_bar_length_um=float(d.get("scale_bar_length_um", 0.0)),
        scale_bar_location=str(d.get("scale_bar_location", "lower right")),
        scale_bar_color=str(d.get("scale_bar_color", "white")),
        nbins=max(1, int(d.get("nbins", 60))),
        step_x=max(1, int(d.get("step_x", 1))),
        step_y=max(1, int(d.get("step_y", 1))),
        figure_extension=".pyfig",
    )


def build_figure_from_pyfig_spec(
    spec: PyfigSpec,
    *,
    docked: bool = False,
    link_manager: Optional[Any] = None,
    theme_mode: Optional[str] = None,
) -> Tuple[Any, str]:
    """Reconstruct a live interactive Matplotlib figure from a :class:`PyfigSpec`."""
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure

    from pypolar.plotting.figures import (
        _HistCoordFormatter,
        _apply_scale_bar_from_options,
        _set_window_title,
        apply_figure_theme,
        plot_composite,
        plot_intensity,
        plot_sticks,
    )

    opts = _options_from_spec(spec)
    ds = spec.make_datastack()
    title = spec.title or f"{spec.var_name or ''} {spec.fig_type}  {spec.stem}".strip()

    if spec.fig_type == "Composite":
        var = ds.get_var(spec.var_name or "") or Variable(
            spec.var_name or "", values=spec.var_values
        )
        res = plot_composite(
            var,
            ds,
            spec.vmin,
            spec.vmax,
            opts,
            show_ui=True,
            save_to_disk=False,
            docked=docked,
            link_manager=link_manager,
        )
        fig = res[0] if res is not None else plt.gcf()

    elif spec.fig_type == "Sticks":
        var = ds.get_var(spec.var_name or "") or Variable(
            spec.var_name or "", values=spec.var_values
        )
        res = plot_sticks(
            var,
            ds,
            spec.vmin,
            spec.vmax,
            opts,
            show_ui=True,
            save_to_disk=False,
            docked=docked,
            link_manager=link_manager,
        )
        fig = res[0] if res is not None else plt.gcf()

    elif spec.fig_type == "Intensity":
        res = plot_intensity(
            ds,
            opts,
            show_ui=True,
            save_to_disk=False,
            edge_contours=spec.edge_contours,
            docked=docked,
            link_manager=link_manager,
        )
        fig = res[0] if res is not None else plt.gcf()

    elif spec.fig_type == "Histogram":
        var = Variable(
            spec.var_name or "",
            values=(
                spec.hist_values
                if spec.hist_values is not None
                else np.array([], dtype=float)
            ),
        )
        htype = spec.htype or (var.type_histo[0] if var.type_histo else "normal")
        fig = (
            Figure(figsize=opts.figsize)
            if docked
            else plt.figure(figsize=opts.figsize)
        )
        fig.type = "Histogram"  # type: ignore[attr-defined]
        fig.var = var.name  # type: ignore[attr-defined]
        _set_window_title(fig, title, docked=docked)
        # hist_values already contain post-rotation values saved from ax.values
        var.histo(
            mask=None,
            htype=htype,
            vmin=spec.vmin,
            vmax=spec.vmax,
            colorblind=opts.colorblind,
            rotation=0.0,
            nbins=opts.nbins,
            fig=fig if docked else None,
        )
        ax = fig.axes[0]
        ax._pypolar_show_axes = opts.show_axes  # type: ignore[attr-defined]
        ax.format_coord = _HistCoordFormatter(
            ax, htype, var.unicode, var.display_style, var.unit_symbol
        )

    else:
        raise ValueError(f"Unsupported .pyfig figure type: {spec.fig_type!r}")

    # Restore exact zoomed/cropped bounds on spatial maps and refresh scale bar
    if (
        spec.fig_type in ("Composite", "Sticks", "Intensity")
        and spec.xlim is not None
        and spec.ylim is not None
        and getattr(fig, "axes", None)
    ):
        ax = fig.axes[0]
        ax.set_xlim(spec.xlim)
        ax.set_ylim(spec.ylim)
        ax.set_autoscale_on(False)
        _apply_scale_bar_from_options(ax, opts)

    fig.docked_title = title  # type: ignore[attr-defined]
    fig._pypolar_spec = spec  # type: ignore[attr-defined]
    _set_window_title(fig, title, docked=docked)
    apply_figure_theme(fig, theme_mode)
    return fig, title


def load_pyfig(
    file: Path,
    *,
    docked: bool = False,
    link_manager: Optional[Any] = None,
    theme_mode: Optional[str] = None,
) -> Any:
    """Load a saved PyPOLAR ``.pyfig`` file (v3 structured ZIP or legacy pickle)."""
    spec, legacy_fig = load_pyfig_payload(Path(file))
    if spec is not None:
        fig, _title = build_figure_from_pyfig_spec(
            spec,
            docked=docked,
            link_manager=link_manager,
            theme_mode=theme_mode,
        )
        return fig
    return legacy_fig
