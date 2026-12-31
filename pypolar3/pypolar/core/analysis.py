"""Polarimetry physics computations, ROI masks, edge orientation, and statistics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.interpolate import interpn
from scipy.ndimage import distance_transform_edt, gaussian_filter, uniform_filter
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
    bin_filter: str = "box"
    poisson_irls: bool = False
    gain: float = 1.0


def bin_field(
    field: np.ndarray,
    bin_shape: Sequence[int],
    *,
    filter_mode: str = "box",
) -> np.ndarray:
    """Apply a spatial boxcar or isotropic Gaussian filter to a 3D ``(nangle, H, W)`` stack."""
    bw, bh = int(bin_shape[0]), int(bin_shape[1])
    if bw <= 1 and bh <= 1:
        return field
    if str(filter_mode).strip().lower() == "gaussian":
        sigma_y = max(0.0, 0.5 * (bh - 1))
        sigma_x = max(0.0, 0.5 * (bw - 1))
        return gaussian_filter(field, sigma=(0.0, sigma_y, sigma_x), mode="reflect")
    return uniform_filter(field, size=(1, bh, bw), mode="reflect")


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


def _polygon_area_and_perimeter(pts: np.ndarray) -> Tuple[float, float]:
    """Return ``(area, perimeter)`` of a closed polyline ``pts`` of shape ``(N, 2)``."""
    x, y = pts[:, 0], pts[:, 1]
    area = 0.5 * float(abs(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))
    diffs = np.roll(pts, -1, axis=0) - pts
    perim = float(np.sum(np.linalg.norm(diffs, axis=1)))
    return area, perim


def _unfold_open_contour(pts: np.ndarray, *, is_canny: bool = False) -> np.ndarray:
    """Unfold an open 1-px curve that ``cv2.findContours`` traced forward and back.

    Handles both axis-aligned 1-px curves (where pixels are revisited identically,
    ``n_unique ~ 0.5 * N``) and 8-connected diagonal/staircase Canny edges (where
    forward and return passes trace adjacent pixels 1 px apart so ``n_unique ~ N``
    but enclosed area per unit perimeter is tiny and both halves hug within 2.5 px).
    """
    from scipy.spatial import cKDTree

    n = len(pts)
    if n < 6:
        return pts

    rounded = np.rint(pts).astype(np.int64)
    n_unique = len(np.unique(rounded, axis=0))
    revisited = n_unique < 0.72 * n

    area, perim = _polygon_area_and_perimeter(pts)
    thin_ratio = (area / perim) if perim > 1e-6 else 0.0
    max_thin = 1.6 if is_canny else 1.0
    is_thin_loop = thin_ratio < max_thin

    if not (revisited or is_thin_loop):
        return pts

    # Detect true 180-degree turnaround tips via scale-invariant chord/path ratio
    # over a +/-k window: smooth interior curves have ratio ~0.9-1.0 (90 deg corner
    # ~0.71), whereas sharp 1-px tips (~0.0) and 2-px blunt diagonal caps (~0.3)
    # both fall cleanly below 0.50.
    step_k = min(4, max(2, n // 6))
    seg_lens = np.linalg.norm(np.roll(pts, -1, axis=0) - pts, axis=1)
    # Rolling sum of 2*step_k consecutive segment lengths centered at each vertex
    path_2k = np.zeros(n, dtype=float)
    for offset in range(-step_k, step_k):
        path_2k += np.roll(seg_lens, -offset)
    dk = np.linalg.norm(
        np.roll(pts, -step_k, axis=0) - np.roll(pts, step_k, axis=0), axis=1
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        turn_score = np.where(path_2k > 1e-6, dk / path_2k, 1.0)
    tip_thresh = 0.52 if is_canny else 0.45
    cand_tips = np.flatnonzero(turn_score <= tip_thresh)

    # Keep local minima among adjacent candidate tip indices so each physical tip
    # contributes a single index.
    tips: List[int] = []
    if len(cand_tips) > 0:
        for idx in cand_tips:
            prev_s = turn_score[(idx - 1) % n]
            next_s = turn_score[(idx + 1) % n]
            if turn_score[idx] <= prev_s + 1e-9 and turn_score[idx] <= next_s + 1e-9:
                tips.append(int(idx))
        if len(tips) < 2:
            tips = [int(i) for i in cand_tips]

    arc1: Optional[np.ndarray] = None
    arc2: Optional[np.ndarray] = None
    if len(tips) >= 2:
        best_pair: Optional[Tuple[int, int]] = None
        best_score = float("inf")
        half = 0.5 * n
        for i in range(len(tips)):
            for j in range(i + 1, len(tips)):
                a, b = tips[i], tips[j]
                arc_len = b - a
                if arc_len < 3 or (n - arc_len) < 3:
                    continue
                if float(np.linalg.norm(pts[a] - pts[b])) < 2.0:
                    continue
                score = abs(arc_len - half)
                if score < best_score:
                    best_score = score
                    best_pair = (a, b)
        if best_pair is not None:
            t1, t2 = best_pair
            arc1 = pts[t1 : t2 + 1]
            arc2 = np.vstack((pts[t2:], pts[: t1 + 1]))

    if arc1 is None or arc2 is None:
        if not revisited:
            return pts
        center = np.mean(pts, axis=0)
        start_idx = int(np.argmax(np.linalg.norm(pts - center, axis=1)))
        rolled = np.roll(pts, -start_idx, axis=0)
        arc1 = rolled[: (n // 2) + 1]
        arc2 = rolled[(n // 2) :]

    # For non-revisited thin loops (diagonal staircases), confirm the two arcs
    # actually trace opposite sides of the same 1-2 px edge before unfolding.
    if not revisited:
        if len(arc1) < 3 or len(arc2) < 3:
            return pts
        dists, _ = cKDTree(arc2).query(arc1, k=1)
        if float(np.median(dists)) > 3.0:
            return pts

    return arc1 if len(arc1) >= len(arc2) else arc2


def extract_contours_from_binary(
    binary_image: np.ndarray,
    min_length: int,
    window_length: int,
    *,
    is_canny: bool = False,
) -> List[np.ndarray]:
    """Extract deduplicated, single-pass smoothed contours from a Canny edge map or mask.

    Eliminates both OpenCV ``findContours`` duplication artifacts:
    1. Inner-wall hole contours of 1-px Canny rings: when ``is_canny=True``, all
       odd-depth contours in ``RETR_TREE`` (holes enclosed by 1-px edges) are
       dropped while keeping even-depth outer and nested contours (0, 2, 4, ...).
       For downloaded binary masks (``is_canny=False``), child contours are dropped
       only when their median distance to their parent is ``<= 2.5 px`` (removing
       hollow-outline duplicates while preserving genuine interior holes).
    2. Open 1-px curves traced forward and backward (including diagonal staircases):
       unfolded into a single-pass open polyline before length filtering and
       Savitzky-Golay smoothing.
    """
    import cv2
    from scipy.spatial import cKDTree

    raw_contours, hierarchy = cv2.findContours(
        binary_image, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE
    )
    if not raw_contours:
        return []

    pts_list = [np.asarray(c, dtype=float).reshape((-1, 2)) for c in raw_contours]
    hier = hierarchy[0] if hierarchy is not None and len(hierarchy) > 0 else None

    def _contour_depth(index: int) -> int:
        if hier is None:
            return 0
        depth = 0
        cur = int(hier[index][3])
        while cur >= 0:
            depth += 1
            cur = int(hier[cur][3])
        return depth

    cleaned: List[np.ndarray] = []
    tree_cache: Dict[int, cKDTree] = {}
    for idx, pts in enumerate(pts_list):
        if len(pts) < 3:
            continue
        if hier is not None:
            parent_idx = int(hier[idx][3])
            if is_canny:
                # In a 1-px Canny edge map, every odd-depth contour is strictly the
                # inner-wall hole of a closed Canny edge loop.
                if _contour_depth(idx) % 2 == 1:
                    continue
            elif parent_idx >= 0 and len(pts_list[parent_idx]) >= 3:
                tree = tree_cache.get(parent_idx)
                if tree is None:
                    tree = cKDTree(pts_list[parent_idx])
                    tree_cache[parent_idx] = tree
                dists, _ = tree.query(pts, k=1)
                if float(np.median(dists)) <= 2.5:
                    continue
        cleaned.append(_unfold_open_contour(pts, is_canny=is_canny))

    return smooth_contours(cleaned, min_length, window_length)


def smooth_contours(
    contours: Sequence[np.ndarray], min_length: int, window_length: int
) -> List[np.ndarray]:
    """Filter contours by minimum length and smooth them with a Savitzky-Golay filter.

    Closed contours (endpoints within 2 px) use periodic ``mode='wrap'`` to avoid
    flattening tangents at the closure point; open contours use ``mode='nearest'``.
    """
    smoothed: List[np.ndarray] = []
    for contour in contours:
        if len(contour) >= min_length:
            pts = np.asarray(contour, dtype=float).reshape((-1, 2))
            win = min(int(window_length), len(pts))
            if win % 2 == 0:
                win -= 1
            if win >= 5:
                is_closed = (
                    len(pts) >= 5
                    and float(np.linalg.norm(pts[0] - pts[-1])) <= 1.5
                )
                pts = savgol_filter(
                    pts,
                    window_length=win,
                    polyorder=3,
                    mode="wrap" if is_closed else "nearest",
                    axis=0,
                )
            smoothed.append(pts)
    return smoothed


def compute_contour_orientation_map(
    contours: Sequence[np.ndarray],
    shape: Tuple[int, int],
    distance: int,
    layer_width: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Map nearest-contour tangent angles into an exact Euclidean distance band.

    Uses ``scipy.ndimage.distance_transform_edt`` in a single ``O(H * W)`` pass
    so convex regions have zero pixel gaps and concave/intersecting contours
    assign every pixel the tangent of its exact nearest contour point.

    Parameters
    ----------
    contours:
        List of ``(N, 2)`` ``(x, y)`` contour arrays.
    shape:
        Image ``(height, width)``.
    distance:
        Inner Euclidean distance (pixels) from the contour.
    layer_width:
        Width (pixels) of the analysis band beyond ``distance``.
    """
    height, width = shape
    rho_ct = np.full(shape, np.nan, dtype=float)
    x_ct = np.full(shape, np.nan, dtype=float)
    y_ct = np.full(shape, np.nan, dtype=float)

    seed_mask = np.zeros(shape, dtype=bool)
    cos2_sum = np.zeros(shape, dtype=float)
    sin2_sum = np.zeros(shape, dtype=float)

    for contour in contours:
        pts = np.asarray(contour, dtype=float).reshape((-1, 2))
        if len(pts) < 2:
            continue
        angles, _ = angle_edge(pts)
        cx = np.clip(np.rint(pts[:, 0]), 0, width - 1).astype(int)
        cy = np.clip(np.rint(pts[:, 1]), 0, height - 1).astype(int)
        rad2 = np.deg2rad(2.0 * angles)
        np.add.at(cos2_sum, (cy, cx), np.cos(rad2))
        np.add.at(sin2_sum, (cy, cx), np.sin(rad2))
        seed_mask[cy, cx] = True

    if not np.any(seed_mask):
        return rho_ct, x_ct, y_ct

    seed_angles = np.full(shape, np.nan, dtype=float)
    seed_angles[seed_mask] = (
        0.5 * np.rad2deg(np.arctan2(sin2_sum[seed_mask], cos2_sum[seed_mask]))
    ) % 180.0

    dist_map, nearest_idx = distance_transform_edt(
        ~seed_mask, return_distances=True, return_indices=True
    )
    d_min = max(0.0, float(distance))
    d_max = max(d_min, float(distance + layer_width))
    band = (dist_map >= d_min) & (dist_map <= d_max)
    if np.any(band):
        ny_idx = nearest_idx[0][band]
        nx_idx = nearest_idx[1][band]
        rho_ct[band] = seed_angles[ny_idx, nx_idx]
        yy, xx = np.indices(shape, dtype=float)
        x_ct[band] = xx[band]
        y_ct[band] = yy[band]
    return rho_ct, x_ct, y_ct


