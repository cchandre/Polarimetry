"""Regression and feature tests for the v3.0.1 full codebase audit (P0–P3)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import pickle
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import joblib
import matplotlib.pyplot as plt
import numpy as np
import scipy.io
import tifffile

os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.fonts=false")

from pypolar.core.analysis import AnalysisParams, compute_fields
from pypolar.core.calibration import Calibration
from pypolar.core.math_utils import find_matches
from pypolar.core.models import DataStack, Stack
from pypolar.core.registration import (
    evaluate_homography,
    refine_homography,
    slice_4polar_stack,
)
from pypolar.io.readers import (
    load_registration,
    load_rois_from_file,
    load_tiff_stack,
)
from pypolar.io.writers import (
    append_stats_excel,
    merge_csv_files,
    merge_mat_files,
    save_registration,
    save_rois_pyroi,
    save_stack_mat,
)
from pypolar.plotting.colorbar import ColorbarSpec, build_colorbar_figure
from pypolar.plotting.figures import PlotOptions, apply_scale_bar, plot_composite
from pypolar.plotting.links import FigureLinkManager


def _make_shg_stack_file(path: Path, *, rho_deg: float = 35.0, nangle: int = 18, size: int = 16) -> Path:
    alphas = -np.linspace(0.0, 180.0, nangle, endpoint=False)
    signal = (
        800.0
        + 320.0 * np.cos(2.0 * np.deg2rad(alphas - rho_deg))
        + 80.0 * np.cos(4.0 * np.deg2rad(alphas - rho_deg))
    )
    arr = np.full((nangle, size, size), 15.0, dtype=np.float32)
    for k in range(nangle):
        arr[k, 2 : size - 2, 2 : size - 2] = signal[k]
    tifffile.imwrite(str(path), arr)
    return path


class TestAuditV301CoreAndIO(unittest.TestCase):
    def test_exact_noisefree_harmonic_fit_accepted_and_float32_fields(self) -> None:
        nangle, size = 18, 12
        alphas = -np.linspace(0.0, 180.0, nangle, endpoint=False)
        rho_deg = 40.0
        signal = (
            1000.0
            + 400.0 * np.cos(2.0 * np.deg2rad(alphas - rho_deg))
            + 100.0 * np.cos(4.0 * np.deg2rad(alphas - rho_deg))
        )
        stack = Stack(Path("/tmp/exact_fit.tif"))
        stack.nangle, stack.height, stack.width = nangle, size, size
        stack.values = np.broadcast_to(signal[:, None, None], (nangle, size, size)).copy()
        stack.intensity = stack.get_intensity(dark=0.0)

        ds = DataStack(stack)
        ds.method = "SHG"
        mask = np.ones((size, size), dtype=bool)
        compute_fields(stack.values, ds, mask, method="SHG")

        # Noise-free chi2 == 0 must NOT be rejected
        self.assertTrue(np.isfinite(ds.vars[0].values[size // 2, size // 2]))
        self.assertAlmostEqual(float(ds.vars[0].values[size // 2, size // 2]), rho_deg, delta=0.5)
        # Memory optimization: field, field_fit, chi2 stored as float32
        self.assertEqual(ds.field.dtype, np.float32)
        self.assertEqual(ds.field_fit.dtype, np.float32)
        self.assertEqual(ds.chi2.dtype, np.float32)

    def test_4polar_zero_intensity_emits_no_runtime_warnings(self) -> None:
        size = 10
        stack = Stack(Path("/tmp/zero_4polar.tif"))
        stack.nangle, stack.height, stack.width = 4, size, size
        stack.values = np.zeros((4, size, size), dtype=float)
        stack.values[:, 3:7, 3:7] = np.array([100.0, 80.0, 60.0, 80.0])[:, None, None]
        stack.intensity = stack.get_intensity(dark=0.0)

        ds = DataStack(stack)
        ds.method = "4POLAR 3D"
        mask = np.ones((size, size), dtype=bool)
        cal = Calibration("4POLAR 3D", interactive=False)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            compute_fields(stack.values, ds, mask, method="4POLAR 3D", calibration=cal)
        runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        self.assertEqual(runtime_warns, [])

    def test_tiff_3_and_4_angle_monochrome_vs_true_rgb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 3-angle monochrome stack must stay nangle=3
            p3 = root / "mono3.tif"
            tifffile.imwrite(str(p3), np.ones((3, 12, 12), dtype=np.uint16), photometric="minisblack")
            st3 = load_tiff_stack(p3)
            self.assertEqual(st3.values.shape, (3, 12, 12))
            self.assertEqual(st3.nangle, 3)

            # 4-angle monochrome stack must stay nangle=4
            p4 = root / "mono4.tif"
            tifffile.imwrite(str(p4), np.ones((4, 12, 12), dtype=np.uint16), photometric="minisblack")
            st4 = load_tiff_stack(p4)
            self.assertEqual(st4.values.shape, (4, 12, 12))
            self.assertEqual(st4.nangle, 4)

            # True single-page RGB image must collapse to 1 grayscale frame
            prgb = root / "rgb.tif"
            rgb = np.full((12, 14, 3), 100, dtype=np.uint8)
            tifffile.imwrite(str(prgb), rgb, photometric="rgb")
            strgb = load_tiff_stack(prgb)
            self.assertEqual(strgb.values.shape, (1, 12, 14))
            self.assertEqual(strgb.nangle, 1)

    def test_pyroi_json_format_and_legacy_pickle_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rois = [
                {
                    "indx": 1,
                    "label": (5.0, 6.0),
                    "vertices": np.array([[1.0, 9.0, 9.0, 1.0], [2.0, 2.0, 8.0, 8.0]]),
                    "ilow": "12",
                    "select": True,
                    "shape": "Rectangle",
                    "angle": 15.0,
                }
            ]
            new_path = root / "sample.pyroi"
            save_rois_pyroi(rois, new_path)
            payload = json.loads(new_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["format"], "pypolar-pyroi")
            loaded = load_rois_from_file(new_path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["indx"], 1)
            self.assertEqual(loaded[0]["shape"], "Rectangle")
            np.testing.assert_allclose(loaded[0]["vertices"], rois[0]["vertices"])

            # Legacy pickle file still loads cleanly
            legacy_path = root / "legacy.pyroi"
            legacy_path.write_bytes(pickle.dumps(rois))
            loaded_legacy = load_rois_from_file(legacy_path)
            self.assertEqual(len(loaded_legacy), 1)
            np.testing.assert_allclose(loaded_legacy[0]["vertices"], rois[0]["vertices"])

    def test_pyreg_zip_format_and_legacy_joblib_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = {
                "name_beads": "beads_sample",
                "radius": 24,
                "centers": np.array([[30, 30], [90, 30], [90, 90], [30, 90]], dtype=np.int32),
                "homographies": [np.eye(3, dtype=np.float64) for _ in range(3)],
                "contrast_threshold": 0.04,
                "sigma": 1.6,
            }
            zip_path = root / "new.pyreg"
            save_registration(reg, zip_path)
            self.assertTrue(zipfile.is_zipfile(zip_path))
            loaded = load_registration(zip_path)
            self.assertEqual(loaded["name_beads"], "beads_sample")
            self.assertEqual(loaded["radius"], 24)
            np.testing.assert_array_equal(loaded["centers"], reg["centers"])
            self.assertEqual(len(loaded["homographies"]), 3)

            legacy_path = root / "legacy.pyreg"
            joblib.dump(reg, str(legacy_path))
            loaded_legacy = load_registration(legacy_path)
            self.assertEqual(loaded_legacy["name_beads"], "beads_sample")

    def test_writers_excel_empty_rois_uint32_mat_and_corrupt_merge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tif = _make_shg_stack_file(root / "sample.tif")
            st = load_tiff_stack(tif)
            ds = DataStack(st)
            ds.method = "SHG"
            mask = np.ones((st.height, st.width), dtype=bool)
            compute_fields(st.values, ds, mask, method="SHG")
            roi_map = np.ones((st.height, st.width), dtype=int)
            params = AnalysisParams(method="SHG")

            # per_roi=True with zero selected ROIs must fall back to 'all'
            xlsx = root / "stats.xlsx"
            append_stats_excel(xlsx, "sample", ds, roi_map, params, per_roi=True)
            import openpyxl

            wb = openpyxl.load_workbook(xlsx)
            ws = wb.active
            self.assertGreaterEqual(ws.max_row, 2)
            self.assertEqual(ws.cell(row=2, column=2).value, "all")

            # save_stack_mat uses uint32 for X and Y
            mat_path = save_stack_mat(ds, roi_map, "SHG", roi=None)
            self.assertIsNotNone(mat_path)
            assert mat_path is not None
            mat_data = scipy.io.loadmat(str(mat_path))
            self.assertEqual(mat_data["X"].dtype, np.uint32)
            self.assertEqual(mat_data["Y"].dtype, np.uint32)

            # Corrupt .mat and .csv files are skipped gracefully during merge
            (root / "corrupt_PyPOLAR.mat").write_bytes(b"not a mat file")
            with self.assertLogs("pypolar.io.writers", level="WARNING") as mat_logs:
                merged_mat = merge_mat_files(root, "SHG")
            self.assertIsNotNone(merged_mat)
            self.assertTrue(any("corrupt_PyPOLAR.mat" in msg for msg in mat_logs.output))

            good_csv = root / "good_PyPOLAR.csv"
            good_csv.write_text("X,Y,Rho\n1,2,35.0\n", encoding="utf-8")
            bad_csv = root / "bad_PyPOLAR.csv"
            bad_csv.write_bytes(b"\xff\xfe\x00\x00")
            with self.assertLogs("pypolar.io.writers", level="WARNING") as csv_logs:
                merged_csv = merge_csv_files(root)
            self.assertIsNotNone(merged_csv)
            self.assertTrue(any("bad_PyPOLAR.csv" in msg for msg in csv_logs.output))

    def test_registration_cancellation_validation_and_cdist_matches(self) -> None:
        # find_matches uses cdist and matches identical points exactly
        pts_a = np.array([[10.0, 20.0], [50.0, 60.0], [80.0, 15.0]])
        pts_b = np.array([[50.5, 60.2], [80.1, 14.9], [10.2, 20.1]])
        ma, mb = find_matches(pts_a, pts_b)
        self.assertEqual(len(ma), 3)
        self.assertEqual(len(mb), 3)

        # refine_homography respects should_cancel immediately
        ref = np.zeros((32, 32), dtype=np.uint8)
        ref[8:16, 8:16] = 200
        h0 = np.eye(3, dtype=float)
        h_out, m_out, p_out, _ = refine_homography(
            ref, ref, h0, should_cancel=lambda: True
        )
        np.testing.assert_allclose(h_out, h0)
        self.assertGreater(m_out, 0.99)
        self.assertGreater(p_out, 0.99)

        # slice_4polar_stack validates centers and homographies shapes
        st = Stack(Path("/tmp/fake4p.tif"))
        st.values = np.ones((1, 64, 64), dtype=float)
        st.nangle, st.height, st.width = 1, 64, 64
        with self.assertRaises(ValueError):
            slice_4polar_stack(
                st,
                {"centers": np.zeros((3, 2)), "radius": 8, "homographies": [np.eye(3)] * 3},
                (0, 1, 2, 3),
            )
        with self.assertRaises(ValueError):
            slice_4polar_stack(
                st,
                {"centers": np.full((4, 2), 20), "radius": 8, "homographies": [np.eye(3)] * 2},
                (0, 1, 2, 3),
            )

    def test_colorbar_rejects_inverted_or_equal_bounds(self) -> None:
        with self.assertRaises(ValueError):
            build_colorbar_figure(ColorbarSpec(variable="Psi", value_range=(100.0, 50.0)))
        with self.assertRaises(ValueError):
            build_colorbar_figure(ColorbarSpec(variable="Psi", value_range=(50.0, 50.0)))

    def test_cli_4polar_no_frozen_error_continue_on_error_and_figures(self) -> None:
        from pypolar.cli import run_cli

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. 4POLAR CLI run (verifies FrozenInstanceError fix)
            img4p = np.full((1, 64, 64), 200.0, dtype=np.float32)
            p4p = root / "sample4p.tif"
            tifffile.imwrite(str(p4p), img4p)
            reg_path = root / "sample.pyreg"
            save_registration(
                {
                    "name_beads": "beads",
                    "radius": 10,
                    "centers": np.array([[16, 16], [48, 16], [48, 48], [16, 48]], dtype=np.int32),
                    "homographies": [np.eye(3, dtype=np.float64) for _ in range(3)],
                },
                reg_path,
            )
            rc_4p = run_cli(
                [
                    "--batch",
                    str(p4p),
                    "--method",
                    "4POLAR 2D",
                    "--registration",
                    str(reg_path),
                    "--csv",
                    "--quiet",
                ]
            )
            self.assertEqual(rc_4p, 0)
            self.assertTrue((root / "sample4p.csv").is_file())

            # 2. Folder with one valid SHG stack + one corrupt TIFF using --continue-on-error and --figures
            batch_dir = root / "batch"
            batch_dir.mkdir()
            _make_shg_stack_file(batch_dir / "good.tif")
            (batch_dir / "corrupt.tif").write_bytes(b"not a valid tiff")
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_batch = run_cli(
                    [
                        "--batch",
                        str(batch_dir),
                        "--method",
                        "SHG",
                        "--csv",
                        "--continue-on-error",
                        "--figures",
                        "composite",
                        "intensity",
                        "--figure-format",
                        ".pyfig",
                        "--quiet",
                    ]
                )
            # Returns 1 because one stack failed, yet good.tif was analyzed and figures saved
            self.assertEqual(rc_batch, 1)
            self.assertIn("corrupt.tif", err_buf.getvalue())
            self.assertTrue((batch_dir / "good.csv").is_file())
            self.assertTrue((batch_dir / "good_RhoComposite.pyfig").is_file())
            self.assertTrue((batch_dir / "good_Intensity.pyfig").is_file())

    def test_scale_bar_auto_updates_on_zoom_and_linked_figures(self) -> None:
        links = FigureLinkManager(enabled=True)
        fig1, ax1 = plt.subplots()
        fig2, ax2 = plt.subplots()
        try:
            ax1.imshow(np.zeros((100, 100)))
            ax2.imshow(np.zeros((100, 100)))
            links.register(("test_group",), ax1)
            links.register(("test_group",), ax2)

            sb1 = apply_scale_bar(ax1, show=True, pixel_size_nm=100.0, length_um=0.0)
            sb2 = apply_scale_bar(ax2, show=True, pixel_size_nm=100.0, length_um=0.0)
            self.assertIsNotNone(sb1)
            self.assertIsNotNone(sb2)
            assert sb1 is not None and sb2 is not None
            label_before = sb1.txt_label._text.get_text()

            # Zoom in 5x on ax1 -> both ax1 and linked ax2 update their scale bar automatically
            ax1.set_xlim(20.0, 40.0)
            sb1_after = getattr(ax1, "_pypolar_scalebar", None)
            sb2_after = getattr(ax2, "_pypolar_scalebar", None)
            self.assertIsNotNone(sb1_after)
            self.assertIsNotNone(sb2_after)
            assert sb1_after is not None and sb2_after is not None
            self.assertNotEqual(sb1_after.txt_label._text.get_text(), label_before)
            self.assertEqual(
                sb1_after.txt_label._text.get_text(),
                sb2_after.txt_label._text.get_text(),
            )

            # Disabling cleanly removes artist and disconnects callback
            apply_scale_bar(ax1, show=False, pixel_size_nm=100.0)
            self.assertIsNone(getattr(ax1, "_pypolar_scalebar", None))
            self.assertFalse(getattr(ax1, "_pypolar_scalebar_cids", None))
        finally:
            plt.close(fig1)
            plt.close(fig2)


class TestAuditV301UIAndArchitecture(unittest.TestCase):
    def test_output_toolbar_layout_tools_without_copy_or_pin(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.plotting.toolbar import PyPOLARCanvasWidget, PyPOLAROutputToolbar
        from pypolar.ui.results_panel import UndockedFigureWindow
        from pypolar.ui.widgets import IconRegistry

        QApplication.instance() or QApplication([])
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        cw = PyPOLARCanvasWidget(fig, tab_title="Test Fig", include_layout_tools=True)
        win = UndockedFigureWindow(fig, cw, "Test Fig", icons=IconRegistry())
        try:
            self.assertIsInstance(cw.toolbar, PyPOLAROutputToolbar)
            for key in ("configure_subplots", "edit_parameters", "save_figure"):
                self.assertIn(key, cw.toolbar._actions)
            self.assertNotIn("copy_figure", cw.toolbar._actions)
            self.assertFalse(hasattr(win, "pin_btn"))
            self.assertIsNotNone(win.redock_btn)
            assert win.redock_btn is not None
            self.assertEqual(win.redock_btn.text(), "")
            self.assertFalse(win.redock_btn.icon().isNull())
            self.assertIn("Redock", win.redock_btn.toolTip())
        finally:
            win.close()
            plt.close(fig)

    def test_roi_manager_save_rois_dialog_writes_json_pyroi(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.roi_manager import ROIManager
        from pypolar.ui.widgets import IconRegistry

        QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "saved.pyroi"
            rois = [
                {
                    "indx": 1,
                    "label": (4.0, 4.0),
                    "vertices": np.array([[0.0, 8.0, 8.0, 0.0], [0.0, 0.0, 8.0, 8.0]]),
                    "ilow": "0",
                    "select": True,
                }
            ]
            mgr = ROIManager(rois=rois, icons=IconRegistry(), initial_dir=Path(tmp))
            try:
                with patch(
                    "pypolar.ui.roi_manager.QFileDialog.getSaveFileName",
                    return_value=(str(out_path), "PyPOLAR ROI (*.pyroi)"),
                ):
                    mgr.save_rois()
                self.assertTrue(out_path.is_file())
                data = json.loads(out_path.read_text(encoding="utf-8"))
                self.assertEqual(data["format"], "pypolar-pyroi")
            finally:
                mgr.close()

    def test_app_folder_batch_preserves_datastack_caps_figures_and_mixins(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        import pypolar.config as cfg
        from pypolar.ui.app import MAX_BATCH_DOCKED_FIGURES, Polarimetry
        from pypolar.ui.edge_mixin import EdgeDetectionMixin
        from pypolar.ui.figure_actions_mixin import FigureActionsMixin
        from pypolar.ui.live_fit_mixin import LiveFitMixin

        QApplication.instance() or QApplication([])
        # P3 dead-code & architecture checks
        self.assertFalse(hasattr(cfg, "URL_COLORBAR_NOTEBOOK"))
        self.assertFalse(hasattr(Polarimetry, "analyze_stack"))
        self.assertFalse(hasattr(Polarimetry, "_save_all_outputs"))
        self.assertTrue(issubclass(Polarimetry, EdgeDetectionMixin))
        self.assertTrue(issubclass(Polarimetry, FigureActionsMixin))
        self.assertTrue(issubclass(Polarimetry, LiveFitMixin))

        win = Polarimetry()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tif = _make_shg_stack_file(Path(tmp) / "batch_last.tif")
                st = load_tiff_stack(tif)
                ds = DataStack(st)
                ds.method = "SHG"
                compute_fields(st.values, ds, np.ones((st.height, st.width), dtype=bool), method="SHG")

                # P0 #3: _on_analysis_finished must preserve computed datastack.vars after folder batch
                win.datastack = ds
                win.filelist = [tif]
                win._batch_is_folder = True
                win._batch_errors = []
                with patch("pypolar.ui.app.prompt_action", return_value="OK"):
                    win._on_analysis_finished(1, 1, False)
                self.assertIs(win.datastack, ds)
                self.assertTrue(bool(win.datastack.vars))
                self.assertTrue(np.isfinite(win.datastack.vars[0].values).any())

                # P2 #14: Batch UI figure cap prevents unbounded Qt canvases
                from matplotlib.figure import Figure

                win.dock_figures_checkbox.setChecked(True)
                win._sync_figures_tab(True)
                assert win.docked_figures_widget is not None
                win._batch_is_folder = True
                win._batch_docked_capped = False
                for idx in range(MAX_BATCH_DOCKED_FIGURES + 2):
                    if win._can_show_more_batch_figures():
                        f = Figure()
                        f.add_subplot(111)
                        win.docked_figures_widget.add_figure(f, f"Fig {idx}")
                self.assertTrue(win._batch_docked_capped)
                self.assertEqual(len(win.docked_figures_widget.figures), MAX_BATCH_DOCKED_FIGURES)
                win.close_all_figures()
        finally:
            win.close()


class TestAlgorithmicUpgrades(unittest.TestCase):
    def test_1pf_disk_interpolation_has_no_0_180_branch_cut_artifact(self) -> None:
        # Build a calibration table whose rho crosses the 0 / 180 deg branch cut at A2 = 0, B2 > 0
        grid = np.linspace(-1.0, 1.0, 41)
        b2, a2 = np.meshgrid(grid, grid, indexing="ij")
        rho_map = (np.rad2deg(np.arctan2(a2, b2)) / 2.0) % 180.0
        psi_map = np.full_like(rho_map, 60.0)
        calib = SimpleNamespace(
            xy=(grid, grid),
            RhoPsi=np.stack((rho_map, psi_map), axis=-1),
            name="seam_test",
        )

        # Signal with true rho = 179.9 deg (falls strictly between grid rows rho~177 deg and rho=0 deg!)
        # and rho = 0.2 deg: scalar interpolation averages 177 and 0 -> ~88.5 deg, whereas
        # (cos 2*rho, sin 2*rho) interpolation recovers ~179.9 deg with <1 deg error.
        nangle, size = 18, 6
        alphas = np.linspace(0.0, 180.0, nangle, endpoint=False)
        for rho_true in (179.9, 0.2):
            mod = 1.0 + 0.52 * np.cos(2.0 * np.deg2rad(alphas - rho_true))
            field = 1000.0 * np.broadcast_to(mod[:, None, None], (nangle, size, size)).copy()
            st = Stack(Path("/tmp/seam.tif"))
            st.nangle, st.height, st.width = nangle, size, size
            st.values = field
            st.intensity = np.sum(field, axis=0)
            ds = DataStack(st)
            compute_fields(
                field,
                ds,
                np.ones((size, size), dtype=bool),
                method="1PF",
                polar_dir="counterclockwise",
                calibration=calib,
            )
            rho_est = float(ds.get_var("Rho").values[size // 2, size // 2])
            circ_err = abs(((rho_est - rho_true + 90.0) % 180.0) - 90.0)
            self.assertLess(circ_err, 1.5)

    def test_contour_edt_band_has_no_convex_gaps_and_closed_wrap_tangents(self) -> None:
        from pypolar.core.analysis import compute_contour_orientation_map, smooth_contours
        from pypolar.core.math_utils import angle_edge

        # Closed circular contour of radius 18 centered at (32, 32)
        theta = np.linspace(0.0, 2.0 * np.pi, 90, endpoint=False)
        pts = np.column_stack((32.0 + 18.0 * np.cos(theta), 32.0 + 18.0 * np.sin(theta)))
        smoothed = smooth_contours([pts], min_length=10, window_length=9)
        self.assertEqual(len(smoothed), 1)

        angles, normals = angle_edge(smoothed[0])
        # Closure point must have a valid unit normal (not zeroed out)
        self.assertAlmostEqual(float(np.linalg.norm(normals[-1])), 1.0, places=5)
        self.assertAlmostEqual(float(np.linalg.norm(normals[0])), 1.0, places=5)

        rho_ct, x_ct, y_ct = compute_contour_orientation_map(
            smoothed, shape=(64, 64), distance=2, layer_width=6
        )
        # Every pixel strictly inside the outer annulus (r in [21, 25]) must be filled with zero gaps
        yy, xx = np.indices((64, 64))
        dist_center = np.hypot(xx - 32.0, yy - 32.0)
        outer_ring = (dist_center >= 21.0) & (dist_center <= 25.0)
        self.assertTrue(np.all(np.isfinite(rho_ct[outer_ring])))
        self.assertTrue(np.all(np.isfinite(x_ct[outer_ring])))
        self.assertTrue(np.all(np.isfinite(y_ct[outer_ring])))

    def test_poisson_irls_gain_and_gaussian_bin_field(self) -> None:
        from pypolar.core.analysis import bin_field

        # Low-photon Poisson-noisy 1PF-like stack
        rng = np.random.default_rng(123)
        nangle, size = 18, 24
        alphas = np.linspace(0.0, 180.0, nangle, endpoint=False)
        rho_true = 42.0
        mean_signal = 35.0 * (1.0 + 0.75 * np.cos(2.0 * np.deg2rad(alphas - rho_true)))
        noisy = rng.poisson(
            np.broadcast_to(mean_signal[:, None, None], (nangle, size, size))
        ).astype(float)

        st = Stack(Path("/tmp/low_photon.tif"))
        st.nangle, st.height, st.width = nangle, size, size
        st.values = noisy
        st.intensity = np.sum(noisy, axis=0)

        ds_ols = DataStack(st)
        ds_irls = DataStack(st)
        mask = np.ones((size, size), dtype=bool)
        compute_fields(
            noisy, ds_ols, mask, method="SHG", polar_dir="counterclockwise", poisson_irls=False, gain=1.0
        )
        compute_fields(
            noisy, ds_irls, mask, method="SHG", polar_dir="counterclockwise", poisson_irls=True, gain=2.0
        )
        self.assertTrue(np.isfinite(ds_irls.get_var("Rho").values).any())
        # Gain=2.0 doubles chi2 relative to gain=1.0 on identical fit
        ds_g1 = DataStack(st)
        ds_g2 = DataStack(st)
        compute_fields(noisy, ds_g1, mask, method="SHG", polar_dir="counterclockwise", gain=1.0)
        compute_fields(noisy, ds_g2, mask, method="SHG", polar_dir="counterclockwise", gain=2.0)
        both = np.isfinite(ds_g1.chi2) & np.isfinite(ds_g2.chi2)
        np.testing.assert_allclose(ds_g2.chi2[both], 2.0 * ds_g1.chi2[both], rtol=1e-5)

        # Gaussian spatial smoothing option works cleanly
        smoothed = bin_field(noisy, (3, 3), filter_mode="gaussian")
        self.assertEqual(smoothed.shape, noisy.shape)
        self.assertLess(float(np.std(smoothed)), float(np.std(noisy)))

    def test_dark_estimator_all_angles_median_and_circular_dispersion(self) -> None:
        from pypolar.core.math_utils import circular_resultant_length, circular_std

        # Polarized bright patch on frame 0 in cell (0,0), true dark background = 50 in cell (1,1)
        # with one hot pixel (5000) in the darkest cell -> median must still recover 50
        st = Stack(Path("/tmp/dark_test.tif"))
        st.values = np.full((4, 32, 32), 200.0, dtype=float)
        # Cell (0, 0): dark on frame 0 (40) but bright on frames 1..3 (400) -> mean 310
        st.values[0, :16, :16] = 40.0
        st.values[1:, :16, :16] = 400.0
        # Cell (1, 1): true dark background across all frames (50) with one hot pixel
        st.values[:, 16:, 16:] = 50.0
        st.values[0, 16, 16] = 5000.0
        st.nangle, st.height, st.width = st.values.shape
        self.assertAlmostEqual(st.compute_dark(size_cell=16), 50.0, places=6)

        # Circular resultant length and std
        self.assertAlmostEqual(circular_resultant_length(np.array([30.0, 30.0, 30.0])), 1.0, places=6)
        self.assertAlmostEqual(circular_std(np.array([30.0, 30.0, 30.0])), 0.0, places=6)
        # Orthogonal axial angles (0 and 90 deg) cancel completely -> R_bar == 0
        self.assertAlmostEqual(circular_resultant_length(np.array([0.0, 90.0])), 0.0, places=6)
        self.assertGreater(circular_std(np.array([0.0, 90.0])), 50.0)

    def test_4polar_large_shift_phase_corr_centered_perturb_and_cubic_warp(self) -> None:
        from pypolar.core.registration import (
            _estimate_coarse_shift,
            _perturb_homography,
            _warp_perspective_image,
        )

        # 1. Centered perturbation leaves center pixel invariant under pure scaling/rotation
        h_id = np.eye(3, dtype=np.float64)
        delta = np.array([0.0, 0.0, 2.0, -1.0, 1.0, 2.0, 0.0, 0.0])
        h_centered = _perturb_homography(h_id, delta, center=(50.0, 50.0))
        pt = h_centered @ np.array([50.0, 50.0, 1.0])
        np.testing.assert_allclose(pt[:2] / pt[2], [50.0, 50.0], atol=1e-9)

        # 2. Coarse phase cross-correlation detects a 16 px shift (> 10 px find_matches tol)
        yy, xx = np.mgrid[:96, :96]
        ref = np.zeros((96, 96), dtype=np.uint8)
        for bx, by in ((25, 25), (60, 28), (30, 62), (65, 65), (48, 45)):
            ref = np.maximum(ref, (255 * np.exp(-((xx - bx) ** 2 + (yy - by) ** 2) / 5.0)).astype(np.uint8))
        shift_true = (16.0, -12.0)  # im -> ref needs (+16, -12)
        h_inv = np.array([[1.0, 0.0, -shift_true[0]], [0.0, 1.0, -shift_true[1]], [0.0, 0.0, 1.0]])
        im_shifted = _warp_perspective_image(ref, h_inv, ref.shape)
        dx, dy = _estimate_coarse_shift(im_shifted, ref)
        self.assertAlmostEqual(dx, shift_true[0], delta=1.5)
        self.assertAlmostEqual(dy, shift_true[1], delta=1.5)

        # 3. Cubic warping preserves non-negativity on intensity inputs
        img_pos = np.zeros((32, 32), dtype=np.float32)
        img_pos[12:20, 12:20] = 100.0
        h_sub = np.array([[1.0, 0.0, 0.35], [0.0, 1.0, -0.25], [0.0, 0.0, 1.0]])
        warped_cubic = _warp_perspective_image(img_pos, h_sub, img_pos.shape, interpolation="cubic")
        self.assertGreaterEqual(float(np.min(warped_cubic)), 0.0)

    def test_extract_contours_deduplicates_canny_rings_and_unfolds_open_curves(self) -> None:
        import cv2
        from pypolar.core.analysis import extract_contours_from_binary

        # 1. Single 1-px Canny ring -> must yield 1 contour (not outer + inner duplicate)
        ring = np.zeros((128, 128), dtype=np.uint8)
        cv2.circle(ring, (64, 64), 30, 255, thickness=1)
        contours = extract_contours_from_binary(
            ring, min_length=20, window_length=9, is_canny=True
        )
        self.assertEqual(len(contours), 1)

        # 1b. 1-px Canny ring WITH an interior dangling spur -> odd-depth inner hole must still be dropped
        ring_spur = ring.copy()
        cv2.line(ring_spur, (34, 64), (58, 64), 255, thickness=1)
        spur_contours = extract_contours_from_binary(
            ring_spur, min_length=20, window_length=9, is_canny=True
        )
        self.assertEqual(len(spur_contours), 1)

        # 2. Concentric nested 1-px Canny rings (cell + nucleus) -> must yield 2 contours (not 4)
        nested = ring.copy()
        cv2.circle(nested, (64, 64), 12, 255, thickness=1)
        nested_contours = extract_contours_from_binary(
            nested, min_length=20, window_length=9, is_canny=True
        )
        self.assertEqual(len(nested_contours), 2)

        # 3. Open 1-px Canny arc (U-shape) -> unfolds to 1 single-pass open curve
        arc = np.zeros((128, 128), dtype=np.uint8)
        cv2.ellipse(arc, (64, 64), (25, 25), 0.0, 200.0, 340.0, 255, thickness=1)
        arc_pixels = int(np.count_nonzero(arc))
        arc_contours = extract_contours_from_binary(
            arc, min_length=20, window_length=9, is_canny=True
        )
        self.assertEqual(len(arc_contours), 1)
        self.assertLess(len(arc_contours[0]), int(1.3 * arc_pixels))
        end_dist = float(np.linalg.norm(arc_contours[0][0] - arc_contours[0][-1]))
        self.assertGreater(end_dist, 20.0)

        # 3b. Diagonal 2-px staircase open edge (where every pixel is unique -> n_unique == N)
        diag = np.zeros((128, 128), dtype=np.uint8)
        cv2.line(diag, (20, 20), (95, 95), 255, thickness=2)
        diag_contours = extract_contours_from_binary(
            diag, min_length=20, window_length=9, is_canny=True
        )
        self.assertEqual(len(diag_contours), 1)
        diag_end_dist = float(np.linalg.norm(diag_contours[0][0] - diag_contours[0][-1]))
        self.assertGreater(diag_end_dist, 80.0)

        # 4. Solid binary mask with a genuine interior hole (wall thickness 18 px) -> keeps both boundaries
        donut = np.zeros((128, 128), dtype=np.uint8)
        cv2.circle(donut, (64, 64), 40, 255, thickness=-1)
        cv2.circle(donut, (64, 64), 22, 0, thickness=-1)
        donut_contours = extract_contours_from_binary(
            donut, min_length=20, window_length=9, is_canny=False
        )
        self.assertEqual(len(donut_contours), 2)


class TestButtonActionsAudit(unittest.TestCase):
    def test_roi_manager_save_button_click_and_button_states(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.roi_manager import ROIManager
        from pypolar.ui.widgets import IconRegistry

        QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "clicked_save.pyroi"
            mgr = ROIManager(
                rois=[], icons=IconRegistry(), initial_dir=Path(tmp), has_stack=False
            )
            try:
                # Empty + no stack -> action buttons disabled
                self.assertFalse(mgr.save_button.isEnabled())
                self.assertFalse(mgr.export_imagej_button.isEnabled())
                self.assertFalse(mgr.delete_button.isEnabled())
                self.assertFalse(mgr.load_button.isEnabled())

                # Bind ROIs with stack loaded
                rois = [
                    {
                        "indx": 1,
                        "label": (4.0, 4.0),
                        "vertices": np.array([[0.0, 8.0, 8.0, 0.0], [0.0, 0.0, 8.0, 8.0]]),
                        "ILow": "0",
                        "select": True,
                    }
                ]
                mgr.set_context(rois, initial_dir=Path(tmp), has_stack=True)
                self.assertTrue(mgr.save_button.isEnabled())
                self.assertTrue(mgr.export_imagej_button.isEnabled())
                self.assertTrue(mgr.load_button.isEnabled())
                self.assertFalse(mgr.delete_button.isEnabled())

                # Actual Qt button click emits clicked(False); must NOT raise TypeError(Path(False))
                with patch(
                    "pypolar.ui.roi_manager.QFileDialog.getSaveFileName",
                    return_value=(str(out_path), "PyPOLAR ROI Set (*.pyroi)"),
                ):
                    mgr.save_button.click()
                self.assertTrue(out_path.is_file())
                payload = json.loads(out_path.read_text(encoding="utf-8"))
                self.assertEqual(payload["format"], "pypolar-pyroi")

                # Checking Delete enables delete_button; clicking deletes and disables buttons again
                del_cb = mgr._cell_checkbox(0, mgr.COL_DELETE)
                self.assertIsNotNone(del_cb)
                assert del_cb is not None
                del_cb.setChecked(True)
                self.assertTrue(mgr.delete_button.isEnabled())
                mgr.delete_button.click()
                self.assertEqual(len(rois), 0)
                self.assertFalse(mgr.save_button.isEnabled())
                self.assertFalse(mgr.delete_button.isEnabled())
            finally:
                mgr.close()

    def test_colorbar_reset_defaults_restores_min_max_on_same_variable(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.colorbar_dialog import ColorbarDialog
        from pypolar.ui.widgets import IconRegistry

        QApplication.instance() or QApplication([])
        dlg = ColorbarDialog(IconRegistry())
        try:
            self.assertEqual(dlg.variable_combo.currentText(), "Rho")
            self.assertEqual(dlg.type_combo.currentText(), "horizontal")
            dlg.vmin_spin.setValue(30.0)
            dlg.vmax_spin.setValue(120.0)
            dlg.reset_defaults()
            self.assertAlmostEqual(dlg.vmin_spin.value(), 0.0, places=5)
            self.assertAlmostEqual(dlg.vmax_spin.value(), 180.0, places=5)
        finally:
            dlg.close()

    def test_crop_manager_resize_get_and_clear_figures_with_undocked_windows(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from matplotlib.figure import Figure
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry
        from pypolar.ui.dialogs import CropManagerDialog

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tif = _make_shg_stack_file(Path(tmp) / "undock_sample.tif", size=64)
                st = load_tiff_stack(tif)
                ds = DataStack(st)
                win.stack = st
                win.datastack = ds

                win.dock_figures_checkbox.setChecked(True)
                win._sync_figures_tab(True)
                assert win.docked_figures_widget is not None

                f1 = Figure()
                ax1 = f1.add_subplot(111)
                ax1.imshow(np.zeros((64, 64)))
                f1.type = "Composite"  # type: ignore[attr-defined]
                f1.width, f1.height = 64, 64  # type: ignore[attr-defined]

                f2 = Figure()
                ax2 = f2.add_subplot(111)
                ax2.imshow(np.zeros((64, 64)))
                f2.type = "Composite"  # type: ignore[attr-defined]
                f2.width, f2.height = 64, 64  # type: ignore[attr-defined]

                win.docked_figures_widget.add_figure(f1, "undock_sample Rho Composite")
                win.docked_figures_widget.add_figure(f2, "undock_sample Psi Composite")
                u1 = win.docked_figures_widget.undock_figure(f1)
                u2 = win.docked_figures_widget.undock_figure(f2)
                self.assertIsNotNone(u1)
                self.assertIsNotNone(u2)
                assert u1 is not None and u2 is not None
                self.assertEqual(len(win._undocked_figure_windows), 2)
                # Drain queued show/activate events from undocking u1 & u2 before selecting u1
                app.processEvents()

                # Resize u1, mark u1 active, zoom u1 -> Resize matches u2, Get reads u1 limits
                u1.resize(QSize(540, 410))
                u2.resize(QSize(720, 620))
                u1.activateWindow()
                app.processEvents()
                u1.activated.emit(u1)
                ax1.set_xlim(9.5, 39.5)
                ax1.set_ylim(49.5, 19.5)

                crop_dlg = CropManagerDialog(win, parent=win)
                try:
                    crop_dlg.resize_plt_windows()
                    app.processEvents()
                    self.assertEqual(u1.size(), QSize(540, 410))
                    self.assertEqual(u2.size(), QSize(540, 410))

                    crop_dlg.get_axes()
                    x0, x1, y0, y1 = crop_dlg.current_limits()
                    self.assertEqual((x0, x1, y0, y1), (11, 40, 21, 50))
                finally:
                    crop_dlg.close()

                # Figures tab Clear Figures button must also close undocked windows
                win.docked_figures_widget.clear_btn.click()
                app.processEvents()
                self.assertEqual(len(win._undocked_figure_windows), 0)
        finally:
            win.close()

    def test_calibration_non_mutating_menu_guards_summary_buttons_and_click_reset(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry
        from pypolar.ui.dialogs import CalibrationDialog
        from pypolar.ui.results_panel import SummaryTableWidget
        from pypolar.ui.widgets import IconRegistry

        QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            # Opening CalibrationDialog must NOT silently mutate dark / offset controls
            dark_checked_before = win.dark_switch.isChecked()
            dark_text_before = win.dark_input.text()
            offset_checked_before = win.offset_switch.isChecked()
            dlg = CalibrationDialog(win, parent=win)
            dlg.close()
            self.assertEqual(win.dark_switch.isChecked(), dark_checked_before)
            self.assertEqual(win.dark_input.text(), dark_text_before)
            self.assertEqual(win.offset_switch.isChecked(), offset_checked_before)

            # Non-1PF method disables 1PF Calibration menu action & guards callback
            self.assertTrue(win._act_calibration.isEnabled())
            win.method_combo.setCurrentText("SHG")
            self.assertFalse(win._act_calibration.isEnabled())
            win.calibration_procedure_callback()
            self.assertIsNone(win.calib_window)

            # SummaryTableWidget buttons disabled when empty, Delete Selected removes chosen rows, no top-left label
            tbl = SummaryTableWidget(IconRegistry())
            try:
                self.assertFalse(hasattr(tbl, "_summary_label"))
                self.assertFalse(tbl.copy_all_btn.isEnabled())
                self.assertFalse(tbl.copy_sel_btn.isEnabled())
                self.assertFalse(tbl.export_csv_btn.isEnabled())
                self.assertFalse(tbl.delete_sel_btn.isEnabled())
                self.assertFalse(tbl.clear_btn.isEnabled())
                tbl.append_results(
                    ["Name", "ROI", "Rho"],
                    [
                        ["sample", "1", "45.0"],
                        ["sample", "2", "60.0"],
                        ["sample", "3", "75.0"],
                    ],
                )
                self.assertTrue(tbl.copy_all_btn.isEnabled())
                self.assertTrue(tbl.export_csv_btn.isEnabled())
                self.assertFalse(tbl.delete_sel_btn.isEnabled())
                self.assertTrue(tbl.clear_btn.isEnabled())

                # Selecting rows enables Delete Selected and removes only those rows
                tbl.table.selectRow(1)
                self.assertTrue(tbl.delete_sel_btn.isEnabled())
                tbl.delete_sel_btn.click()
                self.assertEqual(tbl.table.rowCount(), 2)
                self.assertEqual(len(tbl._rows), 2)
                self.assertEqual([r[1] for r in tbl._rows], ["1", "3"])
                self.assertFalse(tbl.delete_sel_btn.isEnabled())

                # Deleting remaining rows returns cleanly to empty state
                tbl.table.selectAll()
                self.assertTrue(tbl.delete_sel_btn.isEnabled())
                tbl.delete_sel_btn.click()
                self.assertEqual(tbl.table.rowCount(), 0)
                self.assertFalse(tbl.copy_all_btn.isEnabled())
                self.assertFalse(tbl.delete_sel_btn.isEnabled())
                self.assertFalse(tbl.clear_btn.isEnabled())
            finally:
                tbl.close()

            # click_callback must deactivate active Zoom toolbar mode on Intensity canvas
            with tempfile.TemporaryDirectory() as tmp:
                tif = _make_shg_stack_file(Path(tmp) / "bg_pick.tif", size=16)
                win._open_single_tiff(tif)
                win.intensity_canvas_widget.toolbar.zoom()
                self.assertEqual(win.intensity_canvas_widget.toolbar.mode.name, "ZOOM")
                win.click_callback(
                    win.intensity_axis,
                    win.intensity_canvas_widget.canvas,
                    "click background",
                )
                self.assertEqual(win.intensity_canvas_widget.toolbar.mode.name, "NONE")
                win._cancel_crosshair()
        finally:
            win.close()

    def test_dark_and_ilow_commit_on_focus_loss_and_before_analysis(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.core.batch import BatchJobConfig, process_single_stack
        from pypolar.ui.app import Polarimetry

        QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            win.method_combo.setCurrentText("SHG")
            with tempfile.TemporaryDirectory() as tmp:
                # Use a 3-level intensity image (156 border px=100 -> dark=100, 84 mid px=500, 16 core px=1500)
                tif = Path(tmp) / "commit_inputs.tif"
                grad = np.full((18, 16, 16), 100, dtype=np.uint16)
                grad[:, 3:13, 3:13] = 500
                grad[:, 6:10, 6:10] = 1500
                tifffile.imwrite(str(tif), grad)
                win._open_single_tiff(tif)

                # 1. Typing into ilow_input (textEdited) dynamically updates slider & Thresholding canvas
                mid_val = 0.5 * (
                    float(win.stack.intensity.min())
                    + float(win.stack.intensity.max())
                )
                alpha_before = np.asarray(win.thrsh_im.get_alpha()).copy()
                win.ilow_input.setText(f"{mid_val:.0f}")
                win.ilow_input.textEdited.emit(win.ilow_input.text())
                self.assertGreater(win.ilow_slider.value(), 400)
                self.assertLess(win.ilow_slider.value(), 600)
                alpha_mid = np.asarray(win.thrsh_im.get_alpha()).copy()
                self.assertLess(float(alpha_mid.mean()), float(alpha_before.mean()))

                # Moving ilow_slider also dynamically updates ilow_input & Thresholding canvas
                win.ilow_slider.setValue(1000)
                alpha_hi = np.asarray(win.thrsh_im.get_alpha()).copy()
                self.assertLess(float(alpha_hi.mean()), float(alpha_mid.mean()))
                win.ilow_input.setText(f"{mid_val:.0f}")
                win.ilow_input.editingFinished.emit()
                self.assertGreater(win.ilow_slider.value(), 400)
                self.assertLess(win.ilow_slider.value(), 600)

                # 2. Typing into dark_input (textEdited) dynamically recomputes stack.intensity without Enter
                win.dark_switch.setChecked(True)
                old_dark = float(win.stack.dark)
                old_max = float(win.stack.intensity.max())
                higher_dark = old_dark + 50.0
                win.dark_input.setText(f"{higher_dark:.0f}")
                win.dark_input.textEdited.emit(win.dark_input.text())
                self.assertAlmostEqual(float(win.stack.dark), higher_dark, places=5)
                self.assertLess(float(win.stack.intensity.max()), old_max)

                # 3. Uncommitted text inputs are flushed by _commit_pending_text_inputs() (e.g. Ctrl+R)
                target_dark = old_dark + 25.0
                win.dark_input.setText(f"{target_dark:.0f}")
                win._commit_pending_text_inputs()
                self.assertAlmostEqual(float(win.stack.dark), target_dark, places=5)

                # 4. process_single_stack recomputes preloaded_stack.intensity if params.dark differs
                st_stale = load_tiff_stack(tif)
                st_stale.dark = 0.0
                st_stale.intensity = st_stale.get_intensity(dark=0.0)
                cfg = BatchJobConfig(
                    params=AnalysisParams(method="SHG", dark=250.0, ilow=0.0),
                    manual_dark=True,
                )
                res = process_single_stack(tif, cfg, preloaded_stack=st_stale)
                expected_int = st_stale.get_intensity(dark=250.0)
                np.testing.assert_allclose(res.datastack.intensity, expected_int)
        finally:
            win.close()

    def test_roi_draw_angle_5deg_and_shift_1deg_keys(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            win.set_roi_shape("Rectangle")
            win._adding_roi = True
            win._roi_draw_angle = 0.0

            # 1. Canvas Matplotlib key events: [ / ] -> +-5 deg, { / } (Shift+[ / Shift+]) -> +-1 deg,
            #    q / e -> +-5 deg, Q / E (Shift+q / Shift+e) -> +-1 deg, alt+[ / alt+{ (macOS AZERTY)
            win._on_roi_canvas_key_press(SimpleNamespace(key="["))
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="{"))
            self.assertAlmostEqual(win._roi_draw_angle, 6.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="}"))
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="]"))
            self.assertAlmostEqual(win._roi_draw_angle, 0.0)

            win._on_roi_canvas_key_press(SimpleNamespace(key="q"))
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="Q"))
            self.assertAlmostEqual(win._roi_draw_angle, 6.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="E"))
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="e"))
            self.assertAlmostEqual(win._roi_draw_angle, 0.0)

            # macOS French AZERTY Option+Shift+( -> "alt+[" (+5), Option+( -> "alt+{" (+1)
            win._on_roi_canvas_key_press(SimpleNamespace(key="alt+["))
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="alt+{"))
            self.assertAlmostEqual(win._roi_draw_angle, 6.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="alt+}"))
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win._on_roi_canvas_key_press(SimpleNamespace(key="alt+]"))
            self.assertAlmostEqual(win._roi_draw_angle, 0.0)

            # 2. Main-window Qt keyPressEvent: Key_BracketLeft/Right (+-5), Key_BraceLeft/Right (+-1)
            win.keyPressEvent(
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_BracketLeft, Qt.KeyboardModifier.NoModifier, "[")
            )
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win.keyPressEvent(
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_BraceLeft, Qt.KeyboardModifier.ShiftModifier, "{")
            )
            self.assertAlmostEqual(win._roi_draw_angle, 6.0)
            win.keyPressEvent(
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_BraceRight, Qt.KeyboardModifier.ShiftModifier, "}")
            )
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win.keyPressEvent(
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.NoModifier, "]")
            )
            self.assertAlmostEqual(win._roi_draw_angle, 0.0)

            # 3. Scroll event with and without Shift
            win._on_roi_draw_scroll(SimpleNamespace(inaxes=win.thrsh_axis, key=None, modifiers=(), step=1))
            self.assertAlmostEqual(win._roi_draw_angle, 5.0)
            win._on_roi_draw_scroll(SimpleNamespace(inaxes=win.thrsh_axis, key=None, modifiers=("shift",), step=1))
            self.assertAlmostEqual(win._roi_draw_angle, 6.0)
        finally:
            win._adding_roi = False
            win.close()

    def test_results_row_click_switches_canvases_to_matching_stack_after_folder_analysis(
        self,
    ) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import tifffile
        from PySide6.QtWidgets import QApplication

        from pypolar.core.batch import BatchJobConfig, process_single_stack
        from pypolar.core.math_utils import make_rectangle_vertices
        from pypolar.io.writers import save_rois_pyroi
        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            win.method_combo.setCurrentText("SHG")
            win.dock_results_checkbox.setChecked(True)
            for cb in win.show_checks:
                cb.setChecked(False)
            for cb in win.save_checks:
                cb.setChecked(False)

            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                # Create two stacks with distinct shapes, intensities, and per-stack ROIs
                angles = np.linspace(0.0, np.pi, 18, endpoint=False)
                mod1 = 200.0 + 80.0 * np.cos(2.0 * (angles - np.deg2rad(25.0)))
                arr1 = np.broadcast_to(mod1[:, None, None], (18, 16, 16)).astype(np.uint16)
                stack1_path = folder / "cell_alpha.tif"
                tifffile.imwrite(stack1_path, arr1)

                mod2 = 900.0 + 200.0 * np.cos(2.0 * (angles - np.deg2rad(70.0)))
                arr2 = np.broadcast_to(mod2[:, None, None], (18, 24, 20)).astype(np.uint16)
                stack2_path = folder / "cell_beta.tif"
                tifffile.imwrite(stack2_path, arr2)

                roi1 = [
                    {
                        "indx": 1,
                        "vertices": make_rectangle_vertices((2.0, 2.0), (10.0, 10.0)),
                        "label": (2.0, 2.0),
                        "shape": "Rectangle",
                        "angle": 0.0,
                        "ILow": "0",
                        "label 1": "A1",
                        "label 2": "",
                        "label 3": "",
                        "select": True,
                    }
                ]
                roi2 = [
                    {
                        "indx": 1,
                        "vertices": make_rectangle_vertices((2.0, 2.0), (8.0, 8.0)),
                        "label": (2.0, 2.0),
                        "shape": "Rectangle",
                        "angle": 0.0,
                        "ILow": "0",
                        "label 1": "B1",
                        "label 2": "",
                        "label 3": "",
                        "select": True,
                    },
                    {
                        "indx": 2,
                        "vertices": make_rectangle_vertices((10.0, 10.0), (18.0, 20.0)),
                        "label": (10.0, 10.0),
                        "shape": "Rectangle",
                        "angle": 0.0,
                        "ILow": "0",
                        "label 1": "B2",
                        "label 2": "",
                        "label 3": "",
                        "select": True,
                    },
                ]
                save_rois_pyroi(roi1, folder / "cell_alpha.pyroi")
                save_rois_pyroi(roi2, folder / "cell_beta.pyroi")

                win._open_tiff_batch([stack1_path, stack2_path], "Folder: test", folder)
                win._set_analysis_option("ROI")
                win.roifolder = folder
                win.roifile = None
                win.per_roi_check.setChecked(True)
                win._batch_is_folder = True

                cfg = BatchJobConfig(
                    params=AnalysisParams(method="SHG", dark=0.0, ilow=0.0),
                    analysis_option="ROI",
                    manual_dark=True,
                    per_roi=True,
                    roi_folder=folder,
                    is_folder_batch=True,
                )
                res1 = process_single_stack(stack1_path, cfg)
                res2 = process_single_stack(stack2_path, cfg)
                win._on_stack_processed(res1)
                win._on_stack_processed(res2)
                app.processEvents()

                self.assertIsNotNone(win.summary_table_widget)
                assert win.summary_table_widget is not None
                # 1 row for cell_alpha (ROI 1) + 2 rows for cell_beta (ROI 1, ROI 2)
                self.assertEqual(win.summary_table_widget.table.rowCount(), 3)

                # Switch to Results tab so we verify clicking rows stays on Results tab
                win.tabs.setCurrentWidget(win.summary_table_widget)
                app.processEvents()

                # Initially displayed canvas is still cell_alpha (16x16)
                self.assertEqual(win.stack.stem, "cell_alpha")
                self.assertEqual(win.filename_label.text(), "cell_alpha")
                self.assertEqual(win.intensity_im.get_array().shape, (16, 16))
                self.assertEqual(win.thrsh_im.get_array().shape, (16, 16))

                # Click row 2 -> cell_beta, ROI 2 (24x20)
                win.summary_table_widget.table.selectRow(2)
                app.processEvents()
                self.assertIs(win.tabs.currentWidget(), win.summary_table_widget)
                self.assertEqual(win.open_mode, "Open folder")
                self.assertEqual(len(win.filelist), 2)
                self.assertEqual(win.stack.stem, "cell_beta")
                self.assertEqual(win.datastack.stem, "cell_beta")
                self.assertEqual(win.filename_label.text(), "cell_beta")
                self.assertEqual(win._highlighted_roi_indx, 2)
                self.assertEqual(win.intensity_im.get_array().shape, (24, 20))
                self.assertEqual(win.thrsh_im.get_array().shape, (24, 20))
                self.assertEqual(len(win.datastack.rois), 2)

                # Click row 1 -> cell_beta, ROI 1 (same stack, updates ROI highlight)
                win.summary_table_widget.table.selectRow(1)
                app.processEvents()
                self.assertEqual(win.stack.stem, "cell_beta")
                self.assertEqual(win._highlighted_roi_indx, 1)

                # Simulate LRU cache eviction for cell_alpha and click row 0 -> reloads from disk
                win._results_stack_cache.pop(stack1_path, None)
                win.summary_table_widget.table.selectRow(0)
                app.processEvents()
                self.assertEqual(win.stack.stem, "cell_alpha")
                self.assertEqual(win.datastack.stem, "cell_alpha")
                self.assertEqual(win.filename_label.text(), "cell_alpha")
                self.assertEqual(win._highlighted_roi_indx, 1)
                self.assertEqual(win.intensity_im.get_array().shape, (16, 16))
                self.assertEqual(win.thrsh_im.get_array().shape, (16, 16))
                self.assertEqual(len(win.datastack.rois), 1)
        finally:
            win.close()

    def test_run_analysis_feedback_and_pyfig_mode_recovery(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            prompts: list[tuple[str, str, tuple[str, ...]]] = []

            def _fake_prompt(_parent, message="", button_labels=(), **kwargs):
                prompts.append((kwargs.get("title", ""), message, tuple(button_labels)))
                return button_labels[0] if button_labels else "OK"

            with patch("pypolar.ui.app.prompt_action", side_effect=_fake_prompt):
                # 1. No stack loaded -> clear prompt instead of silent no-op
                win.analysis_callback()
                self.assertEqual(prompts[-1][0], "No Data Opened")

                with tempfile.TemporaryDirectory() as tmp:
                    tif = _make_shg_stack_file(Path(tmp) / "run_guard.tif", size=16)
                    win.method_combo.setCurrentText("SHG")
                    win._open_single_tiff(tif)

                    # 2. No outputs checked -> warns and jumps to Options tab when "Open Options" chosen
                    for cb in win.show_checks + win.save_checks + win.extension_checks:
                        cb.setChecked(False)
                    for cb in win.variable_checks:
                        cb.setChecked(False)
                    win.dock_results_checkbox.setChecked(False)
                    win.tabs.setCurrentIndex(0)
                    win.analysis_callback()
                    self.assertEqual(prompts[-1][0], "No Outputs Selected")
                    self.assertEqual(
                        win.tabs.tabText(win.tabs.currentIndex()), "Options"
                    )

                    # 3. Composite checked without any variable -> specific variable warning
                    win.show_checks[0].setChecked(True)
                    win.analysis_callback()
                    self.assertEqual(prompts[-1][0], "No Outputs Selected")
                    self.assertIn("no variable is checked", prompts[-1][1].lower())

                    # 4. Opening a .pyfig sets open_mode='Open figure', yet Run Analysis still runs on loaded stack
                    win.dock_results_checkbox.setChecked(True)
                    win.open_mode = "Open figure"
                    started: list[list[Path]] = []

                    class _StubWorker:
                        progress = SimpleNamespace(connect=lambda *_a: None)
                        stack_processed = SimpleNamespace(connect=lambda *_a: None)
                        stack_failed = SimpleNamespace(connect=lambda *_a: None)
                        finished_batch = SimpleNamespace(connect=lambda *_a: None)
                        finished = SimpleNamespace(connect=lambda *_a: None)

                        def __init__(self, files, *_a, **_kw):
                            self._files = list(files)

                        def isRunning(self) -> bool:
                            return False

                        def start(self) -> None:
                            started.append(self._files)

                        def deleteLater(self) -> None:
                            pass

                    with patch("pypolar.ui.app.BatchAnalysisWorker", _StubWorker):
                        win.analysis_callback()
                        self.assertEqual(len(started), 1)
                        self.assertEqual(started[0], [tif])
                        win._on_analysis_worker_thread_finished(win._analysis_worker)
                        self.assertIsNone(win._analysis_worker)
                        self.assertEqual(win.analysis_button.text(), "Run Analysis")
                        app.processEvents()
        finally:
            win.close()

    def test_zero_pixel_size_hides_scale_bar_on_all_output_figures_even_when_enabled(
        self,
    ) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.plotting.figures import plot_intensity, plot_sticks
        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tif = _make_shg_stack_file(Path(tmp) / "scalebar_zero.tif", size=24)
                win.method_combo.setCurrentText("SHG")
                win._open_single_tiff(tif)
                win.dock_figures_checkbox.setChecked(True)
                win._sync_figures_tab(True)
                assert win.docked_figures_widget is not None

                compute_fields(
                    win.stack.values,
                    win.datastack,
                    np.ones((win.stack.height, win.stack.width), dtype=bool),
                    method="SHG",
                )

                # 1. Generate Composite, Sticks, and Intensity with px (nm)=100 & Scale bar enabled
                win.pixel_size_spin.setValue(100)
                win.scale_bar_checkbox.setChecked(True)
                opts_100 = win._current_plot_options()
                self.assertTrue(opts_100.show_scale_bar)

                res_c = plot_composite(
                    win.datastack.vars[0],
                    win.datastack,
                    0.0,
                    180.0,
                    opts_100,
                    show_ui=True,
                    save_to_disk=False,
                    docked=True,
                )
                res_s = plot_sticks(
                    win.datastack.vars[0],
                    win.datastack,
                    0.0,
                    180.0,
                    opts_100,
                    show_ui=True,
                    save_to_disk=False,
                    docked=True,
                )
                res_i = plot_intensity(
                    win.datastack,
                    opts_100,
                    show_ui=True,
                    save_to_disk=False,
                    docked=True,
                )
                assert res_c is not None and res_s is not None and res_i is not None
                for fig, title in (res_c, res_s, res_i):
                    win.docked_figures_widget.add_figure(fig, title)
                    self.assertIsNotNone(getattr(fig.axes[0], "_pypolar_scalebar", None))

                # Also create a figure from another stack stem to verify ALL open output figures clear
                other_tif = _make_shg_stack_file(Path(tmp) / "other_stack.tif", size=24)
                other_st = load_tiff_stack(other_tif)
                other_st.intensity = other_st.get_intensity(dark=0.0)
                other_ds = DataStack(other_st)
                res_other = plot_intensity(
                    other_ds,
                    opts_100,
                    show_ui=True,
                    save_to_disk=False,
                    docked=True,
                )
                assert res_other is not None
                win.docked_figures_widget.add_figure(*res_other)
                self.assertIsNotNone(
                    getattr(res_other[0].axes[0], "_pypolar_scalebar", None)
                )

                # 2. Setting px (nm) to 0 removes scale bars on ALL output figures even with Scale bar ON
                win.pixel_size_spin.setValue(0)
                app.processEvents()
                self.assertTrue(win.scale_bar_checkbox.isChecked())
                self.assertFalse(win._current_plot_options().show_scale_bar)
                for fig in win._all_output_figures():
                    self.assertIsNone(getattr(fig.axes[0], "_pypolar_scalebar", None))
                    spec = getattr(fig, "_pypolar_spec", None)
                    if spec is not None:
                        self.assertFalse(spec.options["show_scale_bar"])
                        self.assertEqual(spec.options["pixel_size_nm"], 0.0)

                # 3. Toggling Scale bar off and back on while px (nm)=0 keeps ALL scale bars hidden
                win.scale_bar_checkbox.setChecked(False)
                win.scale_bar_checkbox.setChecked(True)
                app.processEvents()
                for fig in win._all_output_figures():
                    self.assertIsNone(getattr(fig.axes[0], "_pypolar_scalebar", None))

                # 4. Newly plotted figures with px (nm)=0 and Scale bar checked also have no scale bar
                opts_0 = win._current_plot_options()
                res_new = plot_composite(
                    win.datastack.vars[0],
                    win.datastack,
                    0.0,
                    180.0,
                    opts_0,
                    show_ui=True,
                    save_to_disk=False,
                    docked=True,
                )
                assert res_new is not None
                self.assertIsNone(getattr(res_new[0].axes[0], "_pypolar_scalebar", None))
                win.close_all_figures()
        finally:
            win.close()

    def test_docs_pdf_builder_compiles_from_polarimetry_wiki(self) -> None:
        import importlib.util
        import sys

        script_path = Path(__file__).resolve().parent.parent / "docs" / "build_docs_pdf.py"
        spec = importlib.util.spec_from_file_location("build_docs_pdf", script_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["build_docs_pdf"] = mod
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            wiki = Path(tmp) / "Polarimetry.wiki"
            wiki.mkdir()
            (wiki / "_Sidebar.md").write_text(
                "[PyPOLAR Wiki Home](./Home)\n"
                "[Tab: Thresholding / Mask](./Thresholding-%E2%80%90-Mask)\n"
                "[Navigation Toolbar](./Navigation-toolbar)\n"
                "[Region of Interest (ROI)](./Region-of-interest-(ROI))\n"
                "[ROI Manager](./ROI-Manager)\n"
                "[[Tutorials]]\n"
                "* [[Tutorial 1]]\n",
                encoding="utf-8",
            )
            (wiki / "Home.md").write_text(
                "![Version](https://img.shields.io/badge/version-v3.0.1-orange)\n\n"
                "See [Thresholding](./Thresholding-%E2%80%90-Mask) and [[Tutorial 1]].\n",
                encoding="utf-8",
            )
            (wiki / "Thresholding-\u2010-Mask.md").write_text(
                "# Thresholding / Mask\n\n"
                "Spans $`[0^\\circ, 180^\\circ)`$ and $S_{\\rm SHG}({\\bf x})$.\n\n"
                ">[!NOTE]\n"
                ">Alert body text.\n\n"
                "</ol>\n",
                encoding="utf-8",
            )
            (wiki / "Navigation-toolbar.md").write_text("# Navigation Toolbar\n", encoding="utf-8")
            (wiki / "Region-of-interest-(ROI).md").write_text("# Region of Interest (ROI)\n", encoding="utf-8")
            (wiki / "ROI-Manager.md").write_text("# ROI Manager\n", encoding="utf-8")
            (wiki / "all_files.md").write_text("# Duplicate dump\n", encoding="utf-8")
            (wiki / "Tutorials.md").write_text(
                "- [Tutorial 1](./tutorial-1)\n",
                encoding="utf-8",
            )
            (wiki / "Tutorial-1.md").write_text(
                "# Tutorial 1\n\n"
                "| Step | Action |\n"
                "|---|---|\n"
                "| 1 | Load stack |\n",
                encoding="utf-8",
            )

            html_doc, pages = mod.build_html_from_wiki(wiki)
            self.assertEqual([p.path.name for p in pages], [
                "Home.md",
                "Thresholding-\u2010-Mask.md",
                "Navigation-toolbar.md",
                "Region-of-interest-(ROI).md",
                "ROI-Manager.md",
                "Tutorials.md",
                "Tutorial-1.md",
            ])
            self.assertNotIn("Duplicate dump", html_doc)
            self.assertIn("Polarimetry.wiki", html_doc)
            self.assertIn('class="badge"', html_doc)
            self.assertIn('class="callout callout-note"', html_doc)
            self.assertIn('class="math-inline"', html_doc)
            self.assertNotIn("math-fallback", html_doc)
            self.assertIn('<h1 class="wiki-page-title">Tutorials</h1>', html_doc)
            self.assertIn('href="#page-tutorial-1"', html_doc)
            self.assertEqual(html_doc.count("<ol"), html_doc.count("</ol>"))

    def test_tif_imagej_figure_export_handles_all_figure_types_without_error(self) -> None:
        from pypolar.io.writers import normalize_figure_extension, save_figure
        from pypolar.plotting.figures import (
            plot_composite,
            plot_histogram,
            plot_intensity,
            plot_sticks,
        )

        self.assertEqual(normalize_figure_extension(".tif (ImageJ)"), ".tif")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tif = _make_shg_stack_file(root / "ij_sample.tif", size=16)
            st = load_tiff_stack(tif)
            st.intensity = st.get_intensity(dark=0.0)
            ds = DataStack(st)
            ds.method = "SHG"
            mask = np.ones((st.height, st.width), dtype=bool)
            compute_fields(st.values, ds, mask, method="SHG")
            roi_map = np.ones((st.height, st.width), dtype=int)

            opts = PlotOptions(figsize=(4.0, 4.0), figure_extension=".tif (ImageJ)")
            rho = ds.get_var("Rho")
            assert rho is not None

            plot_composite(rho, ds, 0.0, 180.0, opts, show_ui=False, save_to_disk=True)
            plot_sticks(rho, ds, 0.0, 180.0, opts, show_ui=False, save_to_disk=True)
            plot_histogram(
                rho, ds, roi_map, 0.0, 180.0, opts, show_ui=False, save_to_disk=True
            )
            plot_intensity(ds, opts, show_ui=False, save_to_disk=True)

            # Composite saves 2-channel ImageJ TIFF; other figure types save standard .tif
            ij_comp = root / "ij_sample_RhoComposite_ImageJ.tif"
            self.assertTrue(ij_comp.is_file())
            self.assertEqual(tifffile.imread(ij_comp).shape, (2, 16, 16))
            self.assertTrue((root / "ij_sample_Rho_Sticks.tif").is_file())
            self.assertTrue((root / "ij_sample_HistoRho.tif").is_file())
            self.assertTrue((root / "ij_sample_Intensity.tif").is_file())

            # Direct save_figure call with '.tif (ImageJ)' also normalizes filename & extension cleanly
            fig, ax = plt.subplots()
            try:
                ax.plot([0, 1], [0, 1])
                save_figure(fig, root / "direct.tif (ImageJ)", ".tif (ImageJ)")
                self.assertTrue((root / "direct.tif").is_file())
                self.assertFalse((root / "direct.tif (ImageJ)").exists())
            finally:
                plt.close(fig)


if __name__ == "__main__":
    unittest.main()
