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

    def test_extract_bead_quadrants_preserves_bright_beads_without_uint8_overflow(self) -> None:
        import tempfile
        from pathlib import Path
        from PIL import Image
        from pypolar.core.models import Stack
        from pypolar.core.registration import extract_bead_quadrants

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            # 512x512 image with 4 circular whitelight apertures (radius=90 -> >200 CHAIN_APPROX_SIMPLE points)
            wl = np.zeros((512, 512), dtype=np.uint8)
            centers = [(128, 128), (384, 128), (384, 384), (128, 384)]
            yy, xx = np.ogrid[:512, :512]
            for cx, cy in centers:
                wl[(xx - cx) ** 2 + (yy - cy) ** 2 <= 90**2] = 255
            wl_path = folder / "whitelight.tif"
            Image.fromarray(wl).save(wl_path)

            # Bright beads (peak=1000) on dim background (10) in each quadrant
            beads = np.full((4, 512, 512), 10, dtype=np.uint16)
            for cx, cy in centers:
                beads[:, cy - 3 : cy + 4, cx - 3 : cx + 4] = 1000
            stack = Stack(folder / "beads.tif")
            stack.values = beads
            stack.nangle, stack.height, stack.width = beads.shape

            quads, radius, _centers = extract_bead_quadrants(stack, wl_path)
            self.assertEqual(len(quads), 4)
            self.assertGreater(radius, 0)
            for q in quads:
                # Peak bead intensity must stay bright (255), NOT overflow to 1
                self.assertEqual(int(np.amax(q)), 255)
                self.assertEqual(int(q[0, 0]), 0)

    def test_slice_4polar_stack_pads_border_clipped_quadrant_and_16bit_whitelight(self) -> None:
        import tempfile
        from pathlib import Path
        import tifffile
        from pypolar.core.models import Stack
        from pypolar.core.registration import (
            extract_bead_quadrants,
            slice_4polar_stack,
        )

        # 1. Border-clipped quadrant 0 in slice_4polar_stack should pad cleanly
        stack = Stack(Path("/tmp/border_4polar.tif"))
        stack.values = np.ones((1, 64, 64), dtype=np.float32) * 100.0
        stack.nangle, stack.height, stack.width = stack.values.shape
        reg = {
            "radius": 20,
            "centers": np.array([[10, 10], [45, 10], [45, 45], [10, 45]], dtype=np.int32),
            "homographies": [np.eye(3), np.eye(3), np.eye(3)],
        }
        sliced = slice_4polar_stack(stack, reg, (0, 1, 2, 3))
        self.assertEqual(sliced.values.shape, (4, 40, 40))

        # 2. 16-bit whitelight image should load cleanly via tifffile
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            wl16 = np.zeros((512, 512), dtype=np.uint16)
            centers = [(128, 128), (384, 128), (384, 384), (128, 384)]
            yy, xx = np.ogrid[:512, :512]
            for cx, cy in centers:
                wl16[(xx - cx) ** 2 + (yy - cy) ** 2 <= 90**2] = 40000
            wl_path = folder / "whitelight_16bit.tif"
            tifffile.imwrite(wl_path, wl16)

            beads = np.full((2, 512, 512), 20, dtype=np.uint16)
            for cx, cy in centers:
                beads[:, cy - 3 : cy + 4, cx - 3 : cx + 4] = 2000
            bstack = Stack(folder / "beads.tif")
            bstack.values = beads
            bstack.nangle, bstack.height, bstack.width = beads.shape
            quads, radius, _ = extract_bead_quadrants(bstack, wl_path)
            self.assertEqual(len(quads), 4)
            self.assertGreater(radius, 0)

    def test_registration_quality_dialog_bottom_row_has_only_buttons(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QLabel, QPushButton

        from pypolar.ui.dialogs import RegistrationQualityDialog

        QApplication.instance() or QApplication([])
        overlays = [np.zeros((16, 16, 3), dtype=np.uint8) for _ in range(4)]
        dlg = RegistrationQualityDialog(
            beads_stem="sample_beads",
            message="Registration quality check",
            overlay_images=overlays,
            manders=[0.95, 0.94, 0.96, 0.95],
            pearson=[0.97, 0.96, 0.98, 0.97],
        )
        try:
            footer_labels = dlg._footer.findChildren(QLabel)
            self.assertEqual(len(footer_labels), 1)
            self.assertEqual(footer_labels[0].text(), "Registration quality check")
            for lbl in footer_labels:
                self.assertNotIn("Tip:", lbl.text())
            btns = [b.text() for b in dlg._footer.findChildren(QPushButton)]
            self.assertEqual(btns, ["Validate", "Save", "Optimize", "Change", "Cancel"])
        finally:
            dlg.close()

    def test_4polar_registration_button_guard_and_batch_prompt_wording(self) -> None:
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            win.show()
            app.processEvents()

            # Registration button hidden for non-4POLAR methods
            for m in ("1PF", "CARS", "SRS", "SHG", "2PF"):
                win._update_calibration_card(m)
                self.assertTrue(win.registration_btn.isHidden())
                self.assertFalse(win.registration_btn.isEnabled())

            # Visible & enabled for 4POLAR 2D and 4POLAR 3D
            calls: list = []

            def _fake_prompt(_parent, message="", button_labels=(), **kwargs):
                calls.append((kwargs.get("title"), message, tuple(button_labels)))
                return "Cancel"

            with patch("pypolar.ui.app.prompt_action", side_effect=_fake_prompt):
                for m in ("4POLAR 2D", "4POLAR 3D"):
                    win.method_combo.setCurrentText(m)
                    app.processEvents()
                    self.assertFalse(win.registration_btn.isHidden())
                    self.assertTrue(win.registration_btn.isEnabled())
                    self.assertEqual(calls[-1][0], "4POLAR Registration")
                    self.assertEqual(calls[-1][2], ("Perform", "Load", "Cancel"))
                    method_prompt = calls[-1]

                    # Clicking the card's Perform Registration button opens the exact same window
                    win.registration_btn.click()
                    app.processEvents()
                    self.assertEqual(calls[-1], method_prompt)

                # Pressing Run Analysis in 4POLAR mode without registration requests registration first
                win.registration = {}
                prev_len = len(calls)
                win.analysis_callback()
                self.assertEqual(len(calls), prev_len + 1)
                self.assertEqual(calls[-1][0], "4POLAR Registration")
                self.assertEqual(calls[-1][2], ("Perform", "Load", "Cancel"))
                self.assertIn("requires a registration", calls[-1][1])
                self.assertIsNone(win._analysis_worker)

                # Dragging & dropping a TIFF file or folder in 4POLAR mode without registration
                # requests registration, keeps 4POLAR selected (does NOT revert to 1PF), and aborts drop
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_dir = Path(tmp)
                    tif_a = tmp_dir / "sample_a.tif"
                    tif_b = tmp_dir / "sample_b.tif"
                    tif_a.write_bytes(b"")
                    tif_b.write_bytes(b"")
                    for drop_paths in ([tif_a], [tmp_dir], [tif_a, tif_b]):
                        win.method_combo.blockSignals(True)
                        win.method_combo.setCurrentText("4POLAR 2D")
                        win.method_combo.blockSignals(False)
                        win.registration = {}
                        before = len(calls)
                        win.handle_dropped_paths(drop_paths)
                        self.assertEqual(len(calls), before + 1)
                        self.assertEqual(calls[-1][0], "4POLAR Registration")
                        self.assertEqual(calls[-1][2], ("Perform", "Load", "Cancel"))
                        self.assertEqual(win.method_combo.currentText(), "4POLAR 2D")
                        self.assertFalse(hasattr(win, "stack"))
                        self.assertEqual(win.filelist, [])

                # Batch Mask & Batch ROI prompts omit '(or apply a single ...)'
                win.open_mode = "Open folder"
                win.filelist = [Path("a.tif"), Path("b.tif")]
                win.option_combo.setEnabled(True)
                for mode_name, expected_title in (
                    ("Mask", "Batch Mask Selection"),
                    ("ROI", "Batch ROI Selection"),
                ):
                    idx = win.option_combo.findText(mode_name)
                    win.option_combo.setCurrentIndex(idx)
                    win._on_option_activated(idx)
                    self.assertEqual(calls[-1][0], expected_title)
                    self.assertNotIn("or apply a single", calls[-1][1].lower())
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
