"""Polarimetry physics computations, ROI masks, edge orientation, and statistics."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import chain
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.interpolate import interpn
from scipy.ndimage import uniform_filter
from scipy.signal import savgol_filter

from pypolar.config import DEFAULT_CHI2_THRESHOLD
from pypolar.core.math_utils import angle_edge, circularmean, divide_ext, wrapto180
from pypolar.core.models import DataStack, Variable


@dataclass(frozen=True)
class AnalysisParams:
    """Snapshot of user-selected analysis settings decoupled from GUI widgets."""

    method: str = "1PF"
    polar_dir: str = "clockwise"
    offset_angle: float = 0.0
    dark: float = 0.0
    removed_intensity: float = 0.0
    bin_width: int = 1
    bin_height: int = 1
    stick_rotation: float = 0.0
    figure_rotation: float = 0.0
    reference_angle: float = 0.0
    ilow: float = 0.0
    calibration_name: str = ""
    polar_order: str = ""
    beads_name: str = ""
    contrast_threshold: float = 0.04
    sigma: float = 1.6


def bin_field(field: np.ndarray, bin_shape: Sequence[int]) -> np.ndarray:
    """Apply a spatial uniform filter to a 3D ``(nangle, H, W)`` stack when needed."""
    bw, bh = int(bin_shape[0]), int(bin_shape[1])
    if bw > 1 or bh > 1:
        return uniform_filter(field, size=(1, bh, bw), mode="reflect")
    return field


def _fill_polygon_mask(shape: Tuple[int, int], vertices: np.ndarray) -> np.ndarray:
    """Rasterize a 2xN polygon ``vertices`` into a boolean mask of ``shape``."""
    try:
        import cv2

        temp_mask = np.zeros(shape, dtype=np.uint8)
        verts = np.array([vertices.T], dtype=np.int32)
        cv2.fillPoly(temp_mask, verts, 1)
        return temp_mask == 1
    except ImportError:
        from skimage.draw import polygon

        mask = np.zeros(shape, dtype=bool)
        rr, cc = polygon(vertices[1], vertices[0], shape=shape)
        mask[rr, cc] = True
        return mask


def compute_roi_map(
    datastack: DataStack,
    base_mask: np.ndarray,
    default_ilow: float,
    per_roi: bool,
    *,
    override_roi_ilow: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute the 3D ROI index map and combined boolean mask for a stack.

    Returns
    -------
    roi_map:
        Integer array of shape ``(num_selected_or_1, H, W)`` masked by
        ``roi_mask`` so sub-threshold pixels cannot leak across overlapping ROIs.
    roi_mask:
        Boolean array of the same shape incorporating ``base_mask``, intensity
        thresholding, and ROI polygons.
    """
    shape = (datastack.height, datastack.width)
    selected_rois = [r for r in datastack.rois if r.get("select")]
    if not selected_rois:
        roi_map = np.ones((1, *shape), dtype=np.int32)
        ilow_vals = np.array([[[float(default_ilow)]]])
    else:
        num_rois = len(selected_rois)
        roi_map = np.zeros((num_rois, *shape), dtype=np.int32)
        ilow_vals = np.array(
            [
                float(default_ilow) if override_roi_ilow else float(roi["ILow"])
                for roi in selected_rois
            ],
            dtype=float,
        ).reshape(num_rois, 1, 1)
        for i, roi in enumerate(selected_rois):
            mask_bool = _fill_polygon_mask(shape, np.asarray(roi["vertices"]))
            idx_value = int(roi["indx"]) if per_roi else 1
            roi_map[i, mask_bool] = idx_value

    roi_mask = (base_mask != 0) & (datastack.intensity >= ilow_vals) & (roi_map > 0)
    roi_map = np.where(roi_mask, roi_map, 0)
    return roi_map, roi_mask