def _refine_harmonic_poisson_irls(
    field: np.ndarray,
    field_fit: np.ndarray,
    alpha_rad: np.ndarray,
    has_fourth: bool,
    *,
    n_iters: int = 3,
) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], np.ndarray]:
    """Refine harmonic Fourier coefficients via vectorized Poisson IRLS (MLE).

    Solves weighted least squares with inverse-variance weights ``w_k = 1 / I_hat_k``
    per pixel across ``n_iters`` iterations, initialized from the closed-form OLS
    projection. Pixels where IRLS produces non-positive intensities retain their
    OLS fit cleanly.
    """
    nangle, h, w = field.shape
    cols = [
        np.ones(nangle, dtype=np.float64),
        np.cos(2.0 * alpha_rad),
        np.sin(2.0 * alpha_rad),
    ]
    if has_fourth:
        cols.extend([np.cos(4.0 * alpha_rad), np.sin(4.0 * alpha_rad)])
    X = np.column_stack(cols)  # (K, P)
    p_dim = X.shape[1]

    y_flat = field.reshape(nangle, -1)  # (K, M)
    fit_flat = field_fit.reshape(nangle, -1).copy()  # (K, M)
    active = np.all(np.isfinite(y_flat), axis=0) & (np.mean(y_flat, axis=0) > 0.0)
    if not np.any(active):
        a0 = np.mean(field, axis=0)
        a0 = np.where(a0 == 0, np.nan, a0)
        e2 = np.exp(2j * alpha_rad)
        a2 = divide_ext((2.0 / nangle) * np.einsum("ijk,i...->jk", field, e2), a0)
        a4 = (
            divide_ext((2.0 / nangle) * np.einsum("ijk,i...->jk", field, e2**2), a0)
            if has_fourth
            else None
        )
        return a0, a2, a4, field_fit

    Y = y_flat[:, active]  # (K, M_act)
    mu = np.maximum(fit_flat[:, active], 1.0)
    eye_reg = 1e-12 * np.eye(p_dim, dtype=np.float64)
    coeffs: Optional[np.ndarray] = None

    for _ in range(max(1, int(n_iters))):
        weights = 1.0 / np.maximum(mu, 1e-3)  # (K, M_act)
        # Normal equations: (X^T W X) c = X^T W y
        A = np.einsum("kp,km,kq->mpq", X, weights, X) + eye_reg
        b = np.einsum("kp,km->mp", X, weights * Y)
        try:
            cand = np.linalg.solve(A, b[..., np.newaxis])[..., 0]  # (M_act, P)
        except np.linalg.LinAlgError:
            break
        cand_mu = X @ cand.T  # (K, M_act)
        ok = np.all(np.isfinite(cand_mu) & (cand_mu > 0.0), axis=0) & (cand[:, 0] > 0.0)
        if not np.any(ok):
            break
        if coeffs is None:
            coeffs = np.full((Y.shape[1], p_dim), np.nan, dtype=np.float64)
        coeffs[ok] = cand[ok]
        mu[:, ok] = cand_mu[:, ok]

    # Build output maps, falling back to OLS wherever IRLS did not converge positively
    e2 = np.exp(2j * alpha_rad)
    a0_ols = np.mean(field, axis=0)
    a0_ols = np.where(a0_ols == 0, np.nan, a0_ols)
    a2_ols = divide_ext((2.0 / nangle) * np.einsum("ijk,i...->jk", field, e2), a0_ols)
    a4_ols = (
        divide_ext((2.0 / nangle) * np.einsum("ijk,i...->jk", field, e2**2), a0_ols)
        if has_fourth
        else None
    )

    if coeffs is None:
        return a0_ols, a2_ols, a4_ols, field_fit

    good_act = np.all(np.isfinite(coeffs), axis=1) & (coeffs[:, 0] > 0.0)
    if not np.any(good_act):
        return a0_ols, a2_ols, a4_ols, field_fit

    active_indices = np.flatnonzero(active)
    good_indices = active_indices[good_act]
    c_good = coeffs[good_act]

    a0_flat = a0_ols.reshape(-1).copy()
    a2_flat = a2_ols.reshape(-1).copy()
    a0_flat[good_indices] = c_good[:, 0]
    a2_flat[good_indices] = (c_good[:, 1] + 1j * c_good[:, 2]) / c_good[:, 0]

    a4_out: Optional[np.ndarray] = None
    if has_fourth and a4_ols is not None:
        a4_flat = a4_ols.reshape(-1).copy()
        a4_flat[good_indices] = (c_good[:, 3] + 1j * c_good[:, 4]) / c_good[:, 0]
        a4_out = a4_flat.reshape(h, w)

    fit_flat[:, good_indices] = X @ c_good.T
    return (
        a0_flat.reshape(h, w),
        a2_flat.reshape(h, w),
        a4_out,
        fit_flat.reshape(nangle, h, w),
    )


