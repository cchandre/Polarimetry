"""Mathematical, geometric, and image-enhancement utilities for PyPOLAR."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.linalg import norm
from scipy.optimize import linear_sum_assignment
from scipy.spatial import ConvexHull
from scipy.spatial.distance import cdist
from skimage.exposure import adjust_gamma


def format_geometry(
    dim: Sequence[int], offset_x: int = 400, offset_y: int = 300
) -> str:
    """Format a Tkinter geometry string ``'<w>x<h>+<x>+<y>'``."""
    return f"{int(dim[0])}x{int(dim[1])}+{offset_x}+{offset_y}"


def adjust(
    field: np.ndarray,
    contrast: float,
    vmin: float,
    vmax: float,
    sharpen: bool = True,
) -> np.ndarray:
    """Apply optional unsharp masking and gamma contrast adjustment to an image.

    Parameters
    ----------
    field:
        Input 2D intensity array.
    contrast:
        Gamma exponent passed to :func:`skimage.exposure.adjust_gamma`.
    vmin, vmax:
        Display intensity bounds used for normalization.
    sharpen:
        Whether to apply Gaussian unsharp masking prior to gamma adjustment.
    """
    field_f = np.asarray(field, dtype=np.float64)
    if sharpen:
        import cv2

        amount = 0.8
        blurred = cv2.GaussianBlur(field_f, (5, 5), sigmaX=1)
        sharpened = cv2.addWeighted(field_f, 1 + amount, blurred, -amount, 0)
        sharpened = np.maximum(sharpened, vmin)
    else:
        sharpened = field_f.copy()

    scale = vmax - vmin if vmax != vmin else 1.0
    normalized = np.clip((sharpened - vmin) / scale, 0.0, 1.0)
    return adjust_gamma(normalized, contrast) * scale + vmin


def angle_edge(edge: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Compute 2nd-order central tangent angles (in ``[0, 180)`` deg) and unit normals.

    Uses periodic wraparound central differences for closed contours and
    standard 2nd-order central differences (``np.gradient``) for open contours,
    avoiding the half-pixel phase shift and zeroed-endpoint artifact of forward
    differences.

    Parameters
    ----------
    edge:
        Array of shape ``(N, 2)`` containing ordered ``(x, y)`` contour coordinates.

    Returns
    -------
    angle:
        1D array of length ``N`` with tangent angles in degrees in ``[0, 180)``.
    normal:
        Array of shape ``(N, 2)`` with unit normal vectors at each contour point.
    """
    edge = np.asarray(edge, dtype=float)
    n = len(edge)
    if n == 0:
        return np.empty(0, dtype=float), np.empty((0, 2), dtype=float)
    if n == 1:
        return np.zeros(1, dtype=float), np.zeros((1, 2), dtype=float)

    is_closed = n >= 4 and float(np.linalg.norm(edge[0] - edge[-1])) <= 1.5
    if is_closed:
        if float(np.linalg.norm(edge[0] - edge[-1])) < 1e-9 and n >= 4:
            # Repeated closure vertex: compute periodic tangents on unique ring
            ring = edge[:-1]
            ring_tangent = 0.5 * (np.roll(ring, -1, axis=0) - np.roll(ring, 1, axis=0))
            tangent = np.vstack((ring_tangent, ring_tangent[0:1]))
        else:
            tangent = 0.5 * (np.roll(edge, -1, axis=0) - np.roll(edge, 1, axis=0))
    else:
        tangent = np.gradient(edge, axis=0)

    norm_t = norm(tangent, axis=1)[:, np.newaxis]
    mask = (norm_t != 0) & np.isfinite(norm_t)
    unit_tangent = np.divide(
        tangent, norm_t, out=np.zeros_like(tangent, dtype=float), where=mask
    )
    angle = (
        np.mod(2 * np.rad2deg(np.arctan2(-unit_tangent[:, 1], unit_tangent[:, 0])), 360)
        / 2
    )
    normal = np.einsum("ij,jk->ik", unit_tangent, np.array([[0, -1], [1, 0]]))
    return angle, normal


