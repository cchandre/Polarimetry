"""4POLAR bead registration, homography estimation, optimization, and quadrant slicing."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from itertools import permutations
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.optimize import minimize
from skimage.measure import manders_coloc_coeff, pearson_corr_coeff

from pypolar.core.math_utils import find_matches
from pypolar.core.models import Stack

logger = logging.getLogger(__name__)

POLAR4_ANGLES: Tuple[int, int, int, int] = (0, 45, 90, 135)
QUADRANT_NAMES: Tuple[str, str, str, str] = ("UL", "UR", "LR", "LL")

DEFAULT_CONTRAST_GRID: Tuple[float, ...] = (0.01, 0.02, 0.04, 0.06, 0.08, 0.12)
DEFAULT_SIGMA_GRID: Tuple[float, ...] = (0.8, 1.2, 1.6, 2.0, 2.4)


class RegistrationError(ValueError):
    """Structured exception describing why 4POLAR registration failed."""

    def __init__(
        self,
        summary: str,
        *,
        reasons: Sequence[str] = (),
        suggestions: Sequence[str] = (),
        partial_quads: Optional[Dict[int, Tuple[np.ndarray, float, float, np.ndarray]]] = None,
    ) -> None:
        self.summary = summary.strip()
        self.reasons: Tuple[str, ...] = tuple(r.strip() for r in reasons if r.strip())
        self.suggestions: Tuple[str, ...] = tuple(
            s.strip() for s in suggestions if s.strip()
        )
        self.partial_quads: Dict[int, Tuple[np.ndarray, float, float, np.ndarray]] = (
            dict(partial_quads) if partial_quads else {}
        )
        super().__init__(self.format_message())

    def format_message(self) -> str:
        parts: List[str] = [self.summary]
        if self.reasons:
            parts.append("Reason(s):\n" + "\n".join(f"• {r}" for r in self.reasons))
        if self.suggestions:
            parts.append(
                "Suggestions:\n" + "\n".join(f"• {s}" for s in self.suggestions)
            )
        return "\n\n".join(parts)


def format_registration_error(exc: Exception) -> str:
    """Format any registration exception into a clear user-facing explanation."""
    if isinstance(exc, RegistrationError):
        return exc.format_message()
    detail = str(exc).strip() or exc.__class__.__name__
    return f"Registration failed.\n\nReason(s):\n• {detail}"


def build_4polar_order_map() -> Dict[str, Tuple[int, ...]]:
    """Return mapping from ``'UL..-UR..-LR..-LL..'`` labels to index permutations."""
    order_map: Dict[str, Tuple[int, ...]] = {}
    for perm in permutations((0, 1, 2, 3)):
        angles = [POLAR4_ANGLES[i] for i in perm]
        label = f"UL{angles[0]}-UR{angles[1]}-LR{angles[2]}-LL{angles[3]}"
        order_map[label] = perm
    return order_map


def format_4polar_order_tag(order_label: str) -> str:
    """Format a ``'UL..-UR..-LR..-LL..'`` label as a compact ``Q0-Q90-Q45-Q135`` tag.

    For example, ``'UL90-UR0-LR135-LL45'`` maps to ``'UR-UL-LL-LR'`` (quadrants
    corresponding to 0°, 90°, 45°, and 135°).
    """
    import re

    pairs = re.findall(r"([A-Z]{2})(\d+)", order_label.upper())
    angle_to_quad = {int(angle): quad for quad, angle in pairs}
    if all(angle in angle_to_quad for angle in (0, 90, 45, 135)):
        return "-".join(angle_to_quad[angle] for angle in (0, 90, 45, 135))
    return order_label


@dataclass
class AlignmentResult:
    """Result of 4POLAR quadrant alignment using SIFT features, RANSAC, and optional refinement."""

    registration: Dict[str, Any]
    overlay_images: List[np.ndarray]
    manders: List[float]
    pearson: List[float]
    contrast_threshold: float = 0.04
    sigma: float = 1.6
    refined: bool = False
    history: List[Dict[str, float]] = field(default_factory=list)


def registration_score(
    manders: float,
    pearson: float,
    *,
    weight_manders: float = 0.5,
    weight_pearson: float = 0.5,
) -> float:
    """Compute a combined scalar quality score in ``[-1, 1]`` from Manders and Pearson."""
    if not (np.isfinite(manders) and np.isfinite(pearson)):
        return float("-inf")
    return float(weight_manders * manders + weight_pearson * pearson)


def _warp_perspective_image(
    im: np.ndarray,
    homography: np.ndarray,
    shape: Tuple[int, int],
    *,
    interpolation: str = "linear",
) -> np.ndarray:
    """Warp ``im`` with 3x3 ``homography`` to output ``shape=(height, width)``.

    Uses ``cv2.warpPerspective`` when OpenCV is available, falling back to
    SciPy ``map_coordinates`` for headless/test environments. Supports
    ``interpolation='linear'`` (fast, used during optimization) and
    ``interpolation='cubic'`` (sharper, used for final 4POLAR intensity warping,
    clamping negative overshoot to 0 for non-negative intensity images).
    """
    height, width = shape
    use_cubic = str(interpolation).strip().lower() == "cubic"
    non_negative = bool(
        im.size > 0 and np.isfinite(im).any() and float(np.nanmin(im)) >= 0.0
    )
    try:
        import cv2

        flags = cv2.INTER_CUBIC if use_cubic else cv2.INTER_LINEAR
        warped = cv2.warpPerspective(
            im,
            np.asarray(homography, dtype=np.float64),
            (width, height),
            flags=flags,
        )
        if use_cubic and non_negative and np.issubdtype(warped.dtype, np.floating):
            warped = np.maximum(warped, 0.0)
        return warped
    except ImportError:
        try:
            h_inv = np.linalg.inv(np.asarray(homography, dtype=np.float64))
        except np.linalg.LinAlgError:
            return np.zeros((height, width), dtype=im.dtype)
        yy, xx = np.mgrid[0:height, 0:width]
        denom = h_inv[2, 0] * xx + h_inv[2, 1] * yy + h_inv[2, 2]
        denom = np.where(np.abs(denom) < 1e-12, 1e-12, denom)
        src_x = (h_inv[0, 0] * xx + h_inv[0, 1] * yy + h_inv[0, 2]) / denom
        src_y = (h_inv[1, 0] * xx + h_inv[1, 1] * yy + h_inv[1, 2]) / denom
        warped = map_coordinates(
            im.astype(np.float64),
            [src_y, src_x],
            order=3 if use_cubic else 1,
            mode="constant",
            cval=0.0,
        )
        if use_cubic and non_negative:
            warped = np.maximum(warped, 0.0)
        if np.issubdtype(im.dtype, np.integer):
            info = np.iinfo(im.dtype)
            return np.clip(warped, info.min, info.max).astype(im.dtype)
        return warped.astype(im.dtype)


def _build_overlay_images(
    ref_image: np.ndarray, aligned_images: Sequence[np.ndarray]
) -> List[np.ndarray]:
    """Create RGB magenta/green overlay images ordered ``[UL, UR, LL, LR]``."""
    overlays = [
        np.stack((im, ref_image, im), axis=-1) for im in aligned_images
    ]
    overlays[2:4] = overlays[3:1:-1]
    return overlays


def evaluate_homography(
    im: np.ndarray,
    ref_image: np.ndarray,
    homography: np.ndarray,
    *,
    ref_mask: Optional[np.ndarray] = None,
) -> Tuple[float, float, np.ndarray]:
    """Warp ``im`` by ``homography`` and return ``(manders, pearson, warped_im)``."""
    warped = _warp_perspective_image(im, homography, ref_image.shape)
    mask = ref_mask if ref_mask is not None else (ref_image > 0)
    if not np.any(warped) or not np.any(mask):
        return 0.0, 0.0, warped
    mand = float(manders_coloc_coeff(warped, mask))
    pcc = float(pearson_corr_coeff(warped, ref_image)[0])
    if not np.isfinite(mand):
        mand = 0.0
    if not np.isfinite(pcc):
        pcc = 0.0
    return mand, pcc, warped


def _perturb_homography(
    base_h: np.ndarray,
    delta: np.ndarray,
    center: Optional[Tuple[float, float]] = None,
) -> np.ndarray:
    """Apply an 8-DOF perturbation to ``base_h``, optionally pivoted at ``center``.

    Centering the perturbation at ``(W/2, H/2)`` decouples scale, rotation, and
    projective tilt from translation so derivative-free refinement converges
    faster and more accurately.
    """
    d_mat = np.array(
        [
            [1.0 + delta[2] * 1e-2, delta[3] * 1e-2, delta[0]],
            [delta[4] * 1e-2, 1.0 + delta[5] * 1e-2, delta[1]],
            [delta[6] * 1e-5, delta[7] * 1e-5, 1.0],
        ],
        dtype=np.float64,
    )
    if center is not None:
        cx, cy = float(center[0]), float(center[1])
        t_to_origin = np.array(
            [[1.0, 0.0, -cx], [0.0, 1.0, -cy], [0.0, 0.0, 1.0]], dtype=np.float64
        )
        t_back = np.array(
            [[1.0, 0.0, cx], [0.0, 1.0, cy], [0.0, 0.0, 1.0]], dtype=np.float64
        )
        d_mat = t_back @ d_mat @ t_to_origin
    h = d_mat @ base_h
    if abs(h[2, 2]) > 1e-12:
        h = h / h[2, 2]
    return h


def _estimate_coarse_shift(
    im: np.ndarray, ref_image: np.ndarray
) -> Tuple[float, float]:
    """Estimate coarse ``(dx, dy)`` pixel translation mapping ``im -> ref_image`` via FFT phase correlation."""
    if im.shape != ref_image.shape or not np.any(im) or not np.any(ref_image):
        return 0.0, 0.0
    try:
        from skimage.registration import phase_cross_correlation

        shift_yx, _, _ = phase_cross_correlation(
            ref_image.astype(np.float64),
            im.astype(np.float64),
            upsample_factor=1,
            normalization=None,
        )
        dy, dx = float(shift_yx[0]), float(shift_yx[1])
        max_shift = 0.35 * min(ref_image.shape[:2])
        if not (np.isfinite(dx) and np.isfinite(dy)):
            return 0.0, 0.0
        if abs(dx) > max_shift or abs(dy) > max_shift:
            return 0.0, 0.0
        # Only accept coarse shift if it improves alignment over zero shift
        h_zero = np.eye(3, dtype=np.float64)
        h_shift = np.array([[1.0, 0.0, dx], [0.0, 1.0, dy], [0.0, 0.0, 1.0]], dtype=np.float64)
        _, p0, _ = evaluate_homography(im, ref_image, h_zero)
        _, ps, _ = evaluate_homography(im, ref_image, h_shift)
        if ps > p0 + 1e-3:
            return dx, dy
    except Exception:
        pass
    return 0.0, 0.0


def _estimate_homography_robust(
    src_pts: np.ndarray, dst_pts: np.ndarray
) -> Optional[np.ndarray]:
    """Estimate a 3x3 homography using ``USAC_MAGSAC`` when available, else ``RANSAC``."""
    import cv2

    magsac = getattr(cv2, "USAC_MAGSAC", None)
    if magsac is not None:
        try:
            h_mat, _ = cv2.findHomography(src_pts, dst_pts, magsac, 3.0)
            if h_mat is not None and np.all(np.isfinite(h_mat)):
                return h_mat
        except Exception:
            pass
    h_mat, _ = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC)
    return h_mat


class _OptimizationCancelled(Exception):
    """Internal sentinel raised inside SciPy objective callbacks on user cancel."""


def refine_homography(
    im: np.ndarray,
    ref_image: np.ndarray,
    initial_homography: np.ndarray,
    *,
    weight_manders: float = 0.5,
    weight_pearson: float = 0.5,
    maxiter: int = 80,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> Tuple[np.ndarray, float, float, np.ndarray]:
    """Refine a 3x3 homography to maximize combined Pearson and Manders coefficients.

    Uses OpenCV ECC (when available) as a fast sub-pixel warm start followed by
    derivative-free Powell optimization directly on the combined Manders +
    Pearson objective. Monotonically guaranteed to never degrade the score
    relative to ``initial_homography``.
    """
    ref_mask = ref_image > 0
    best_h = np.asarray(initial_homography, dtype=np.float64).copy()
    if abs(best_h[2, 2]) > 1e-12:
        best_h /= best_h[2, 2]

    best_m, best_p, best_warped = evaluate_homography(
        im, ref_image, best_h, ref_mask=ref_mask
    )
    best_score = registration_score(
        best_m, best_p, weight_manders=weight_manders, weight_pearson=weight_pearson
    )
    if should_cancel is not None and should_cancel():
        return best_h, best_m, best_p, best_warped

    # Optional Stage 2a: OpenCV ECC sub-pixel homography warm start
    # Note: findTransformECC(template=ref, input=im) solves the inverse warp (ref -> im).
    try:
        import cv2

        warp_init = np.linalg.inv(best_h).astype(np.float32)
        if abs(warp_init[2, 2]) > 1e-12:
            warp_init /= warp_init[2, 2]
        criteria = (
            cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT,
            60,
            1e-5,
        )
        _, ecc_h = cv2.findTransformECC(
            ref_image.astype(np.float32),
            im.astype(np.float32),
            warp_init,
            cv2.MOTION_HOMOGRAPHY,
            criteria,
            inputMask=None,
            gaussFiltSize=5,
        )
        ecc_h64 = np.linalg.inv(ecc_h.astype(np.float64))
        if abs(ecc_h64[2, 2]) > 1e-12:
            ecc_h64 /= ecc_h64[2, 2]
        m_ecc, p_ecc, w_ecc = evaluate_homography(
            im, ref_image, ecc_h64, ref_mask=ref_mask
        )
        s_ecc = registration_score(
            m_ecc, p_ecc, weight_manders=weight_manders, weight_pearson=weight_pearson
        )
        if s_ecc > best_score:
            best_h, best_m, best_p, best_warped, best_score = (
                ecc_h64,
                m_ecc,
                p_ecc,
                w_ecc,
                s_ecc,
            )
    except Exception:
        # ECC may fail to converge on sparse/binary bead images or when cv2 is absent
        pass

    if should_cancel is not None and should_cancel():
        return best_h, best_m, best_p, best_warped

    # Stage 2b: Direct sub-pixel translation + centered affine/projective optimization
    img_center = (0.5 * float(ref_image.shape[1]), 0.5 * float(ref_image.shape[0]))
    # Step 1: fast 2D translation polish (most residual error is sub-pixel shift)
    base_h = best_h.copy()

    def _obj_shift(xy: np.ndarray) -> float:
        if should_cancel is not None and should_cancel():
            raise _OptimizationCancelled()
        delta = np.zeros(8, dtype=np.float64)
        delta[0], delta[1] = xy[0], xy[1]
        cand_h = _perturb_homography(base_h, delta, center=img_center)
        m_val, p_val, _ = evaluate_homography(
            im, ref_image, cand_h, ref_mask=ref_mask
        )
        score = registration_score(
            m_val, p_val, weight_manders=weight_manders, weight_pearson=weight_pearson
        )
        return -score if np.isfinite(score) else 1e6

    try:
        res_shift = minimize(
            _obj_shift,
            x0=np.zeros(2, dtype=np.float64),
            method="Powell",
            bounds=[(-6.0, 6.0), (-6.0, 6.0)],
            options={"maxiter": max(15, maxiter // 2), "xtol": 1e-2, "ftol": 1e-4},
        )
    except _OptimizationCancelled:
        return best_h, best_m, best_p, best_warped

    delta_shift = np.zeros(8, dtype=np.float64)
    delta_shift[0], delta_shift[1] = res_shift.x[0], res_shift.x[1]
    cand_h = _perturb_homography(base_h, delta_shift, center=img_center)
    m_c, p_c, w_c = evaluate_homography(im, ref_image, cand_h, ref_mask=ref_mask)
    s_c = registration_score(
        m_c, p_c, weight_manders=weight_manders, weight_pearson=weight_pearson
    )
    if s_c > best_score:
        best_h, best_m, best_p, best_warped, best_score = (
            cand_h,
            m_c,
            p_c,
            w_c,
            s_c,
        )

    if should_cancel is not None and should_cancel():
        return best_h, best_m, best_p, best_warped

    # Step 2: full 8-DOF centered homography refinement around the translation-polished pose
    base_h2 = best_h.copy()

    def _obj_full(delta: np.ndarray) -> float:
        if should_cancel is not None and should_cancel():
            raise _OptimizationCancelled()
        cand = _perturb_homography(base_h2, delta, center=img_center)
        m_val, p_val, _ = evaluate_homography(
            im, ref_image, cand, ref_mask=ref_mask
        )
        score = registration_score(
            m_val, p_val, weight_manders=weight_manders, weight_pearson=weight_pearson
        )
        return -score if np.isfinite(score) else 1e6

    bounds_full = [
        (-2.5, 2.5),  # tx (px)
        (-2.5, 2.5),  # ty (px)
        (-3.0, 3.0),  # h00 perturbation (*1e-2)
        (-3.0, 3.0),  # h01 perturbation (*1e-2)
        (-3.0, 3.0),  # h10 perturbation (*1e-2)
        (-3.0, 3.0),  # h11 perturbation (*1e-2)
        (-3.0, 3.0),  # h20 perspective (*1e-5)
        (-3.0, 3.0),  # h21 perspective (*1e-5)
    ]
    try:
        res_full = minimize(
            _obj_full,
            x0=np.zeros(8, dtype=np.float64),
            method="Powell",
            bounds=bounds_full,
            options={"maxiter": maxiter, "xtol": 1e-2, "ftol": 1e-4},
        )
    except _OptimizationCancelled:
        return best_h, best_m, best_p, best_warped

    cand_h2 = _perturb_homography(base_h2, res_full.x, center=img_center)
    m_2, p_2, w_2 = evaluate_homography(im, ref_image, cand_h2, ref_mask=ref_mask)
    s_2 = registration_score(
        m_2, p_2, weight_manders=weight_manders, weight_pearson=weight_pearson
    )
    if s_2 > best_score:
        best_h, best_m, best_p, best_warped = cand_h2, m_2, p_2, w_2

    return best_h, best_m, best_p, best_warped


def find_whitelight_file(
    folder: Path, *, exclude: Optional[Path] = None
) -> Optional[Path]:
    """Locate a TIFF file in ``folder`` whose name includes ``whitelight`` (case-insensitive).

    Exact matches (e.g. ``Whitelight.tif`` / ``whitelight.tiff``) are preferred over
    longer names containing ``whitelight``, hidden files (``.*``) are ignored, and
    ``exclude`` (e.g. the selected beads file) is skipped if provided.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return None
    excluded_resolved = exclude.resolve() if exclude is not None else None
    matches: List[Path] = []
    for entry in folder.iterdir():
        if entry.name.startswith(".") or not entry.is_file():
            continue
        if entry.suffix.lower() not in {".tif", ".tiff"}:
            continue
        if "whitelight" not in entry.stem.lower():
            continue
        if excluded_resolved is not None and entry.resolve() == excluded_resolved:
            continue
        matches.append(entry)
    if not matches:
        return None
    matches.sort(
        key=lambda p: (
            0 if p.stem.lower() == "whitelight" else 1,
            0 if p.suffix.lower() == ".tif" else 1,
            p.name.lower(),
        )
    )
    return matches[0]