def get_slice_roi(
    roi_map: np.ndarray, roi_index: Optional[int] = None
) -> np.ndarray:
    """Extract a 2D boolean mask for a specific ``roi_index`` or the union of all ROIs."""
    if roi_map.ndim == 2:
        return roi_map > 0
    if roi_index is None:
        return np.sum(roi_map, axis=0) > 0
    matches = np.any(roi_map == roi_index, axis=(1, 2))
    if matches.any():
        slice_idx = int(np.argmax(matches))
        return roi_map[slice_idx] > 0
    return np.zeros(roi_map.shape[1:], dtype=bool)


def smooth_contours(
    contours: Sequence[np.ndarray], min_length: int, window_length: int
) -> List[np.ndarray]:
    """Filter contours by minimum length and smooth them with a Savitzky-Golay filter."""
    smoothed: List[np.ndarray] = []
    # Savitzky-Golay requires an odd window_length > polyorder (3), but scipy
    # also supports even windows in newer versions; keep exact behavior while
    # ensuring window_length is at least 5 and does not exceed contour length.
    for contour in contours:
        if len(contour) >= min_length:
            pts = np.asarray(contour, dtype=float).reshape((-1, 2))
            win = min(int(window_length), len(pts))
            if win % 2 == 0:
                win -= 1
            if win >= 5:
                pts = savgol_filter(
                    pts, window_length=win, polyorder=3, mode="nearest", axis=0
                )
            smoothed.append(pts)
    return smoothed