def circularmean(rho: np.ndarray) -> float:
    """Compute the axial (180-degree periodic) circular mean of angles in degrees."""
    arr = np.asarray(rho, dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return float("nan")
    mean_vec = np.mean(np.exp(2j * np.deg2rad(arr)))
    return float(np.mod(np.angle(mean_vec, deg=True), 360.0) / 2.0)


def circular_resultant_length(rho: np.ndarray) -> float:
    """Compute the axial (180-degree periodic) mean resultant length ``R_bar`` in ``[0, 1]``."""
    arr = np.asarray(rho, dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return float("nan")
    return float(np.abs(np.mean(np.exp(2j * np.deg2rad(arr)))))


def circular_std(rho: np.ndarray) -> float:
    """Compute the axial circular standard deviation (degrees): ``0.5 * sqrt(-2 ln R_bar)``."""
    r_bar = circular_resultant_length(rho)
    if not np.isfinite(r_bar):
        return float("nan")
    r_clamped = float(np.clip(r_bar, 1e-12, 1.0))
    return float(0.5 * np.rad2deg(np.sqrt(max(0.0, -2.0 * np.log(r_clamped)))))


def divide_ext(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Element-wise division replacing non-finite results (``inf``/``nan``) with ``np.nan``.

    Preserves complex dtypes (e.g. harmonic coefficients ``a2`` and ``a4``).
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        res = np.true_divide(a, b)
    if np.ndim(res) == 0:
        return np.array(np.nan if not np.isfinite(res) else res)
    res = np.array(res, copy=True)
    res[~np.isfinite(res)] = np.nan
    return res


def find_matches(
    a: np.ndarray, b: np.ndarray, tol: float = 10.0
) -> Tuple[np.ndarray, np.ndarray]:
    """Match two 2D point clouds via the Hungarian algorithm within distance ``tol``."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if a.size == 0 or b.size == 0:
        return np.empty((0, 2), dtype=float), np.empty((0, 2), dtype=float)
    cost = cdist(a, b)
    row_ind, col_ind = linear_sum_assignment(cost)
    matched_a = a[row_ind]
    matched_b = b[col_ind]
    distances = np.linalg.norm(matched_a - matched_b, axis=1)
    mask = distances <= tol
    return matched_a[mask], matched_b[mask]


def wrapto180(rho: np.ndarray) -> np.ndarray:
    """Wrap angle(s) in degrees to the interval ``[-180, 180)``."""
    return np.angle(np.exp(1j * np.deg2rad(rho)), deg=True)


def rotation_matrix_2d(angle_deg: float) -> np.ndarray:
    """Return the 2x2 image-coordinate rotation matrix for a counter-clockwise angle."""
    theta = np.deg2rad(angle_deg)
    cosd, sind = np.cos(theta), np.sin(theta)
    return np.array([[cosd, sind], [-sind, cosd]], dtype=float)


def rotate_points(
    points: np.ndarray, angle_deg: float, center: Sequence[float]
) -> np.ndarray:
    """Rotate 2D points ``(..., 2)`` around ``center`` in image coordinates."""
    pts = np.asarray(points, dtype=float)
    if angle_deg == 0:
        return pts.copy()
    ctr = np.asarray(center, dtype=float)
    rot = rotation_matrix_2d(angle_deg)
    return (pts - ctr) @ rot.T + ctr


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Convert a ``#RRGGBB`` hex color string to an ``(R, G, B)`` tuple."""
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def make_rectangle_vertices(
    p0: Sequence[float], p1: Sequence[float], angle_deg: float = 0.0
) -> np.ndarray:
    """Return a ``(2, 4)`` vertex array for a rectangle defined by ``p0`` and ``p1``, optionally rotated."""
    x0, x1 = sorted((float(p0[0]), float(p1[0])))
    y0, y1 = sorted((float(p0[1]), float(p1[1])))
    verts = np.array([[x0, x1, x1, x0], [y0, y0, y1, y1]], dtype=float)
    if angle_deg != 0.0:
        center = (0.5 * (x0 + x1), 0.5 * (y0 + y1))
        verts = rotate_points(verts.T, angle_deg, center).T
    return verts


def make_ellipse_vertices(
    p0: Sequence[float],
    p1: Sequence[float],
    num_points: int = 64,
    angle_deg: float = 0.0,
) -> np.ndarray:
    """Return a ``(2, num_points)`` vertex array for an ellipse inscribed in ``p0``–``p1``, optionally rotated."""
    x0, x1 = sorted((float(p0[0]), float(p1[0])))
    y0, y1 = sorted((float(p0[1]), float(p1[1])))
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    rx = 0.5 * (x1 - x0)
    ry = 0.5 * (y1 - y0)
    theta = np.linspace(0.0, 2.0 * np.pi, num_points, endpoint=False)
    xs = cx + rx * np.cos(theta)
    ys = cy + ry * np.sin(theta)
    verts = np.vstack((xs, ys))
    if angle_deg != 0.0:
        verts = rotate_points(verts.T, angle_deg, (cx, cy)).T
    return verts


def roi_center(vertices: np.ndarray) -> Tuple[float, float]:
    """Return the bounding-box center ``(cx, cy)`` of a ``(2, N)`` ROI vertex array."""
    arr = np.asarray(vertices, dtype=float)
    cx = 0.5 * (float(np.amin(arr[0])) + float(np.amax(arr[0])))
    cy = 0.5 * (float(np.amin(arr[1])) + float(np.amax(arr[1])))
    return cx, cy


def roi_top_right_corner(vertices: np.ndarray) -> Tuple[float, float]:
    """Return the visual top-right corner ``(x, y)`` of a ``(2, N)`` ROI in image coordinates."""
    arr = np.asarray(vertices, dtype=float)
    xs, ys = arr[0], arr[1]
    idx = int(np.argmax(xs - ys))
    return float(xs[idx]), float(ys[idx])


def rotate_roi_vertices(
    vertices: np.ndarray,
    label_pos: Sequence[float],
    delta_angle_deg: float,
    center: Optional[Sequence[float]] = None,
) -> Tuple[np.ndarray, Tuple[float, float]]:
    """Rotate ROI ``vertices`` (shape ``(2, N)``) and ``label_pos`` counter-clockwise around ``center``."""
    arr = np.asarray(vertices, dtype=float)
    lbl = np.asarray(label_pos, dtype=float)
    if delta_angle_deg == 0.0:
        return arr.copy(), (float(lbl[0]), float(lbl[1]))
    pivot = tuple(center) if center is not None else roi_center(arr)
    rot_verts = rotate_points(arr.T, delta_angle_deg, pivot).T
    rot_lbl = rotate_points(lbl, delta_angle_deg, pivot)
    return rot_verts, (float(rot_lbl[0]), float(rot_lbl[1]))


def rotate_roi(
    roi: Dict[str, Any],
    delta_angle_deg: float,
    center: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """Rotate a PyPOLAR ROI dictionary in-place by ``delta_angle_deg`` counter-clockwise."""
    if delta_angle_deg == 0.0:
        return roi
    verts, label = rotate_roi_vertices(
        roi["vertices"], roi["label"], delta_angle_deg, center=center
    )
    roi["vertices"] = verts
    roi["label"] = label
    roi["angle"] = (float(roi.get("angle", 0.0)) + float(delta_angle_deg)) % 360.0
    return roi


def translate_roi(roi: Dict[str, Any], dx: float, dy: float) -> Dict[str, Any]:
    """Translate a PyPOLAR ROI dictionary in-place by ``(dx, dy)`` pixels."""
    if dx == 0.0 and dy == 0.0:
        return roi
    verts = np.asarray(roi["vertices"], dtype=float).copy()
    verts[0] += float(dx)
    verts[1] += float(dy)
    lbl = roi["label"]
    roi["vertices"] = verts
    roi["label"] = (float(lbl[0]) + float(dx), float(lbl[1]) + float(dy))
    return roi


def scale_roi(
    roi: Dict[str, Any],
    sx: float,
    sy: float,
    *,
    centered: bool = True,
    center: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """Scale a PyPOLAR ROI dictionary in-place by ``(sx, sy)``."""
    sx_f, sy_f = float(sx), float(sy)
    if sx_f <= 0.0 or sy_f <= 0.0:
        raise ValueError("Scale factors must be positive.")
    verts = np.asarray(roi["vertices"], dtype=float).copy()
    lbl = np.asarray(roi["label"], dtype=float)
    if centered:
        cx, cy = tuple(center) if center is not None else roi_center(verts)
    else:
        cx, cy = 0.0, 0.0
    verts[0] = (verts[0] - cx) * sx_f + cx
    verts[1] = (verts[1] - cy) * sy_f + cy
    roi["vertices"] = verts
    roi["label"] = (
        float((lbl[0] - cx) * sx_f + cx),
        float((lbl[1] - cy) * sy_f + cy),
    )
    return roi


def enlarge_roi(roi: Dict[str, Any], pixels: float) -> Dict[str, Any]:
    """Expand (``pixels > 0``) or shrink (``pixels < 0``) a polygon ROI in-place."""
    delta = float(pixels)
    if delta == 0.0:
        return roi
    verts = np.asarray(roi["vertices"], dtype=float)
    if verts.shape[1] < 3:
        return roi
    pts = verts.T.copy()  # (N, 2)
    cx, cy = roi_center(verts)
    center = np.array([cx, cy], dtype=float)

    # Signed area determines polygon winding (positive = CW in image y-down coords)
    x, y = pts[:, 0], pts[:, 1]
    signed_area = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    if abs(signed_area) < 1e-9:
        return roi

    # Compute outward unit normals for each edge
    n = len(pts)
    next_pts = np.roll(pts, -1, axis=0)
    edges = next_pts - pts
    edge_len = np.linalg.norm(edges, axis=1, keepdims=True)
    valid = edge_len[:, 0] > 1e-9
    unit_edges = np.divide(
        edges, edge_len, out=np.zeros_like(edges), where=edge_len > 1e-9
    )
    # Left normal vs right normal depending on winding
    sign = 1.0 if signed_area > 0 else -1.0
    edge_normals = sign * np.column_stack((unit_edges[:, 1], -unit_edges[:, 0]))

    new_pts = np.empty_like(pts)
    for i in range(n):
        prev_idx = (i - 1) % n
        n1 = edge_normals[prev_idx] if valid[prev_idx] else np.zeros(2)
        n2 = edge_normals[i] if valid[i] else np.zeros(2)
        bisector = n1 + n2
        b_norm = float(np.linalg.norm(bisector))
        if b_norm > 1e-6:
            bisector /= b_norm
            ref_n = n2 if valid[i] else n1
            cos_half = max(0.35, float(np.dot(bisector, ref_n)))
            offset = (delta / cos_half) * bisector
        else:
            radial = pts[i] - center
            r_norm = float(np.linalg.norm(radial))
            offset = (delta * radial / r_norm) if r_norm > 1e-9 else np.zeros(2)
        new_pts[i] = pts[i] + offset

    # Prevent extreme shrinking from inverting the polygon past its center
    if delta < 0:
        dot_same = np.sum((new_pts - center) * (pts - center), axis=1)
        if np.any(dot_same <= 0) or float(np.ptp(new_pts[:, 0])) < 1.0 or float(np.ptp(new_pts[:, 1])) < 1.0:
            scale_x = max(1.0, float(np.ptp(x)) + 2.0 * delta) / max(1e-6, float(np.ptp(x)))
            scale_y = max(1.0, float(np.ptp(y)) + 2.0 * delta) / max(1e-6, float(np.ptp(y)))
            scale_f = max(0.05, min(scale_x, scale_y))
            new_pts = center + (pts - center) * scale_f

    roi["vertices"] = new_pts.T
    roi["label"] = (float(new_pts[0, 0]), float(new_pts[0, 1]))
    return roi


def fit_rectangle_roi(roi: Dict[str, Any]) -> Dict[str, Any]:
    """Replace ``roi`` vertices with its axis-aligned bounding rectangle (ImageJ Fit Rectangle)."""
    verts = np.asarray(roi["vertices"], dtype=float)
    x0, x1 = float(np.amin(verts[0])), float(np.amax(verts[0]))
    y0, y1 = float(np.amin(verts[1])), float(np.amax(verts[1]))
    rect = make_rectangle_vertices((x0, y0), (x1, y1))
    roi["vertices"] = rect
    roi["label"] = (float(rect[0, 0]), float(rect[1, 0]))
    roi["angle"] = 0.0
    roi["shape"] = "Rectangle"
    return roi


def fit_ellipse_roi(roi: Dict[str, Any], num_points: int = 64) -> Dict[str, Any]:
    """Replace ``roi`` vertices with an ellipse fitted to its geometry (ImageJ Fit Ellipse)."""
    verts = np.asarray(roi["vertices"], dtype=float)
    pts = verts.T
    if pts.shape[0] < 3:
        return roi
    cx, cy = roi_center(verts)
    centered = pts - np.array([cx, cy])
    # Principal axes via SVD / covariance
    cov = np.cov(centered.T) if pts.shape[0] >= 3 else np.eye(2)
    eigvals, eigvecs = np.linalg.eigh(cov)
    order = np.argsort(eigvals)[::-1]
    eigvecs = eigvecs[:, order]
    # Project onto principal axes to preserve exact ROI span
    proj = centered @ eigvecs
    rx = max(0.5, 0.5 * float(np.ptp(proj[:, 0])))
    ry = max(0.5, 0.5 * float(np.ptp(proj[:, 1])))
    angle_deg = float(np.rad2deg(np.arctan2(-eigvecs[1, 0], eigvecs[0, 0]))) % 180.0
    ell = make_ellipse_vertices(
        (cx - rx, cy - ry), (cx + rx, cy + ry), num_points=num_points, angle_deg=angle_deg
    )
    roi["vertices"] = ell
    roi["label"] = (float(cx), float(cy))
    roi["angle"] = angle_deg
    roi["shape"] = "Ellipse"
    return roi


def convex_hull_roi(roi: Dict[str, Any]) -> Dict[str, Any]:
    """Replace ``roi`` vertices with their convex hull (ImageJ Convex Hull)."""
    verts = np.asarray(roi["vertices"], dtype=float)
    pts = verts.T
    if pts.shape[0] < 3:
        return roi
    try:
        hull = ConvexHull(pts)
    except Exception:
        return roi
    hull_pts = pts[hull.vertices]
    roi["vertices"] = hull_pts.T.copy()
    roi["label"] = (float(hull_pts[0, 0]), float(hull_pts[0, 1]))
    roi["shape"] = "Polygon"
    return roi


def make_specified_roi_vertices(
    width: float,
    height: float,
    x: float,
    y: float,
    *,
    shape: str = "Rectangle",
    centered: bool = False,
    angle_deg: float = 0.0,
) -> Tuple[np.ndarray, Tuple[float, float]]:
    """Build ``(vertices, label_pos)`` for an ImageJ-style ``Specify...`` ROI."""
    w = max(1.0, float(width))
    h = max(1.0, float(height))
    if centered:
        p0 = (float(x) - 0.5 * w, float(y) - 0.5 * h)
        p1 = (float(x) + 0.5 * w, float(y) + 0.5 * h)
    else:
        p0 = (float(x), float(y))
        p1 = (float(x) + w, float(y) + h)
    if shape.lower().startswith(("ellip", "oval")):
        verts = make_ellipse_vertices(p0, p1, angle_deg=angle_deg)
        label = (0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1]))
    else:
        verts = make_rectangle_vertices(p0, p1, angle_deg=angle_deg)
        label = (float(verts[0, 0]), float(verts[1, 0]))
    return verts, label


def duplicate_roi(
    roi: Dict[str, Any],
    new_indx: int,
    offset: Tuple[float, float] = (10.0, 10.0),
) -> Dict[str, Any]:
    """Create a deep copy of ``roi`` with ``indx = new_indx`` and optional pixel offset."""
    cloned: Dict[str, Any] = {
        k: (np.array(v, copy=True) if isinstance(v, np.ndarray) else v)
        for k, v in roi.items()
    }
    cloned["indx"] = int(new_indx)
    cloned["select"] = True
    if offset != (0.0, 0.0):
        translate_roi(cloned, offset[0], offset[1])
    return cloned


def point_in_polygon(
    point: Sequence[float], vertices: np.ndarray
) -> bool:
    """Return ``True`` if 2D ``point`` lies inside the closed polygon ``vertices`` (shape ``(2, N)``)."""
    px, py = float(point[0]), float(point[1])
    arr = np.asarray(vertices, dtype=float)
    xs, ys = arr[0], arr[1]
    n = xs.size
    if n < 3:
        return False
    x2 = np.roll(xs, -1)
    y2 = np.roll(ys, -1)
    cond = (ys > py) != (y2 > py)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_intersect = xs + (py - ys) * (x2 - xs) / (y2 - ys)
    crossings = cond & (px < x_intersect)
    return bool(np.sum(crossings) % 2 == 1)


def find_roi_at_point(
    rois: Sequence[Dict[str, Any]], point: Sequence[float]
) -> Optional[int]:
    """Return the list index of the selected ROI containing ``point`` (closest center on overlap)."""
    px, py = float(point[0]), float(point[1])
    best_idx: Optional[int] = None
    best_dist = float("inf")
    for idx, roi in enumerate(rois):
        if not roi.get("select", True):
            continue
        verts = np.asarray(roi["vertices"], dtype=float)
        if point_in_polygon((px, py), verts):
            cx, cy = roi_center(verts)
            dist = float(np.hypot(px - cx, py - cy))
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
    return best_idx


def find_roi_center_at_point(
    rois: Sequence[Dict[str, Any]],
    point: Sequence[float],
    radius: float = 8.0,
) -> Optional[int]:
    """Return the list index of the selected ROI whose center lies within ``radius`` of ``point``."""
    px, py = float(point[0]), float(point[1])
    max_r = max(0.0, float(radius))
    best_idx: Optional[int] = None
    best_dist = max_r
    for idx, roi in enumerate(rois):
        if not roi.get("select", True):
            continue
        verts = np.asarray(roi["vertices"], dtype=float)
        if verts.size < 2:
            continue
        cx, cy = roi_center(verts)
        dist = float(np.hypot(px - cx, py - cy))
        if dist <= best_dist:
            best_dist = dist
            best_idx = idx
    return best_idx


def find_roi_handle_at_point(
    rois: Sequence[Dict[str, Any]],
    point: Sequence[float],
    radius: float = 8.0,
) -> Optional[Tuple[int, str]]:
    """Return ``(roi_idx, handle_kind)`` for the closest center or top-right corner within ``radius``.

    ``handle_kind`` is either ``"center"`` (move) or ``"rotate"`` (top-right corner).
    """
    px, py = float(point[0]), float(point[1])
    max_r = max(0.0, float(radius))
    best: Optional[Tuple[int, str]] = None
    best_dist = max_r
    for idx, roi in enumerate(rois):
        if not roi.get("select", True):
            continue
        verts = np.asarray(roi["vertices"], dtype=float)
        if verts.size < 2:
            continue
        cx, cy = roi_center(verts)
        d_center = float(np.hypot(px - cx, py - cy))
        if d_center <= best_dist:
            best_dist = d_center
            best = (idx, "center")
        tx, ty = roi_top_right_corner(verts)
        d_corner = float(np.hypot(px - tx, py - ty))
        if d_corner < best_dist or (d_corner <= best_dist and best is None):
            best_dist = d_corner
            best = (idx, "rotate")
    return best


def infer_roi_shape(roi: Dict[str, Any]) -> str:
    """Infer whether ``roi`` is a ``'Rectangle'``, ``'Ellipse'``, or ``'Polygon'``."""
    verts = np.asarray(roi["vertices"], dtype=float)
    n = verts.shape[1] if verts.ndim == 2 else 0
    declared = str(roi.get("shape", ""))
    if declared == "Rectangle" and n == 4:
        return "Rectangle"
    if declared == "Ellipse" and n >= 12:
        return "Ellipse"
    if declared == "Polygon":
        return "Polygon"

    if n == 4:
        pts = verts.T
        edges = np.roll(pts, -1, axis=0) - pts
        lens = np.linalg.norm(edges, axis=1)
        if np.all(lens > 1e-6):
            unit = edges / lens[:, np.newaxis]
            dots = np.abs(np.sum(unit * np.roll(unit, -1, axis=0), axis=1))
            if float(np.amax(dots)) < 0.02:
                return "Rectangle"

    if n >= 16:
        cx, cy = roi_center(verts)
        pts = verts.T - np.array([cx, cy], dtype=float)
        cov = np.cov(pts.T)
        eigvals, eigvecs = np.linalg.eigh(cov)
        if float(np.amin(eigvals)) > 1e-6:
            proj = pts @ eigvecs
            rx = 0.5 * float(np.ptp(proj[:, 0]))
            ry = 0.5 * float(np.ptp(proj[:, 1]))
            if rx > 1e-6 and ry > 1e-6:
                r2 = (proj[:, 0] / rx) ** 2 + (proj[:, 1] / ry) ** 2
                if float(np.amax(np.abs(r2 - 1.0))) < 0.03:
                    return "Ellipse"

    return "Polygon"


def roi_oriented_box(
    roi: Dict[str, Any],
) -> Tuple[Tuple[float, float], float, float, float]:
    """Return ``((cx, cy), width, height, angle_deg)`` for a rectangle or ellipse ROI."""
    verts = np.asarray(roi["vertices"], dtype=float)
    n = verts.shape[1]
    if n == 4:
        pts = verts.T
        cx = float(np.mean(pts[:, 0]))
        cy = float(np.mean(pts[:, 1]))
        e_w = pts[1] - pts[0]
        e_h = pts[3] - pts[0]
        # Ensure right-handed image basis (e_w x e_h > 0)
        if float(e_w[0] * e_h[1] - e_w[1] * e_h[0]) < 0:
            e_w, e_h = e_h, e_w
        w = max(1.0, float(np.linalg.norm(e_w)))
        h = max(1.0, float(np.linalg.norm(e_h)))
        angle_deg = float(np.rad2deg(np.arctan2(-e_w[1], e_w[0]))) % 360.0
        return (cx, cy), w, h, angle_deg

    cx, cy = roi_center(verts)
    if "angle" in roi:
        angle_deg = float(roi["angle"]) % 360.0
    else:
        pts = verts.T - np.array([cx, cy], dtype=float)
        cov = np.cov(pts.T)
        eigvals, eigvecs = np.linalg.eigh(cov)
        major = eigvecs[:, int(np.argmax(eigvals))]
        angle_deg = float(np.rad2deg(np.arctan2(-major[1], major[0]))) % 180.0
    unrot = rotate_points(verts.T, -angle_deg, (cx, cy))
    w = max(1.0, float(np.ptp(unrot[:, 0])))
    h = max(1.0, float(np.ptp(unrot[:, 1])))
    return (cx, cy), w, h, angle_deg


def roi_interactive_handles(roi: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return interactive handles (center, rotate, plus resize or vertex handles) for ``roi``."""
    verts = np.asarray(roi["vertices"], dtype=float)
    if verts.ndim != 2 or verts.shape[1] < 2:
        return []
    cx, cy = roi_center(verts)
    tx, ty = roi_top_right_corner(verts)
    shape = infer_roi_shape(roi)

    handles: List[Dict[str, Any]] = [
        {"kind": "center", "pos": (cx, cy), "shape": shape},
        {"kind": "rotate", "pos": (tx, ty), "shape": shape},
    ]

    if shape in ("Rectangle", "Ellipse"):
        (bcx, bcy), w, h, ang = roi_oriented_box(roi)
        half_w, half_h = 0.5 * w, 0.5 * h
        local_specs = (
            (-1, -1),
            (0, -1),
            (1, -1),
            (1, 0),
            (1, 1),
            (0, 1),
            (-1, 1),
            (-1, 0),
        )
        world_pts = []
        for sx, sy in local_specs:
            offset = rotate_points(
                np.array([sx * half_w, sy * half_h], dtype=float), ang, (0.0, 0.0)
            )
            world_pts.append((bcx + float(offset[0]), bcy + float(offset[1])))

        # Find which corner corresponds to the visual top-right rotate handle so we don't overlap it
        corner_indices = (0, 2, 4, 6)
        rotate_corner_i = min(
            corner_indices,
            key=lambda i: float(np.hypot(world_pts[i][0] - tx, world_pts[i][1] - ty)),
        )
        for i, ((sx, sy), pos) in enumerate(zip(local_specs, world_pts)):
            if i == rotate_corner_i:
                continue
            handles.append(
                {
                    "kind": "resize",
                    "pos": pos,
                    "local": (sx, sy),
                    "shape": shape,
                    "angle": ang,
                }
            )
    else:
        tr_idx = int(np.argmax(verts[0] - verts[1]))
        for v_idx in range(verts.shape[1]):
            if v_idx == tr_idx:
                continue
            handles.append(
                {
                    "kind": "vertex",
                    "pos": (float(verts[0, v_idx]), float(verts[1, v_idx])),
                    "vertex_idx": v_idx,
                    "shape": shape,
                }
            )

    return handles


def find_roi_interactive_handle(
    rois: Sequence[Dict[str, Any]],
    point: Sequence[float],
    radius: float = 8.0,
) -> Optional[Dict[str, Any]]:
    """Return the closest interactive handle dict (with ``roi_idx``) within ``radius`` of ``point``."""
    px, py = float(point[0]), float(point[1])
    max_r = max(0.0, float(radius))
    best: Optional[Dict[str, Any]] = None
    best_dist = max_r
    for idx, roi in enumerate(rois):
        if not roi.get("select", True):
            continue
        for handle in roi_interactive_handles(roi):
            hx, hy = handle["pos"]
            dist = float(np.hypot(px - hx, py - hy))
            if dist < best_dist or (dist <= best_dist and best is None):
                best_dist = dist
                best = dict(handle, roi_idx=idx)
    return best


def resize_box_roi_vertices(
    roi: Dict[str, Any],
    local_handle: Tuple[int, int],
    target_xy: Sequence[float],
    *,
    keep_aspect: bool = False,
    min_size: float = 2.0,
) -> Tuple[np.ndarray, Tuple[float, float], float]:
    """Resize a Rectangle or Ellipse ``roi`` by dragging ``local_handle`` ``(sx, sy)`` to ``target_xy``.

    Anchors the opposite corner/edge cleanly in the ROI's rotated local frame.
    Returns ``(new_vertices, new_label_pos, angle_deg)``.
    """
    shape = infer_roi_shape(roi)
    (cx, cy), w, h, ang = roi_oriented_box(roi)
    half_w, half_h = 0.5 * w, 0.5 * h
    sx, sy = int(local_handle[0]), int(local_handle[1])

    # Express cursor target in local unrotated coordinates centered on (cx, cy)
    rel = np.array([float(target_xy[0]) - cx, float(target_xy[1]) - cy], dtype=float)
    loc = rotate_points(rel, -ang, (0.0, 0.0))
    lx, ly = float(loc[0]), float(loc[1])

    left, right = -half_w, half_w
    top, bottom = -half_h, half_h

    if sx > 0:
        right = max(left + min_size, lx)
    elif sx < 0:
        left = min(right - min_size, lx)

    if sy > 0:
        bottom = max(top + min_size, ly)
    elif sy < 0:
        top = min(bottom - min_size, ly)

    if keep_aspect and sx != 0 and sy != 0 and h > 1e-6:
        aspect = w / h
        new_w = right - left
        new_h = bottom - top
        if new_w / max(1e-6, new_h) > aspect:
            target_h = max(min_size, new_w / aspect)
            if sy > 0:
                bottom = top + target_h
            else:
                top = bottom - target_h
        else:
            target_w = max(min_size, new_h * aspect)
            if sx > 0:
                right = left + target_w
            else:
                left = right - target_w

    local_ctr = np.array([0.5 * (left + right), 0.5 * (top + bottom)], dtype=float)
    world_offset = rotate_points(local_ctr, ang, (0.0, 0.0))
    new_cx = cx + float(world_offset[0])
    new_cy = cy + float(world_offset[1])
    new_w = max(min_size, right - left)
    new_h = max(min_size, bottom - top)

    p0 = (new_cx - 0.5 * new_w, new_cy - 0.5 * new_h)
    p1 = (new_cx + 0.5 * new_w, new_cy + 0.5 * new_h)
    if shape == "Ellipse":
        n_pts = max(16, int(np.asarray(roi["vertices"]).shape[1]))
        verts = make_ellipse_vertices(p0, p1, num_points=n_pts, angle_deg=ang)
        label = (new_cx, new_cy)
    else:
        verts = make_rectangle_vertices(p0, p1, angle_deg=ang)
        label = (float(verts[0, 0]), float(verts[1, 0]))
    return verts, label, ang


def move_polygon_vertex(
    roi: Dict[str, Any],
    vertex_idx: int,
    new_xy: Sequence[float],
) -> Dict[str, Any]:
    """Move a single vertex ``vertex_idx`` of a polygon ROI in-place to ``new_xy``."""
    verts = np.asarray(roi["vertices"], dtype=float).copy()
    if verts.ndim != 2 or not (0 <= vertex_idx < verts.shape[1]):
        return roi
    old_x, old_y = float(verts[0, vertex_idx]), float(verts[1, vertex_idx])
    nx, ny = float(new_xy[0]), float(new_xy[1])
    verts[0, vertex_idx] = nx
    verts[1, vertex_idx] = ny
    roi["vertices"] = verts
    lbl = roi.get("label")
    if (
        vertex_idx == 0
        and lbl is not None
        and float(np.hypot(float(lbl[0]) - old_x, float(lbl[1]) - old_y)) < 1e-3
    ):
        roi["label"] = (nx, ny)
    return roi


def image_axis_limits(
    width: int, height: int
) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Return exact Matplotlib ``imshow`` ``(xlim, ylim)`` for an image of size ``(width, height)``."""
    w = max(1, int(width))
    h = max(1, int(height))
    return (-0.5, w - 0.5), (h - 0.5, -0.5)


def clamp_crop_limits(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    width: int,
    height: int,
) -> Tuple[int, int, int, int]:
    """Order and clamp pixel crop limits ``(x0, x1, y0, y1)`` to valid bounds within ``(width, height)``."""
    w = max(1, int(width))
    h = max(1, int(height))

    lo_x, hi_x = sorted((int(round(x0)), int(round(x1))))
    lo_x = max(0, min(lo_x, w - 1))
    hi_x = max(lo_x + 1, min(hi_x, w))

    lo_y, hi_y = sorted((int(round(y0)), int(round(y1))))
    lo_y = max(0, min(lo_y, h - 1))
    hi_y = max(lo_y + 1, min(hi_y, h))

    return lo_x, hi_x, lo_y, hi_y


def crop_limits_to_axis_limits(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    width: int,
    height: int,
) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Convert pixel crop limits ``(x0, x1, y0, y1)`` to Matplotlib ``(xlim, ylim)`` clamped to image size."""
    lo_x, hi_x, lo_y, hi_y = clamp_crop_limits(x0, x1, y0, y1, width, height)
    return (lo_x - 0.5, hi_x - 0.5), (hi_y - 0.5, lo_y - 0.5)


def axis_limits_to_crop_limits(
    xlim: Sequence[float],
    ylim: Sequence[float],
    width: int,
    height: int,
) -> Tuple[int, int, int, int]:
    """Convert Matplotlib ``(xlim, ylim)`` back to integer pixel crop limits clamped to image size."""
    return clamp_crop_limits(
        float(xlim[0]) + 0.5,
        float(xlim[1]) + 0.5,
        float(ylim[1]) + 0.5,
        float(ylim[0]) + 0.5,
        width,
        height,
    )