def _compute_harmonic_fit(
    field: np.ndarray,
    nangle: int,
    method: str,
    polar_dir: str,
    offset_angle: float,
    chi2threshold: float,
    *,
    poisson_irls: bool = False,
    irls_iters: int = 3,
    gain: float = 1.0,
) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], np.ndarray, np.ndarray, np.ndarray]:
    """Perform 2nd- (and for nonlinear methods 4th-) harmonic Fourier projection.

    Optionally refines coefficients with vectorized Poisson IRLS (``poisson_irls=True``)
    for shot-noise-limited low-photon stacks and scales Pearson ``chi2`` by ``gain``
    (e-/ADU).
    """
    polardir = -1 if polar_dir == "clockwise" else 1
    alpha = polardir * np.linspace(0, 180, nangle, endpoint=False) + offset_angle
    alpha_rad = np.deg2rad(alpha)
    e2 = np.exp(2j * alpha_rad)
    a0 = np.mean(field, axis=0)
    a0 = np.where(a0 == 0, np.nan, a0)

    a2 = (2.0 / nangle) * np.einsum("ijk,i...->jk", field, e2)
    field_fit = a0 + (a2 * e2.conj()[:, np.newaxis, np.newaxis]).real
    a2 = divide_ext(a2, a0)

    has_fourth = method in ("CARS", "SRS", "SHG", "2PF")
    a4: Optional[np.ndarray] = None
    if has_fourth:
        e4 = e2**2
        a4 = (2.0 / nangle) * np.einsum("ijk,i...->jk", field, e4)
        field_fit += (a4[np.newaxis] * e4.conj()[:, np.newaxis, np.newaxis]).real
        a4 = divide_ext(a4, a0)

    if poisson_irls:
        a0, a2, a4, field_fit = _refine_harmonic_poisson_irls(
            field, field_fit, alpha_rad, has_fourth, n_iters=irls_iters
        )

    eff_gain = float(gain) if np.isfinite(gain) and gain > 0.0 else 1.0
    valid_mask = np.all((field_fit > 0) & np.isfinite(field_fit), axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        chi2 = eff_gain * np.mean((field - field_fit) ** 2 / field_fit, axis=0)
    fit_mask = valid_mask & (chi2 <= chi2threshold) & (chi2 >= 0)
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
    poisson_irls: bool = False,
    gain: float = 1.0,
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
            poisson_irls=poisson_irls,
            gain=gain,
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
        with np.errstate(divide="ignore", invalid="ignore"):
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
                denom_2d = 3.0 - p2d
                lam = np.where(denom_2d == 0, np.nan, (1.0 - p2d) / denom_2d)
        a0 = np.mean(field, axis=0)
        a0 = np.where(a0 == 0, np.nan, a0)
    else:
        raise ValueError(f"Unsupported polarimetry method: {method!r}")

    rho_ = Variable("Rho", datastack=datastack)

    if method == "1PF":
        assert a2 is not None
        coords = a2[mask].view(float).reshape(-1, 2)
        if coords.size > 0:
            # Interpolate (cos 2*rho, sin 2*rho, psi) to avoid branch-cut averaging
            # artifacts across the rho = 0 / 180 deg discontinuity.
            rho_cs_psi = getattr(calibration, "RhoCosSinPsi", None)
            if rho_cs_psi is None:
                rho_grid = np.asarray(calibration.RhoPsi[..., 0], dtype=np.float64)
                psi_grid = np.asarray(calibration.RhoPsi[..., 1], dtype=np.float64)
                rad2 = np.deg2rad(2.0 * rho_grid)
                rho_cs_psi = np.stack((np.cos(rad2), np.sin(rad2), psi_grid), axis=-1)
            cos2, sin2, psi = interpn(
                calibration.xy,
                rho_cs_psi,
                coords,
                bounds_error=False,
                fill_value=np.nan,
            ).T
            with np.errstate(invalid="ignore"):
                rho = (0.5 * np.rad2deg(np.arctan2(sin2, cos2))) % 180.0
                valid_vec = (
                    np.isfinite(cos2)
                    & np.isfinite(sin2)
                    & (np.hypot(cos2, sin2) > 1e-6)
                )
            rho = np.where(valid_vec, rho, np.nan)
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
        datastack.field = field.astype(np.float32, copy=False)
        datastack.field_fit = field_fit.astype(np.float32, copy=False)
        datastack.chi2 = chi2.astype(np.float32, copy=False)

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