def compute_contour_orientation_map(
    contours: Sequence[np.ndarray],
    shape: Tuple[int, int],
    distance: int,
    layer_width: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Map contour tangent angles into a band of pixels around each contour.

    Parameters
    ----------
    contours:
        List of ``(N, 2)`` ``(x, y)`` contour arrays.
    shape:
        Image ``(height, width)``.
    distance:
        Offset distance (pixels) from the contour.
    layer_width:
        Width (pixels) of the analysis band on each side of the contour.
    """
    height, width = shape
    rho_ct = np.full(shape, np.nan, dtype=float)
    x_ct = np.full(shape, np.nan, dtype=float)
    y_ct = np.full(shape, np.nan, dtype=float)

    offsets = list(
        chain(
            range(-distance - layer_width, -distance + 1),
            range(distance, distance + layer_width + 1),
        )
    )
    for contour in contours:
        angle, normal = angle_edge(contour)
        for offset in offsets:
            shift_x = np.clip(
                np.rint(contour[:, 0] + offset * normal[:, 0]), 0, width - 1
            ).astype(int)
            shift_y = np.clip(
                np.rint(contour[:, 1] + offset * normal[:, 1]), 0, height - 1
            ).astype(int)
            rho_ct[shift_y, shift_x] = angle
            x_ct[shift_y, shift_x] = shift_x
            y_ct[shift_y, shift_x] = shift_y
    return rho_ct, x_ct, y_ct


def _compute_harmonic_fit(
    field: np.ndarray,
    nangle: int,
    method: str,
    polar_dir: str,
    offset_angle: float,
    chi2threshold: float,
) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], np.ndarray, np.ndarray, np.ndarray]:
    """Perform 2nd- (and for nonlinear methods 4th-) harmonic Fourier projection."""
    polardir = -1 if polar_dir == "clockwise" else 1
    alpha = polardir * np.linspace(0, 180, nangle, endpoint=False) + offset_angle
    e2 = np.exp(2j * np.deg2rad(alpha))
    a0 = np.mean(field, axis=0)
    a0 = np.where(a0 == 0, np.nan, a0)

    a2 = (2.0 / nangle) * np.einsum("ijk,i...->jk", field, e2)
    field_fit = a0 + (a2 * e2.conj()[:, np.newaxis, np.newaxis]).real
    a2 = divide_ext(a2, a0)

    a4: Optional[np.ndarray] = None
    if method in ("CARS", "SRS", "SHG", "2PF"):
        e4 = e2**2
        a4 = (2.0 / nangle) * np.einsum("ijk,i...->jk", field, e4)
        field_fit += (a4[np.newaxis] * e4.conj()[:, np.newaxis, np.newaxis]).real
        a4 = divide_ext(a4, a0)

    valid_mask = np.all((field_fit > 0) & np.isfinite(field_fit), axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        chi2 = np.mean((field - field_fit) ** 2 / field_fit, axis=0)
    fit_mask = valid_mask & (chi2 <= chi2threshold) & (chi2 > 0)
    return a0, a2, a4, field_fit, chi2, fit_mask


def compute_fields(
    field: np.ndarray,
    datastack: DataStack,
    mask: np.ndarray,
    method: str = "1PF",
    polar_dir: str = "clockwise",
    offset_angle: float = 0.0,
    calibration: Any = None,
    edge_contours: Optional[np.ndarray] = None,
    reference_angle: float = 0.0,
    rotation: float = 0.0,
    for_calib: bool = False,
    chi2threshold: float = DEFAULT_CHI2_THRESHOLD,
) -> DataStack:
    """Compute polarimetry observable maps (Rho, Psi, Eta, S2, S4, S_SHG) in-place.

    Parameters
    ----------
    field:
        Pre-processed 3D stack of shape ``(nangle, H, W)``.
    datastack:
        Target :class:`DataStack` populated with computed variables and maps.
    mask:
        Initial 2D boolean mask selecting pixels to analyze.
    method:
        Polarimetry modality (``'1PF'``, ``'CARS'``, ``'SRS'``, ``'SHG'``,
        ``'2PF'``, ``'4POLAR 2D'``, ``'4POLAR 3D'``).
    polar_dir:
        Incident polarization rotation direction (``'clockwise'`` or ``'counterclockwise'``).
    offset_angle:
        Angular offset in degrees.
    calibration:
        :class:`~pypolar.core.calibration.Calibration` instance (required for 1PF / 4POLAR).
    edge_contours:
        Optional 2D map of contour tangent angles for relative orientation analysis.
    reference_angle:
        Optional reference angle (degrees) for ``Rho_angle``.
    rotation:
        Stick rotation angle (degrees).
    for_calib:
        If ``True``, return early after populating primary variables and ``intmap``.
    chi2threshold:
        Maximum acceptable reduced chi-squared value for harmonic fits.
    """
    mask = np.asarray(mask, dtype=bool).copy()
    field = np.asarray(field, dtype=float).copy()

    field_fit: Optional[np.ndarray] = None
    chi2: Optional[np.ndarray] = None
    a2: Optional[np.ndarray] = None
    a4: Optional[np.ndarray] = None

    if method in ("1PF", "CARS", "SRS", "SHG", "2PF"):
        min_angles = 3 if method == "1PF" else 5
        if datastack.nangle < min_angles or field.shape[0] < min_angles:
            raise ValueError(
                f"{method} harmonic analysis requires at least {min_angles} polarization "
                f"angles, got {field.shape[0]}."
            )
        if method == "1PF" and (
            calibration is None
            or getattr(calibration, "RhoPsi", None) is None
            or getattr(calibration, "xy", None) is None
        ):
            raise ValueError("1PF analysis requires a valid disk-cone Calibration.")
        a0, a2, a4, field_fit, chi2, fit_mask = _compute_harmonic_fit(
            field,
            datastack.nangle,
            method,
            polar_dir,
            offset_angle,
            chi2threshold,
        )
        mask &= fit_mask
    elif method.startswith("4POLAR"):
        if calibration is None or getattr(calibration, "invKmat", None) is None:
            raise ValueError(
                f"{method} analysis requires a valid 4POLAR Calibration matrix."
            )
        if field.ndim != 3 or field.shape[0] != 4:
            raise ValueError(
                f"{method} analysis requires a 4-channel registered stack, got shape {field.shape}."
            )
        is_3d = "3D" in method
        mat = np.einsum("ij,j...->i...", calibration.invKmat, field)
        s = mat[0] + mat[1] + (mat[2] if is_3d else 0.0)
        s_safe = np.where(s == 0, np.nan, s)
        pxy = (mat[0] - mat[1]) / s_safe
        puv = (2.0 * mat[3 if is_3d else 2]) / s_safe
        if is_3d:
            pzz = mat[2] / s_safe
            lam = (1.0 - (pzz + np.sqrt(puv**2 + pxy**2))) / 2.0
        else:
            pzz = None
            p2d = np.sqrt(puv**2 + pxy**2)
            lam = (1.0 - p2d) / (3.0 - p2d)
        a0 = np.mean(field, axis=0)
        a0 = np.where(a0 == 0, np.nan, a0)
    else:
        raise ValueError(f"Unsupported polarimetry method: {method!r}")

    rho_ = Variable("Rho", datastack=datastack)

    if method == "1PF":
        assert a2 is not None
        coords = a2[mask].view(float).reshape(-1, 2)
        if coords.size > 0:
            rho, psi = interpn(
                calibration.xy,
                calibration.RhoPsi,
                coords,
                bounds_error=False,
                fill_value=np.nan,
            ).T
            ixgrid = mask.nonzero()
            rho_.values[ixgrid] = rho
            finite_rho = np.isfinite(rho_.values)
            rho_.values[finite_rho] = (rho_.values[finite_rho] + rotation) % 180.0
            psi_ = Variable("Psi", datastack=datastack)
            psi_.values[ixgrid] = psi
        else:
            psi_ = Variable("Psi", datastack=datastack)
        mask &= np.isfinite(rho_.values) & np.isfinite(psi_.values)
        datastack.vars = [rho_, psi_]

    elif method in ("CARS", "SRS", "SHG", "2PF"):
        assert a2 is not None and a4 is not None
        a2_m, a4_m = a2[mask], a4[mask]
        rho_.values[mask] = (np.rad2deg(np.angle(a2_m)) / 2.0 + rotation) % 180.0
        s2_ = Variable("S2", datastack=datastack)
        s2_.values[mask] = 1.5 * np.abs(a2_m)
        s4_ = Variable("S4", datastack=datastack)
        s4_.values[mask] = (
            6.0
            * np.abs(a4_m)
            * np.cos(np.angle(a4_m) - 2.0 * np.angle(a2_m))
        )
        datastack.vars = [rho_, s2_, s4_]
        if method == "SHG":
            s_shg_ = Variable("S_SHG", datastack=datastack)
            abs_a2_m, abs_a4_m = np.abs(a2_m), np.abs(a4_m)
            denom = abs_a4_m + abs_a2_m
            s_shg_.values[mask] = (
                -0.5 * divide_ext(abs_a4_m - abs_a2_m, denom) - 0.65
            )
            datastack.vars.append(s_shg_)

    elif method.startswith("4POLAR"):
        is_3d = "3D" in method
        mask &= (lam < 1.0 / 3.0) & (lam > 0.0)
        if is_3d:
            assert pzz is not None
            mask &= pzz > lam
        rho_.values[mask] = (
            0.5 * np.rad2deg(np.arctan2(puv[mask], pxy[mask])) + rotation
        ) % 180.0
        psi_ = Variable("Psi", datastack=datastack)
        psi_.values[mask] = 2.0 * np.rad2deg(
            np.arccos((-1.0 + np.sqrt(9.0 - 24.0 * lam[mask])) / 2.0)
        )
        datastack.vars = [rho_, psi_]
        if is_3d:
            assert pzz is not None
            eta_ = Variable("Eta", datastack=datastack)
            eta_.values[mask] = np.rad2deg(
                np.arccos(
                    np.sqrt(
                        np.clip(
                            (pzz[mask] - lam[mask]) / (1.0 - 3.0 * lam[mask]),
                            0.0,
                            1.0,
                        )
                    )
                )
            )
            datastack.vars.append(eta_)

    a0[~mask] = np.nan
    datastack.intmap = a0
    if for_calib:
        return datastack

    yy, xx = np.indices(a0.shape, dtype=float)
    xx[~mask], yy[~mask] = np.nan, np.nan
    datastack.xmap, datastack.ymap = xx, yy

    if edge_contours is not None:
        rho_ct = Variable("Rho_contour", datastack=datastack)
        ct_filter = np.isfinite(rho_.values) & np.isfinite(edge_contours)
        rho_ct.values[ct_filter] = (
            rho_.values[ct_filter] - edge_contours[ct_filter]
        ) % 180.0
        if datastack.xct.shape != a0.shape:
            datastack.xct = xx.copy()
        if datastack.yct.shape != a0.shape:
            datastack.yct = yy.copy()
        datastack.xct[~ct_filter] = np.nan
        datastack.yct[~ct_filter] = np.nan
        base_vars = list(datastack.vars[1:])
        datastack.vars.append(rho_ct)
        for var in base_vars:
            var_ct = Variable(f"{var.name}_contour", datastack=datastack)
            var_ct.values[ct_filter] = var.values[ct_filter]
            datastack.vars.append(var_ct)

    if reference_angle:
        rho_a = Variable("Rho_angle", datastack=datastack)
        rho_a.values = (rho_.values - reference_angle) % 180.0
        datastack.vars.append(rho_a)

    if not method.startswith("4POLAR"):
        assert field_fit is not None and chi2 is not None
        field[:, ~mask] = np.nan
        field_fit[:, ~mask] = np.nan
        chi2[~mask] = np.nan
        datastack.field = field
        datastack.field_fit = field_fit
        datastack.chi2 = chi2

    return datastack


def format_excel_results(data: Sequence[Any]) -> List[Any]:
    """Format floating-point entries to 3 decimal places for CSV/Excel output."""
    return [
        f"{item:.3f}" if isinstance(item, (float, np.floating)) else item
        for item in data
    ]


def compute_statistics_row(
    datastack: DataStack,
    roi_map: np.ndarray,
    params: AnalysisParams,
    roi: Optional[Dict[str, Any]] = None,
    simplify: bool = False,
) -> Tuple[List[Any], List[str]]:
    """Build a summary statistics row and corresponding dynamic header columns."""
    mask = get_slice_roi(roi_map, roi["indx"] if roi else None)
    ilow = float(roi["ILow"]) if roi else float(params.ilow)
    rho = datastack.vars[0].values
    valid_rho = mask & np.isfinite(rho)
    data_vals = np.mod(2 * (rho[valid_rho] + params.figure_rotation), 360) / 2
    n_pixels = int(data_vals.size)
    meandata = circularmean(data_vals)
    deltarho = (
        wrapto180(2 * (data_vals - meandata)) / 2
        if n_pixels > 0
        else np.array([], dtype=float)
    )
    std_deltarho = float(np.std(deltarho)) if n_pixels > 0 else float("nan")
    mean_deltarho = float(np.mean(deltarho)) if n_pixels > 0 else float("nan")

    title: List[str] = []
    if roi:
        results: List[Any] = (
            [datastack.stem, roi["indx"], meandata, std_deltarho]
            if simplify
            else [
                datastack.stem,
                roi["indx"],
                roi["label 1"],
                roi["label 2"],
                roi["label 3"],
                meandata,
                std_deltarho,
                mean_deltarho,
            ]
        )
    else:
        results = (
            [datastack.stem, 1, meandata, std_deltarho]
            if simplify
            else [
                datastack.stem,
                "all",
                "",
                "",
                "",
                meandata,
                std_deltarho,
                mean_deltarho,
            ]
        )

    for var in datastack.vars[1:]:
        if var.name not in ("Rho_contour", "Rho_angle"):
            vals = var.values[valid_rho & np.isfinite(var.values)]
            mean_v = float(np.mean(vals)) if vals.size else float("nan")
            std_v = float(np.std(vals)) if vals.size else float("nan")
            title += [f"Mean{var.name}", f"Std{var.name}"]
            results += [mean_v, std_v]
        else:
            if var.name == "Rho_contour":
                title += [
                    "MeanRho_c_180",
                    "StdRho_c_180",
                    "MeanDeltaRho_c_180",
                    "MeanRho_c_90",
                    "StdRho_c_90",
                    "MeanDeltaRho_c_90",
                ]
                rho_180 = var.values
            else:
                title += [
                    "MeanRho_a_180",
                    "StdRho_a_180",
                    "MeanDeltaRho_a_180",
                    "MeanRho_a_90",
                    "StdRho_a_90",
                    "MeanDeltaRho_a_90",
                ]
                rho_180 = var.values

            rho_90 = rho_180.copy()
            rho_90[rho_90 >= 90] = 180 - rho_90[rho_90 >= 90]

            for arr in (rho_180, rho_90):
                vals = arr[valid_rho & np.isfinite(arr)]
                m_val = circularmean(vals)
                d_val = (
                    wrapto180(2 * (vals - m_val)) / 2
                    if vals.size
                    else np.array([], dtype=float)
                )
                results += [
                    m_val,
                    float(np.std(d_val)) if vals.size else float("nan"),
                    float(np.mean(d_val)) if vals.size else float("nan"),
                ]

    int_vals = datastack.intmap[valid_rho]
    mean_int = float(np.mean(int_vals)) if int_vals.size else float("nan")
    std_int = float(np.std(int_vals)) if int_vals.size else float("nan")
    if simplify:
        title += ["MeanInt", "StdInt", "ILow", "N"]
        results += [mean_int, std_int, ilow, n_pixels]
    else:
        title += ["MeanInt", "StdInt", "TotalInt", "ILow", "N"]
        results += [mean_int, std_int, mean_int * datastack.nangle, ilow, n_pixels]

    if params.method in ("1PF", "4POLAR 2D", "4POLAR 3D"):
        title += ["Calibration"]
        results += [params.calibration_name]

    if params.method.startswith("4POLAR"):
        title += ["4POLAR angles", "beads", "contrastThreshold", "sigma"]
        results += [
            params.polar_order,
            params.beads_name,
            params.contrast_threshold,
            params.sigma,
        ]

    if simplify:
        title += ["dark", "offset", "polarization", "bin width", "bin height"]
        results += [
            params.dark,
            params.offset_angle,
            params.polar_dir,
            params.bin_width,
            params.bin_height,
        ]
    else:
        title += [
            "dark",
            "offset",
            "polarization",
            "bin width",
            "bin height",
            "reference angle",
        ]
        results += [
            params.dark,
            params.offset_angle,
            params.polar_dir,
            params.bin_width,
            params.bin_height,
            params.reference_angle,
        ]

    return format_excel_results(results), title


SUMMARY_BASE_HEADERS: Tuple[str, ...] = (
    "File",
    "ROI",
    "label 1",
    "label 2",
    "label 3",
    "MeanRho",
    "StdRho",
    "MeanDeltaRho",
)


def build_summary_rows(
    datastack: DataStack,
    roi_map: np.ndarray,
    params: AnalysisParams,
    *,
    per_roi: bool = False,
) -> Tuple[List[str], List[List[Any]]]:
    """Compute summary statistics ``(headers, rows)`` for in-app display or CSV export."""
    selected_rois = [r for r in datastack.rois if r.get("select", True)]
    use_per_roi = bool(per_roi and selected_rois)
    rows: List[List[Any]] = []
    extra_headers: List[str] = []

    if use_per_roi:
        for roi in selected_rois:
            row, extra_headers = compute_statistics_row(
                datastack, roi_map, params, roi=roi, simplify=False
            )
            rows.append(row)
    else:
        row, extra_headers = compute_statistics_row(
            datastack, roi_map, params, roi=None, simplify=False
        )
        rows.append(row)

    headers = list(SUMMARY_BASE_HEADERS) + list(extra_headers)
    return headers, rows


def format_summary_tsv(
    headers: Sequence[str], rows: Sequence[Sequence[Any]]
) -> str:
    """Format summary table headers and rows as tab-separated text for clipboard paste."""
    lines = ["\t".join(str(h) for h in headers)]
    for row in rows:
        lines.append("\t".join("" if v is None else str(v) for v in row))
    return "\n".join(lines)