def extract_bead_quadrants(
    beadstack: Stack, whitelight_path: Path, margin_px: int = 5
) -> Tuple[List[np.ndarray], int, np.ndarray]:
    """Segment the 4 quadrant apertures from ``whitelight_path`` and crop bead images.

    Returns
    -------
    quadrant_images:
        Four thresholded 8-bit quadrant images ordered ``[UL, UR, LR, LL]``.
    radius:
        Common half-size (in pixels) of each cropped quadrant.
    centers:
        Array of shape ``(4, 2)`` giving quadrant centers ordered ``[UL, UR, LR, LL]``.
    """
    import cv2

    dark = beadstack.compute_dark()
    intensity = np.sum(
        (beadstack.values - dark) * (beadstack.values >= dark), axis=0
    )

    whitelight: Optional[np.ndarray] = None
    try:
        import tifffile

        raw_wl = np.asarray(tifffile.imread(str(whitelight_path)))
        if raw_wl.ndim == 3:
            # Prefer first frame if multi-page or convert RGB to luminance
            raw_wl = (
                raw_wl.mean(axis=-1)
                if raw_wl.shape[-1] in (3, 4)
                else raw_wl[0]
            )
        if raw_wl.ndim == 2:
            if raw_wl.dtype == np.uint8:
                whitelight = raw_wl
            else:
                wl_f = raw_wl.astype(np.float64)
                wl_min = float(np.nanmin(wl_f))
                wl_max = float(np.nanmax(wl_f))
                if np.isfinite(wl_min) and np.isfinite(wl_max) and wl_max > wl_min:
                    whitelight = np.clip(
                        255.0 * (np.nan_to_num(wl_f, nan=wl_min) - wl_min) / (wl_max - wl_min),
                        0.0,
                        255.0,
                    ).astype(np.uint8)
                else:
                    whitelight = np.zeros(raw_wl.shape, dtype=np.uint8)
    except Exception:
        whitelight = None

    if whitelight is None:
        try:
            raw_bytes = np.fromfile(str(whitelight_path), dtype=np.uint8)
            whitelight = cv2.imdecode(raw_bytes, cv2.IMREAD_GRAYSCALE)
        except Exception:
            whitelight = None
    if whitelight is None:
        raise RegistrationError(
            "Could not read the whitelight image.",
            reasons=[
                f"OpenCV could not decode '{whitelight_path.name}' as a grayscale image."
            ],
            suggestions=[
                "Verify that the file is a valid, uncompressed or standard TIFF image.",
                "Ensure the file is not corrupted or currently being written.",
            ],
        )

    if whitelight.shape != intensity.shape:
        raise RegistrationError(
            "Whitelight and beads image dimensions do not match.",
            reasons=[
                f"Beads image size is {intensity.shape[1]} × {intensity.shape[0]} px, "
                f"but '{whitelight_path.name}' is {whitelight.shape[1]} × {whitelight.shape[0]} px."
            ],
            suggestions=[
                "Ensure the whitelight and beads images were acquired with the same camera ROI and binning.",
            ],
        )

    _, wl_bin = cv2.threshold(
        whitelight, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )
    contours, _ = cv2.findContours(
        wl_bin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    valid_contours = [c for c in contours if len(c) >= 200]
    if len(valid_contours) < 4:
        raise RegistrationError(
            "Could not detect the 4 quadrant apertures in the whitelight image.",
            reasons=[
                f"Expected 4 quadrant contours (perimeter ≥ 200 px) in '{whitelight_path.name}', "
                f"but found {len(valid_contours)}."
            ],
            suggestions=[
                "Verify that the whitelight image clearly shows all 4 separated bright polarization quadrants.",
                "Check for uneven illumination, low contrast, or apertures merged together / clipped at image edges.",
                "Confirm the right whitelight file is in the beads folder.",
            ],
        )

    # Keep the 4 largest external contours by area so stray artifacts cannot corrupt ordering
    valid_contours.sort(key=cv2.contourArea, reverse=True)
    top_contours = [c.reshape((-1, 2)) for c in valid_contours[:4]]

    centers_list: List[Tuple[float, float]] = []
    radii: List[float] = []
    for contour in top_contours:
        center, rad = cv2.minEnclosingCircle(contour)
        centers_list.append(center)
        radii.append(rad)

    centers_arr = np.asarray(centers_list, dtype=np.int32)
    radius = int(round(max(radii))) + margin_px

    # Split into top-2 and bottom-2 by y, then left and right by x -> [UL, UR, LR, LL]
    y_order = np.argsort(centers_arr[:, 1])
    top_two = y_order[:2]
    bot_two = y_order[2:]
    idx_ul, idx_ur = (
        (int(top_two[0]), int(top_two[1]))
        if centers_arr[top_two[0], 0] <= centers_arr[top_two[1], 0]
        else (int(top_two[1]), int(top_two[0]))
    )
    idx_ll, idx_lr = (
        (int(bot_two[0]), int(bot_two[1]))
        if centers_arr[bot_two[0], 0] <= centers_arr[bot_two[1], 0]
        else (int(bot_two[1]), int(bot_two[0]))
    )
    ordered_centers = centers_arr[[idx_ul, idx_ur, idx_lr, idx_ll], :]

    quadrant_images: List[np.ndarray] = []
    empty_quads: List[str] = []
    quad_dim = 2 * radius
    for i in range(4):
        cx, cy = int(ordered_centers[i, 0]), int(ordered_centers[i, 1])
        x0, y0 = cx - radius, cy - radius
        xi, yi = max(0, x0), max(0, y0)
        xf, yf = min(intensity.shape[1], cx + radius), min(intensity.shape[0], cy + radius)
        im_crop = intensity[yi:yf, xi:xf]
        im = np.zeros((quad_dim, quad_dim), dtype=intensity.dtype)
        if im_crop.size > 0:
            im[yi - y0 : yf - y0, xi - x0 : xf - x0] = im_crop
        if im_crop.size == 0 or float(np.amax(im)) <= 0.0:
            empty_quads.append(QUADRANT_NAMES[i])
            quadrant_images.append(np.zeros((quad_dim, quad_dim), dtype=np.uint8))
            continue
        peak = float(np.amax(im))
        im_u8 = (im / peak * 255).astype(np.uint8)
        _, thresh = cv2.threshold(im_u8, 0, 255, cv2.THRESH_TOZERO + cv2.THRESH_OTSU)
        quadrant_images.append(thresh)

    if empty_quads:
        raise RegistrationError(
            "One or more cropped bead quadrants contain no signal.",
            reasons=[
                f"Quadrant(s) {', '.join(empty_quads)} had zero intensity after dark subtraction (dark = {dark:.1f})."
            ],
            suggestions=[
                "Verify that the selected beads TIFF file contains bright beads in all 4 quadrants.",
                "Check that the whitelight apertures align with the beads image.",
            ],
        )

    return quadrant_images, radius, ordered_centers


def compute_quadrant_alignment(
    quadrant_images: Sequence[np.ndarray],
    beads_stem: str,
    radius: int,
    centers: np.ndarray,
    contrast_threshold: float,
    sigma: float,
    *,
    refine: bool = False,
) -> AlignmentResult:
    """Compute SIFT+Hungarian+RANSAC homographies aligning quadrants 1..3 onto quadrant 0."""
    import cv2

    ref = quadrant_images[0]
    ref_mask = ref > 0
    sift = cv2.SIFT_create(contrastThreshold=contrast_threshold, sigma=sigma)
    kp0 = sift.detect(ref, None)
    if not kp0:
        raise RegistrationError(
            "SIFT could not detect any bead keypoints in the reference quadrant (UL).",
            reasons=[
                f"0 SIFT keypoints found in quadrant UL with "
                f"contrastThreshold = {contrast_threshold:.4g} and sigma = {sigma:.2f}."
            ],
            suggestions=[
                "Click 'Optimize' to search SIFT parameters automatically.",
                "Or click 'Change' and lower contrastThreshold (e.g. 0.01–0.02) or adjust sigma.",
                "Check that the beads image has well-focused, visible beads above background.",
            ],
        )
    points0 = np.unique(np.asarray([kp.pt for kp in kp0]), axis=0)

    homographies: List[np.ndarray] = []
    aligned_ims: List[np.ndarray] = [ref]
    manders: List[float] = []
    pearson: List[float] = []
    failure_reasons: List[str] = []
    partial_quads: Dict[int, Tuple[np.ndarray, float, float, np.ndarray]] = {}

    for q_idx, (q_name, im) in enumerate(zip(QUADRANT_NAMES[1:], quadrant_images[1:])):
        kp = sift.detect(im, None)
        if not kp:
            failure_reasons.append(
                f"Quadrant {q_name}: 0 SIFT keypoints detected "
                f"(contrastThreshold = {contrast_threshold:.4g}, sigma = {sigma:.2f})."
            )
            continue
        points = np.unique(np.asarray([pt.pt for pt in kp]), axis=0)
        # Pre-align with FFT phase cross-correlation so shifts > 10 px match reliably
        coarse_dx, coarse_dy = _estimate_coarse_shift(im, ref)
        if coarse_dx != 0.0 or coarse_dy != 0.0:
            shift_vec = np.array([coarse_dx, coarse_dy], dtype=np.float64)
            matched_shifted, matched_p0 = find_matches(points + shift_vec, points0)
            matched_p = matched_shifted - shift_vec
            if len(matched_p) < 4:
                matched_p, matched_p0 = find_matches(points, points0)
        else:
            matched_p, matched_p0 = find_matches(points, points0)
        if len(matched_p) < 4:
            failure_reasons.append(
                f"Quadrant {q_name}: only {len(matched_p)} matched bead keypoint(s) "
                f"(need at least 4; detected {len(points0)} in UL and {len(points)} in {q_name})."
            )
            continue
        homography = _estimate_homography_robust(matched_p, matched_p0)
        if homography is None:
            failure_reasons.append(
                f"Quadrant {q_name}: robust homography estimation failed from "
                f"{len(matched_p)} matched keypoints (points may be collinear or too noisy)."
            )
            continue

        if refine:
            homography, m_val, p_val, im_reg = refine_homography(
                im, ref, homography
            )
        else:
            m_val, p_val, im_reg = evaluate_homography(
                im, ref, homography, ref_mask=ref_mask
            )

        partial_quads[q_idx] = (homography, m_val, p_val, im_reg)
        homographies.append(homography)
        manders.append(m_val)
        pearson.append(p_val)
        aligned_ims.append(im_reg)

    if failure_reasons:
        raise RegistrationError(
            "4POLAR bead alignment could not align all quadrants to UL.",
            reasons=failure_reasons,
            suggestions=[
                "Click 'Optimize' to search SIFT parameters automatically.",
                "Or click 'Change' to lower contrastThreshold or adjust sigma manually.",
                "Verify that the beads image contains at least 4 sharp, well-separated beads visible in every quadrant.",
            ],
            partial_quads=partial_quads,
        )

    registration = {
        "name_beads": beads_stem,
        "radius": radius,
        "centers": centers,
        "homographies": homographies,
    }
    return AlignmentResult(
        registration=registration,
        overlay_images=_build_overlay_images(ref, aligned_ims),
        manders=manders,
        pearson=pearson,
        contrast_threshold=contrast_threshold,
        sigma=sigma,
        refined=refine,
    )


def optimize_quadrant_alignment(
    quadrant_images: Sequence[np.ndarray],
    beads_stem: str,
    radius: int,
    centers: np.ndarray,
    *,
    contrast_grid: Sequence[float] = DEFAULT_CONTRAST_GRID,
    sigma_grid: Sequence[float] = DEFAULT_SIGMA_GRID,
    weight_manders: float = 0.5,
    weight_pearson: float = 0.5,
    refine_homographies: bool = True,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> AlignmentResult:
    """Two-stage optimizer maximizing Pearson and Manders alignment coefficients.

    Stage 1 sweeps ``(contrastThreshold, sigma)`` pairs to find the best
    SIFT + RANSAC initialization per quadrant (and overall best SIFT pair).
    Stage 2 refines each quadrant's homography directly (via ECC warm start
    and Powell optimization) to maximize the combined Manders + Pearson score.
    """
    ref = quadrant_images[0]
    ref_mask = ref > 0
    if not contrast_grid or not sigma_grid:
        raise ValueError("contrast_grid and sigma_grid must be non-empty.")
    grid_pairs = [(ct, sg) for ct in contrast_grid for sg in sigma_grid]
    n_refine = 3 if refine_homographies else 0
    total_steps = len(grid_pairs) + n_refine

    best_global_score = float("-inf")
    best_ct = float(contrast_grid[0])
    best_sigma = float(sigma_grid[0])

    # Track the single best SIFT homography independently per quadrant (1..3)
    best_per_quad: List[Optional[Tuple[float, np.ndarray, float, float, np.ndarray]]] = [
        None,
        None,
        None,
    ]
    history: List[Dict[str, float]] = []
    failure_samples: List[str] = []

    for step_idx, (ct, sg) in enumerate(grid_pairs, start=1):
        if should_cancel is not None and should_cancel():
            break
        if progress_callback is not None:
            progress_callback(
                step_idx,
                total_steps,
                f"Searching SIFT parameters ({step_idx}/{len(grid_pairs)}): "
                f"contrast={ct:.3f}, sigma={sg:.2f}",
            )
        # Single-pass SIFT + RANSAC per (ct, sg): compute_quadrant_alignment
        # evaluates all 3 quadrants once and attaches any partial successes onto
        # RegistrationError.partial_quads so we never re-run SIFT on failures.
        try:
            res = compute_quadrant_alignment(
                quadrant_images,
                beads_stem,
                radius,
                centers,
                ct,
                sg,
                refine=False,
            )
        except Exception as exc:
            if isinstance(exc, RegistrationError):
                for reason in exc.reasons:
                    if reason not in failure_samples and len(failure_samples) < 4:
                        failure_samples.append(reason)
                for q_idx, (h_q, m_val, p_val, warped_q) in exc.partial_quads.items():
                    q_score = registration_score(
                        m_val,
                        p_val,
                        weight_manders=weight_manders,
                        weight_pearson=weight_pearson,
                    )
                    prev = best_per_quad[q_idx]
                    if prev is None or q_score > prev[0]:
                        best_per_quad[q_idx] = (q_score, h_q, m_val, p_val, warped_q)
            else:
                msg = str(exc).strip()
                if msg and msg not in failure_samples and len(failure_samples) < 4:
                    failure_samples.append(msg)
            continue

        min_m = float(np.amin(res.manders))
        min_p = float(np.amin(res.pearson))
        global_score = registration_score(
            min_m, min_p, weight_manders=weight_manders, weight_pearson=weight_pearson
        )
        history.append(
            {
                "contrast_threshold": float(ct),
                "sigma": float(sg),
                "min_manders": min_m,
                "min_pearson": min_p,
                "score": global_score,
            }
        )
        if global_score > best_global_score:
            best_global_score = global_score
            best_ct, best_sigma = float(ct), float(sg)

        for q_idx in range(3):
            h_q = res.registration["homographies"][q_idx]
            m_q = res.manders[q_idx]
            p_q = res.pearson[q_idx]
            q_score = registration_score(
                m_q, p_q, weight_manders=weight_manders, weight_pearson=weight_pearson
            )
            prev = best_per_quad[q_idx]
            if prev is None or q_score > prev[0]:
                _, _, warped_q = evaluate_homography(
                    quadrant_images[q_idx + 1], ref, h_q, ref_mask=ref_mask
                )
                best_per_quad[q_idx] = (q_score, h_q, m_q, p_q, warped_q)

    if any(entry is None for entry in best_per_quad):
        missing_quads = [
            QUADRANT_NAMES[q_idx + 1]
            for q_idx, entry in enumerate(best_per_quad)
            if entry is None
        ]
        reasons = [
            f"No valid SIFT homography was found for quadrant(s) {', '.join(missing_quads)} "
            f"across {len(grid_pairs)} tested (contrastThreshold, sigma) combinations."
        ]
        reasons.extend(failure_samples)
        raise RegistrationError(
            "Automatic optimization could not align all 4POLAR quadrants.",
            reasons=reasons,
            suggestions=[
                "Verify that the beads image has sufficient signal-to-noise ratio and at least 4 sharp beads in every quadrant.",
                "Check that the whitelight image accurately segments the 4 quadrants of the beads acquisition.",
                "Try clicking 'Change' to enter custom contrastThreshold / sigma values outside the default grid.",
            ],
        )

    final_homographies: List[np.ndarray] = []
    final_manders: List[float] = []
    final_pearson: List[float] = []
    aligned_ims: List[np.ndarray] = [ref]
    any_refined = False

    for q_idx in range(3):
        entry = best_per_quad[q_idx]
        assert entry is not None
        _, h_init, m_init, p_init, w_init = entry

        if refine_homographies and not (should_cancel is not None and should_cancel()):
            if progress_callback is not None:
                progress_callback(
                    len(grid_pairs) + q_idx + 1,
                    total_steps,
                    f"Refining homography for quadrant {q_idx + 1}/3...",
                )
            h_ref, m_ref, p_ref, w_ref = refine_homography(
                quadrant_images[q_idx + 1],
                ref,
                h_init,
                weight_manders=weight_manders,
                weight_pearson=weight_pearson,
                should_cancel=should_cancel,
            )
            any_refined = True
            final_homographies.append(h_ref)
            final_manders.append(m_ref)
            final_pearson.append(p_ref)
            aligned_ims.append(w_ref)
        else:
            final_homographies.append(h_init)
            final_manders.append(m_init)
            final_pearson.append(p_init)
            aligned_ims.append(w_init)

    registration = {
        "name_beads": beads_stem,
        "radius": radius,
        "centers": centers,
        "homographies": final_homographies,
    }
    return AlignmentResult(
        registration=registration,
        overlay_images=_build_overlay_images(ref, aligned_ims),
        manders=final_manders,
        pearson=final_pearson,
        contrast_threshold=best_ct,
        sigma=best_sigma,
        refined=any_refined,
        history=history,
    )


def slice_4polar_stack(
    stack: Stack,
    registration: Dict[str, Any],
    order: Sequence[int],
) -> Stack:
    """Slice a single-frame 4POLAR camera image into a 4-channel registered stack."""
    radius = int(np.asarray(registration["radius"]).item())
    centers = np.asarray(registration["centers"])
    homographies = list(registration["homographies"])
    if centers.shape != (4, 2):
        raise ValueError(
            f"Invalid 4POLAR registration centers shape {centers.shape}; expected (4, 2)."
        )
    if len(homographies) != 3:
        raise ValueError(
            f"Invalid 4POLAR registration: expected 3 homographies, got {len(homographies)}."
        )
    if stack.nangle > 1:
        logger.warning(
            "4POLAR stack '%s' has %d frames; slicing frame 0 only.",
            stack.name,
            stack.nangle,
        )

    sliced = Stack(stack.file)
    sliced.display = stack.display
    sliced.nangle = 4
    sliced.height = 2 * radius
    sliced.width = 2 * radius
    sliced.values = np.zeros((sliced.nangle, sliced.height, sliced.width))

    raw_quads: List[np.ndarray] = []
    for i in range(sliced.nangle):
        cx, cy = int(centers[i, 0]), int(centers[i, 1])
        x0, y0 = cx - radius, cy - radius
        xi, yi = max(0, x0), max(0, y0)
        xf, yf = min(stack.width, cx + radius), min(stack.height, cy + radius)
        quad = np.zeros((sliced.height, sliced.width), dtype=stack.values.dtype)
        if xf > xi and yf > yi:
            quad[yi - y0 : yf - y0, xi - x0 : xf - x0] = stack.values[0, yi:yf, xi:xf]
        raw_quads.append(quad)

    registered_quads = [raw_quads[0]] + [
        _warp_perspective_image(
            im, h, (sliced.height, sliced.width), interpolation="cubic"
        )
        for im, h in zip(raw_quads[1:], homographies)
    ]
    for idx in range(sliced.nangle):
        sliced.values[order[idx]] = registered_quads[idx]
    return sliced
