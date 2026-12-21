"""Unit tests for 4POLAR registration optimization (Pearson & Manders maximization)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np

from pypolar.core.registration import (
    AlignmentResult,
    _warp_perspective_image,
    build_4polar_order_map,
    evaluate_homography,
    optimize_quadrant_alignment,
    refine_homography,
    registration_score,
)


def _make_bead_field(size: int = 96, seed: int = 42) -> np.ndarray:
    """Create a synthetic 8-bit fluorescence bead quadrant image."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
    field = np.zeros((size, size), dtype=np.float64)
    for _ in range(18):
        cx = rng.uniform(14.0, size - 14.0)
        cy = rng.uniform(14.0, size - 14.0)
        amp = rng.uniform(140.0, 255.0)
        sigma = rng.uniform(1.6, 2.4)
        field += amp * np.exp(-0.5 * ((xx - cx) ** 2 + (yy - cy) ** 2) / sigma**2)
    field = np.clip(field, 0, 255)
    field[field < 18.0] = 0.0
    return field.astype(np.uint8)


class TestRegistrationOptimization(unittest.TestCase):
    def test_build_4polar_order_map_has_all_24_permutations(self) -> None:
        from pypolar.core.registration import format_4polar_order_tag

        order_map = build_4polar_order_map()
        self.assertEqual(len(order_map), 24)
        self.assertIn("UL90-UR0-LR135-LL45", order_map)
        self.assertEqual(format_4polar_order_tag("UL90-UR0-LR135-LL45"), "UR-UL-LL-LR")
        self.assertEqual(format_4polar_order_tag("UL0-UR45-LR90-LL135"), "UL-LR-UR-LL")

    def test_registration_score_handles_valid_and_nan(self) -> None:
        self.assertAlmostEqual(registration_score(0.9, 0.8), 0.85, places=6)
        self.assertEqual(registration_score(float("nan"), 0.8), float("-inf"))

    def test_refine_homography_improves_pearson_and_manders(self) -> None:
        ref = _make_bead_field(size=96, seed=11)
        # True transform shifting target by (+2.4, -1.8) px and slight 0.8 deg rotation
        theta = np.deg2rad(0.8)
        c, s = np.cos(theta), np.sin(theta)
        cx, cy = 48.0, 48.0
        t_to_origin = np.array([[1, 0, -cx], [0, 1, -cy], [0, 0, 1]], dtype=float)
        t_back = np.array([[1, 0, cx], [0, 1, cy], [0, 0, 1]], dtype=float)
        rot = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=float)
        shift = np.array([[1, 0, 2.4], [0, 1, -1.8], [0, 0, 1]], dtype=float)
        h_true = shift @ t_back @ rot @ t_to_origin

        # Target image is the inverse-warped version of ref so applying h_true aligns it back to ref
        target = _warp_perspective_image(ref, np.linalg.inv(h_true), ref.shape)

        # Start from an inaccurate initial homography (identity -> misaligned!)
        h_init = np.eye(3, dtype=np.float64)
        m_before, p_before, _ = evaluate_homography(target, ref, h_init)

        h_opt, m_after, p_after, _ = refine_homography(target, ref, h_init)
        self.assertEqual(h_opt.shape, (3, 3))
        self.assertGreater(p_after, p_before + 0.25)
        self.assertGreater(m_after, m_before + 0.15)
        self.assertGreater(p_after, 0.95)
        self.assertGreater(m_after, 0.95)

    def test_refine_homography_is_monotonic_on_already_aligned_image(self) -> None:
        ref = _make_bead_field(size=64, seed=5)
        h_init = np.eye(3, dtype=np.float64)
        m_before, p_before, _ = evaluate_homography(ref, ref, h_init)
        _, m_after, p_after, _ = refine_homography(ref, ref, h_init, maxiter=20)
        self.assertGreaterEqual(
            registration_score(m_after, p_after),
            registration_score(m_before, p_before) - 1e-9,
        )

    def test_optimize_quadrant_alignment_selects_best_grid_and_refines(self) -> None:
        ref = _make_bead_field(size=64, seed=9)
        shifts = [(1.8, -1.2), (-1.5, 1.4), (1.1, 1.6)]
        quads = [ref]
        for tx, ty in shifts:
            h_inv = np.array([[1, 0, -tx], [0, 1, -ty], [0, 0, 1]], dtype=float)
            quads.append(_warp_perspective_image(ref, h_inv, ref.shape))

        centers = np.array([[32, 32], [96, 32], [96, 96], [32, 96]], dtype=np.int32)

        def _fake_sift_align(
            quadrant_images,
            beads_stem,
            radius,
            centers,
            contrast_threshold,
            sigma,
            refine=False,
        ):
            # Simulate ct=0.04, sigma=1.6 giving slightly noisy homographies
            # and other pairs giving worse homographies
            err = 0.6 if (contrast_threshold == 0.04 and sigma == 1.6) else 3.5
            hs, ms, ps = [], [], []
            for q_idx, (tx, ty) in enumerate(shifts):
                h = np.array(
                    [[1, 0, tx - err], [0, 1, ty + err], [0, 0, 1]], dtype=float
                )
                m, p, _ = evaluate_homography(quadrant_images[q_idx + 1], ref, h)
                hs.append(h)
                ms.append(m)
                ps.append(p)
            return AlignmentResult(
                registration={
                    "name_beads": beads_stem,
                    "radius": radius,
                    "centers": centers,
                    "homographies": hs,
                },
                overlay_images=[],
                manders=ms,
                pearson=ps,
                contrast_threshold=contrast_threshold,
                sigma=sigma,
            )

        progress_log = []
        with patch(
            "pypolar.core.registration.compute_quadrant_alignment",
            side_effect=_fake_sift_align,
        ):
            result = optimize_quadrant_alignment(
                quads,
                beads_stem="beads_test",
                radius=32,
                centers=centers,
                contrast_grid=(0.02, 0.04),
                sigma_grid=(1.2, 1.6),
                refine_homographies=True,
                progress_callback=lambda c, t, msg: progress_log.append((c, t)),
            )

        self.assertEqual(result.contrast_threshold, 0.04)
        self.assertEqual(result.sigma, 1.6)
        self.assertTrue(result.refined)
        self.assertEqual(len(result.overlay_images), 4)
        self.assertEqual(len(result.history), 4)
        self.assertGreater(len(progress_log), 4)
        self.assertGreater(min(result.pearson), 0.95)
        self.assertGreater(min(result.manders), 0.95)

    def test_find_whitelight_file_case_insensitive_substring(self) -> None:
        import tempfile
        from pathlib import Path
        from pypolar.core.registration import find_whitelight_file

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertIsNone(find_whitelight_file(folder))

            # Hidden file and non-TIFF should be ignored
            (folder / "._whitelight.tif").write_bytes(b"")
            (folder / "whitelight.png").write_bytes(b"")
            self.assertIsNone(find_whitelight_file(folder))

            # Mixed-case substring match with uppercase extension
            mixed = folder / "2026_Sample_WhiteLight_cam1.TIF"
            mixed.write_bytes(b"")
            self.assertEqual(find_whitelight_file(folder), mixed)

            # Exclude skips the specified path (e.g. beads file itself)
            self.assertIsNone(find_whitelight_file(folder, exclude=mixed))

            # Exact stem match (any case) takes priority over longer names
            exact = folder / "WHITELIGHT.tiff"
            exact.write_bytes(b"")
            self.assertEqual(find_whitelight_file(folder), exact)

    def test_registration_error_reports_specific_reasons(self) -> None:
        import tempfile
        from pathlib import Path
        from PIL import Image
        from pypolar.core.models import Stack
        from pypolar.core.registration import (
            RegistrationError,
            compute_quadrant_alignment,
            extract_bead_quadrants,
            format_registration_error,
            optimize_quadrant_alignment,
        )

        # 1. Blank reference quadrant -> explains 0 SIFT keypoints in UL
        blank_quads = [np.zeros((64, 64), dtype=np.uint8) for _ in range(4)]
        centers = np.array([[32, 32], [96, 32], [96, 96], [32, 96]], dtype=np.int32)
        with self.assertRaises(RegistrationError) as ctx:
            compute_quadrant_alignment(
                blank_quads,
                beads_stem="blank_beads",
                radius=32,
                centers=centers,
                contrast_threshold=0.04,
                sigma=1.6,
            )
        msg = format_registration_error(ctx.exception)
        self.assertIn("UL", msg)
        self.assertIn("0 SIFT keypoints", msg)
        self.assertIn("Reason(s):", msg)

        # 2. Valid UL but blank UR/LR/LL -> lists all failing quadrants
        ref_quad = _make_bead_field(size=96)
        mixed_quads = [
            ref_quad,
            np.zeros_like(ref_quad),
            np.zeros_like(ref_quad),
            np.zeros_like(ref_quad),
        ]
        with self.assertRaises(RegistrationError) as ctx2:
            compute_quadrant_alignment(
                mixed_quads,
                beads_stem="partial_beads",
                radius=48,
                centers=centers,
                contrast_threshold=0.02,
                sigma=1.6,
            )
        msg2 = format_registration_error(ctx2.exception)
        for q_name in ("UR", "LR", "LL"):
            self.assertIn(f"Quadrant {q_name}", msg2)

        # 3. Optimization failure summarizes missing quadrants and grid reasons
        with self.assertRaises(RegistrationError) as ctx3:
            optimize_quadrant_alignment(
                blank_quads,
                beads_stem="blank_beads",
                radius=32,
                centers=centers,
                contrast_grid=(0.02, 0.04),
                sigma_grid=(1.2,),
                refine_homographies=False,
            )
        msg3 = format_registration_error(ctx3.exception)
        self.assertIn("UR, LR, LL", msg3)
        self.assertIn("2 tested", msg3)

        # 4. Whitelight dimension mismatch & <4 contours explain exact reason
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            wl_mismatch = folder / "whitelight_wrong_size.tif"
            Image.fromarray(np.zeros((32, 32), dtype=np.uint8)).save(wl_mismatch)
            stack = Stack(folder / "beads.tif")
            stack.values = np.full((4, 64, 64), 100, dtype=np.uint16)
            stack.nangle, stack.height, stack.width = stack.values.shape
            with self.assertRaises(RegistrationError) as ctx4:
                extract_bead_quadrants(stack, wl_mismatch)
            self.assertIn("64 × 64", str(ctx4.exception))
            self.assertIn("32 × 32", str(ctx4.exception))

            wl_blank = folder / "whitelight_blank.tif"
            Image.fromarray(np.zeros((64, 64), dtype=np.uint8)).save(wl_blank)
            with self.assertRaises(RegistrationError) as ctx5:
                extract_bead_quadrants(stack, wl_blank)
            self.assertIn("found 0", str(ctx5.exception))


if __name__ == "__main__":
    unittest.main()
