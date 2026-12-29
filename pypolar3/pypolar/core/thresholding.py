"""Auto-thresholding algorithms and compact intensity histogram computation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np
from skimage.filters import threshold_li, threshold_otsu, threshold_triangle

AUTO_THRESHOLD_METHODS: Tuple[str, ...] = (
    "Otsu",
    "Triangle",
    "Li",
    "P75",
    "P85",
    "P90",
    "P95",
)

_PERCENTILE_MAP = {
    "P75": 75.0,
    "P85": 85.0,
    "P90": 90.0,
    "P95": 95.0,
}


@dataclass(frozen=True)
class IntensityHistogram:
    """Pre-computed intensity histogram ready for fast UI rendering."""

    counts: np.ndarray
    bin_edges: np.ndarray
    vmin: float
    vmax: float
    display_heights: np.ndarray
    log_scale: bool = True


def _extract_valid_values(
    intensity: np.ndarray, mask: Optional[np.ndarray] = None
) -> np.ndarray:
    arr = np.asarray(intensity, dtype=float)
    valid = np.isfinite(arr)
    if mask is not None and mask.shape == arr.shape:
        valid &= np.asarray(mask) != 0
    return arr[valid]


def compute_auto_threshold(
    intensity: np.ndarray,
    method: str = "Otsu",
    mask: Optional[np.ndarray] = None,
) -> float:
    """Compute an automatic intensity threshold for ``intensity``.

    Parameters
    ----------
    intensity:
        2D intensity image.
    method:
        One of ``'Otsu'``, ``'Triangle'``, ``'Li'``, ``'P75'``, ``'P85'``,
        ``'P90'``, ``'P95'``.
    mask:
        Optional boolean/numeric mask restricting threshold estimation to
        non-zero pixels.
    """
    vals = _extract_valid_values(intensity, mask=mask)
    if vals.size == 0:
        return 0.0
    vmin, vmax = float(np.amin(vals)), float(np.amax(vals))
    if vmax <= vmin:
        return vmin

    if method == "Otsu":
        return float(threshold_otsu(vals))
    if method == "Triangle":
        return float(threshold_triangle(vals))
    if method == "Li":
        return float(threshold_li(vals))
    if method in _PERCENTILE_MAP:
        return float(np.percentile(vals, _PERCENTILE_MAP[method]))
    raise ValueError(
        f"Unsupported auto-threshold method {method!r}. "
        f"Expected one of {AUTO_THRESHOLD_METHODS}."
    )


def compute_intensity_histogram(
    intensity: np.ndarray,
    nbins: int = 128,
    *,
    log_scale: bool = True,
    mask: Optional[np.ndarray] = None,
) -> IntensityHistogram:
    """Compute a normalized intensity histogram for live threshold visualization."""
    nbins = max(1, int(nbins))
    vals = _extract_valid_values(intensity, mask=mask)
    if vals.size == 0:
        counts = np.zeros(nbins, dtype=np.int64)
        edges = np.linspace(0.0, 1.0, nbins + 1)
        return IntensityHistogram(
            counts=counts,
            bin_edges=edges,
            vmin=0.0,
            vmax=1.0,
            display_heights=np.zeros(nbins, dtype=float),
            log_scale=log_scale,
        )

    vmin, vmax = float(np.amin(vals)), float(np.amax(vals))
    hi = vmax if vmax > vmin else vmin + 1.0
    counts, edges = np.histogram(vals, bins=nbins, range=(vmin, hi))

    raw = np.log1p(counts.astype(float)) if log_scale else counts.astype(float)
    peak = float(np.amax(raw)) if raw.size else 0.0
    heights = raw / peak if peak > 0 else np.zeros_like(raw)

    return IntensityHistogram(
        counts=counts,
        bin_edges=edges,
        vmin=vmin,
        vmax=vmax,
        display_heights=heights,
        log_scale=log_scale,
    )


def compute_retained_fraction(
    intensity: np.ndarray,
    threshold: float,
    mask: Optional[np.ndarray] = None,
) -> float:
    """Return the fraction (in ``[0.0, 1.0]``) of valid pixels with ``intensity >= threshold``."""
    vals = _extract_valid_values(intensity, mask=mask)
    if vals.size == 0:
        return 0.0
    return float(np.mean(vals >= threshold))
