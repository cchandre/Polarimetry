"""Unit tests for JSON presets, summary table helpers, figure zoom linking, and headless CLI."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, Tuple

import numpy as np
import tifffile

from pypolar.cli import parse_ilow_spec, resolve_batch_files, run_cli, should_use_cli
from pypolar.core.analysis import (
    AnalysisParams,
    build_summary_rows,
    compute_fields,
    compute_roi_map,
    format_summary_tsv,
)
from pypolar.core.math_utils import make_rectangle_vertices
from pypolar.core.models import DataStack, Stack
from pypolar.core.presets import AnalysisPreset, load_preset, save_preset
from pypolar.plotting.links import FigureLinkManager
from pypolar.ui.settings import AppSettings


class _MockCallbacks:
    def __init__(self) -> None:
        self._next_cid = 1
        self._hooks: Dict[str, Dict[int, Callable[[Any], None]]] = {}

    def connect(self, event: str, fn: Callable[[Any], None]) -> int:
        cid = self._next_cid
        self._next_cid += 1
        self._hooks.setdefault(event, {})[cid] = fn
        return cid

    def disconnect(self, cid: int) -> None:
        for table in self._hooks.values():
            table.pop(cid, None)

    def emit(self, event: str, ax: Any) -> None:
        for fn in list(self._hooks.get(event, {}).values()):
            fn(ax)


class _MockCanvas:
    def __init__(self) -> None:
        self.draws = 0

    def draw_idle(self) -> None:
        self.draws += 1


class _MockAxes:
    def __init__(self) -> None:
        self.callbacks = _MockCallbacks()
        self._xlim: Tuple[float, float] = (-0.5, 99.5)
        self._ylim: Tuple[float, float] = (99.5, -0.5)
        self.figure = type("_Fig", (), {"canvas": _MockCanvas()})()

    def get_xlim(self) -> Tuple[float, float]:
        return self._xlim

    def get_ylim(self) -> Tuple[float, float]:
        return self._ylim

    def set_xlim(self, lim: Tuple[float, float], emit: bool = True) -> None:
        self._xlim = (float(lim[0]), float(lim[1]))
        if emit:
            self.callbacks.emit("xlim_changed", self)

    def set_ylim(self, lim: Tuple[float, float], emit: bool = True) -> None:
        self._ylim = (float(lim[0]), float(lim[1]))
        if emit:
            self.callbacks.emit("ylim_changed", self)


def _write_synthetic_shg_tiff(path: Path, rho_deg: float = 35.0, nangle: int = 18) -> None:
    # Default polar_dir is clockwise -> polardir = -1
    alphas = -np.linspace(0.0, 180.0, nangle, endpoint=False)
    h, w = 16, 16
    rng = np.random.default_rng(int(rho_deg))
    stack = np.full((nangle, h, w), 10.0, dtype=np.float64)
    signal = (
        1000.0
        + 400.0 * np.cos(2.0 * np.deg2rad(alphas - rho_deg))
        + 100.0 * np.cos(4.0 * np.deg2rad(alphas - rho_deg))
    )
    for k in range(nangle):
        stack[k, 3:13, 3:13] = 10.0 + signal[k]
    stack += rng.normal(0.0, 1.5, size=stack.shape)
    stack = np.clip(stack, 1.0, 65535.0)
    tifffile.imwrite(path, stack.astype(np.uint16))


class TestPresetsSummaryLinksCLI(unittest.TestCase):
    def test_analysis_preset_json_roundtrip_and_validation(self) -> None:
        preset = AnalysisPreset(
            name="SHG Collagen Protocol",
            notes="18-angle stack, Otsu threshold",
            method="SHG",
            dark=12.5,
            manual_dark=True,
            bin_width=2,
            bin_height=2,
            polar_dir="counterclockwise",
            offset_angle=15.0,
            manual_offset_angle=True,
            calibration_label="no distortions",
            registration_path="/tmp/beads.pyreg",
            analysis_option="ROI",
            ilow=85.0,
            auto_threshold_method="Otsu",
            per_roi=True,
            export_csv=True,
            export_excel=True,
            show_figures=(True, True, False, True),
            save_figures=(True, False, False, False),
            figure_extension=".png",
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = save_preset(preset, Path(tmp) / "shg_protocol")
            self.assertEqual(path.suffix, ".json")
            loaded = load_preset(path)
            self.assertEqual(loaded, preset)

        # Invalid enum values fall back cleanly to defaults
        sanitized = AnalysisPreset.from_dict(
            {
                "method": "INVALID_METHOD",
                "polar_dir": "sideways",
                "auto_threshold_method": "bogus",
                "bin_width": 999,
            }
        )
        self.assertEqual(sanitized.method, "1PF")
        self.assertEqual(sanitized.polar_dir, "clockwise")
        self.assertEqual(sanitized.auto_threshold_method, "")
        self.assertEqual(sanitized.bin_width, 20)

    def test_build_summary_rows_and_tsv_formatting(self) -> None:
        nangle = 18
        alphas = np.linspace(0.0, 180.0, nangle, endpoint=False)
        stack = Stack(Path("/tmp/collagen.tif"))
        stack.nangle, stack.height, stack.width = nangle, 12, 12
        stack.values = np.zeros((nangle, 12, 12), dtype=float)
        for k in range(nangle):
            stack.values[k, :, :] = 100.0 + 40.0 * np.cos(
                2.0 * np.deg2rad(alphas[k] - 42.0)
            )
        stack.intensity = stack.get_intensity(dark=0.0)

        ds = DataStack(stack)
        ds.method = "SHG"
        ds.rois = [
            {
                "indx": 1,
                "label": (1.0, 1.0),
                "vertices": make_rectangle_vertices((1.0, 1.0), (5.0, 5.0)),
                "ILow": "0",
                "label 1": "fiberA",
                "label 2": "",
                "label 3": "",
                "select": True,
            },
            {
                "indx": 2,
                "label": (6.0, 6.0),
                "vertices": make_rectangle_vertices((6.0, 6.0), (10.0, 10.0)),
                "ILow": "0",
                "label 1": "fiberB",
                "label 2": "",
                "label 3": "",
                "select": True,
            },
        ]
        params = AnalysisParams(method="SHG", ilow=0.0)
        roi_map, mask = compute_roi_map(ds, np.ones((12, 12)), 0.0, True)
        compute_fields(stack.values, ds, np.any(mask, axis=0), method="SHG")

        headers, rows = build_summary_rows(ds, roi_map, params, per_roi=True)
        self.assertEqual(len(rows), 2)
        self.assertIn("MeanRho", headers)
        self.assertIn("MeanS2", headers)
        self.assertIn("MeanS4", headers)
        self.assertIn("N", headers)
        self.assertEqual(rows[0][2], "fiberA")
        self.assertEqual(rows[1][2], "fiberB")

        tsv = format_summary_tsv(headers, rows)
        tsv_lines = tsv.splitlines()
        self.assertEqual(len(tsv_lines), 3)
        self.assertIn("\tMeanRho\t", tsv_lines[0])

    def test_figure_link_manager_synchronizes_zoom_and_respects_groups(self) -> None:
        mgr = FigureLinkManager(enabled=True)
        ax_int = _MockAxes()
        ax_comp = _MockAxes()
        ax_sticks = _MockAxes()
        ax_other = _MockAxes()

        mgr.register(("stackA", 100, 100), ax_int)
        mgr.register(("stackA", 100, 100), ax_comp)
        mgr.register(("stackA", 100, 100), ax_sticks)
        mgr.register(("stackB", 100, 100), ax_other)

        # Zooming Intensity updates Composite & Sticks, but not stackB
        ax_int.set_xlim((10.0, 40.0))
        ax_int.set_ylim((50.0, 20.0))
        self.assertEqual(ax_comp.get_xlim(), (10.0, 40.0))
        self.assertEqual(ax_comp.get_ylim(), (50.0, 20.0))
        self.assertEqual(ax_sticks.get_xlim(), (10.0, 40.0))
        self.assertEqual(ax_other.get_xlim(), (-0.5, 99.5))
        self.assertGreaterEqual(ax_comp.figure.canvas.draws, 1)

        # Disabling linking stops propagation
        mgr.set_enabled(False)
        ax_comp.set_xlim((0.0, 20.0))
        self.assertEqual(ax_int.get_xlim(), (10.0, 40.0))

        # Unregistering removes axes cleanly
        mgr.set_enabled(True)
        mgr.unregister_axes(ax_sticks)
        ax_int.set_xlim((5.0, 25.0))
        self.assertEqual(ax_comp.get_xlim(), (5.0, 25.0))
        self.assertEqual(ax_sticks.get_xlim(), (10.0, 40.0))

    def test_settings_persists_link_and_dock_figure_flags(self) -> None:
        s = AppSettings(link_figures=False, dock_results=True, dock_figures=True)
        restored = AppSettings.from_mapping(s.to_mapping())
        self.assertFalse(restored.link_figures)
        self.assertTrue(restored.dock_results)
        self.assertTrue(restored.dock_figures)

    def test_cli_helpers_and_headless_batch_end_to_end(self) -> None:
        self.assertEqual(parse_ilow_spec("125.5"), (125.5, None))
        self.assertEqual(parse_ilow_spec("auto:otsu"), (None, "Otsu"))
        self.assertTrue(should_use_cli(["--batch", "folder/"]))
        self.assertFalse(should_use_cli([]))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "stacks"
            data_dir.mkdir()
            _write_synthetic_shg_tiff(data_dir / "sample1.tif", rho_deg=30.0)
            _write_synthetic_shg_tiff(data_dir / "sample2.tif", rho_deg=60.0)

            self.assertEqual(len(resolve_batch_files([str(data_dir)])), 2)

            preset_path = root / "parameters.json"
            rc_dump = run_cli(
                [
                    "--method",
                    "SHG",
                    "--ilow",
                    "auto:otsu",
                    "--csv",
                    "--dump-parameters",
                    str(preset_path),
                    "--quiet",
                ]
            )
            self.assertEqual(rc_dump, 0)
            self.assertTrue(preset_path.exists())

            summary_csv = root / "summary.csv"
            rc_run = run_cli(
                [
                    "--batch",
                    str(data_dir),
                    "--parameters",
                    str(preset_path),
                    "--summary-csv",
                    str(summary_csv),
                    "--quiet",
                ]
            )
            self.assertEqual(rc_run, 0)
            self.assertTrue((data_dir / "sample1.csv").exists())
            self.assertTrue((data_dir / "sample2.csv").exists())
            self.assertTrue(summary_csv.exists())

            with summary_csv.open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.reader(fh))
            # Header + 2 stacks
            self.assertEqual(len(rows), 3)
            self.assertIn("MeanRho", rows[0])
            self.assertIn("MeanS2", rows[0])
            rho_idx = rows[0].index("MeanRho")
            self.assertAlmostEqual(float(rows[1][rho_idx]), 30.0, delta=2.0)
            self.assertAlmostEqual(float(rows[2][rho_idx]), 60.0, delta=2.0)

    def test_roi_undo_redo_and_results_row_highlight(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            stack = Stack(Path("/tmp/undo_test.tif"))
            stack.nangle, stack.height, stack.width = 4, 24, 24
            stack.values = np.ones((4, 24, 24), dtype=float) * 50.0
            stack.intensity = stack.get_intensity(dark=0.0)
            win.stack = stack
            win.datastack = win.define_datastack(stack)
            win._clear_roi_history()

            roi1 = {
                "indx": 1,
                "label": (2.0, 2.0),
                "vertices": make_rectangle_vertices((2.0, 2.0), (10.0, 10.0)),
                "ILow": "0",
                "label 1": "A",
                "label 2": "",
                "label 3": "",
                "select": True,
            }
            win.push_roi_undo_state()
            win.datastack.rois.append(roi1)
            self.assertEqual(len(win.datastack.rois), 1)
            self.assertTrue(win._act_undo_roi.isEnabled())
            self.assertFalse(win._act_redo_roi.isEnabled())

            # Duplicate -> 2 ROIs, then Undo -> 1 ROI -> Undo -> 0 ROIs -> Redo -> 1 ROI
            win.roi_duplicate_callback()
            self.assertEqual(len(win.datastack.rois), 2)
            self.assertTrue(win.undo_roi_action())
            self.assertEqual(len(win.datastack.rois), 1)
            self.assertTrue(win._act_redo_roi.isEnabled())
            self.assertTrue(win.undo_roi_action())
            self.assertEqual(len(win.datastack.rois), 0)
            self.assertTrue(win.redo_roi_action())
            self.assertEqual(len(win.datastack.rois), 1)

            # Results table selection highlights matching ROI on canvases
            win._sync_results_tab(True)
            assert win.summary_table_widget is not None
            win.summary_table_widget.append_results(
                ["Name", "ROI", "MeanRho"],
                [["undo_test.tif", "1", "45.0"]],
            )
            win.summary_table_widget.table.selectRow(0)
            app.processEvents()
            self.assertEqual(win._highlighted_roi_indx, 1)

            win.summary_table_widget.clear_results()
            app.processEvents()
            self.assertIsNone(win._highlighted_roi_indx)
        finally:
            win.close()

    def test_docked_figure_undock_and_close_icon_buttons(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from matplotlib.figure import Figure
        from PySide6.QtWidgets import QApplication, QPushButton

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            win._sync_figures_tab(True)
            assert win.docked_figures_widget is not None
            fig1 = Figure()
            fig1.add_subplot(111)
            fig2 = Figure()
            fig2.add_subplot(111)

            win.docked_figures_widget.add_figure(fig1, "Rho Composite sample")
            win.docked_figures_widget.add_figure(fig2, "Psi Composite sample")
            self.assertEqual(len(win.docked_figures_widget.figures), 2)

            # Every card has both an icon-based Undock button and Close button
            undock_btns = win.docked_figures_widget.findChildren(
                QPushButton, "DockedUndockButton"
            )
            close_btns = win.docked_figures_widget.findChildren(
                QPushButton, "DockedCloseButton"
            )
            self.assertEqual(len(undock_btns), 2)
            self.assertEqual(len(close_btns), 2)
            for btn in undock_btns + close_btns:
                self.assertFalse(btn.icon().isNull())
                self.assertEqual(btn.text(), "")

            # Clicking Undock moves fig1 into a live standalone window still in _all_output_figures
            undock_btns[0].click()
            app.processEvents()
            self.assertEqual(len(win.docked_figures_widget.figures), 1)
            self.assertEqual(len(win._undocked_figure_windows), 1)
            self.assertIn(fig1, win._all_output_figures())
            self.assertEqual(
                win._undocked_figure_windows[0].windowTitle(), "Rho Composite sample"
            )

            # Closing the remaining docked card via its Close icon removes fig2
            remaining_close = win.docked_figures_widget.findChildren(
                QPushButton, "DockedCloseButton"
            )
            self.assertEqual(len(remaining_close), 1)
            remaining_close[0].click()
            app.processEvents()
            self.assertEqual(len(win.docked_figures_widget.figures), 0)

            # Close Figures also closes undocked windows
            win.close_all_figures()
            app.processEvents()
            self.assertEqual(len(win._undocked_figure_windows), 0)
        finally:
            win.close()

    def test_p1_p2_ui_regressions_edge_preset_contrast_and_dock_stretch(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from matplotlib.figure import Figure
        from PySide6.QtWidgets import QApplication

        from pypolar.core.models import Stack
        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            stack = Stack(Path("/tmp/p1_p2_ui_test.tif"))
            stack.nangle, stack.height, stack.width = 4, 16, 16
            stack.values = np.linspace(10.0, 200.0, 4 * 16 * 16).reshape(4, 16, 16)
            stack.intensity = stack.get_intensity(dark=0.0)
            win.stack = stack
            win.datastack = win.define_datastack(stack)

            # 1. Closing Edge Detection tab must not leave deleted spinboxes breaking collect_analysis_preset
            win.edge_method = "compute"
            win._insert_edge_detection_tab()
            win._remove_edge_detection()
            app.processEvents()
            preset_after_remove = win.collect_analysis_preset()
            self.assertFalse(preset_after_remove.edge_detection)
            self.assertEqual(preset_after_remove.canny_low, 60.0)

            # 2. Contrast toggle buttons alternate between 100 -> 50 -> 100
            win.contrast_intensity_slider.setValue(100)
            win.contrast_intensity_button_callback()
            self.assertEqual(win.contrast_intensity_slider.value(), 50)
            win.contrast_intensity_button_callback()
            self.assertEqual(win.contrast_intensity_slider.value(), 100)

            win.contrast_thrsh_slider.setValue(100)
            win.contrast_thrsh_button_callback()
            self.assertEqual(win.contrast_thrsh_slider.value(), 50)
            win.contrast_thrsh_button_callback()
            self.assertEqual(win.contrast_thrsh_slider.value(), 100)

            # 3. apply_analysis_preset preserves ilow and updates Live Fit Inspector availability
            custom_preset = AnalysisPreset(
                method="SHG",
                ilow=400.0,
                polar_dir="counterclockwise",
            )
            win.apply_analysis_preset(custom_preset)
            self.assertFalse(win.live_inspector_btn.isEnabled())
            self.assertAlmostEqual(win._current_ilow_float(), 400.0, places=1)
            self.assertEqual(
                win.polarization_button.text(), "Direction: Counter-clockwise"
            )

            # 4. DockedFiguresWidget._relayout resets unused column stretch when shrinking columns
            win._sync_figures_tab(True)
            assert win.docked_figures_widget is not None
            fig1, fig2 = Figure(), Figure()
            fig1.add_subplot(111)
            fig2.add_subplot(111)
            win.docked_figures_widget.add_figure(fig1, "Fig 1")
            win.docked_figures_widget.add_figure(fig2, "Fig 2")
            self.assertEqual(win.docked_figures_widget._grid.columnStretch(1), 1)
            win.docked_figures_widget._cols_combo.setCurrentText("1")
            self.assertEqual(win.docked_figures_widget._grid.columnStretch(1), 0)
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
