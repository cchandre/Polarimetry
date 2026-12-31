"""Unit and UI integration tests for PyPOLAR's portable v3 ``.pyfig`` format."""

from __future__ import annotations

import gzip
import os
import pickle
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.figure import Figure

from pypolar.config import __version__, __version_date__
from pypolar.core.models import DataStack, Stack, Variable
from pypolar.io import (
    classify_dropped_paths,
    is_structured_pyfig,
    load_pyfig,
    load_pyfig_payload,
    read_pyfig_spec,
    save_figure,
    save_pyfig,
)
from pypolar.plotting.figures import (
    PlotOptions,
    plot_composite,
    plot_histogram,
    plot_intensity,
    plot_sticks,
)
from pypolar.plotting.links import FigureLinkManager


def _make_sample_datastack(tmp: Path) -> DataStack:
    stack = Stack(tmp / "sample_cell.tif")
    stack.width, stack.height, stack.nangle = 32, 24, 4
    yy, xx = np.indices((stack.height, stack.width), dtype=float)
    stack.intensity = 1000.0 + 25.0 * xx + 15.0 * yy
    ds = DataStack(stack)

    rho_vals = np.full((stack.height, stack.width), np.nan, dtype=float)
    psi_vals = np.full((stack.height, stack.width), np.nan, dtype=float)
    rho_angle_vals = np.full((stack.height, stack.width), np.nan, dtype=float)
    rho_vals[4:20, 6:26] = (45.0 + 2.0 * xx[4:20, 6:26]) % 180.0
    psi_vals[4:20, 6:26] = 110.0 + 0.5 * yy[4:20, 6:26]
    rho_angle_vals[4:20, 6:26] = (rho_vals[4:20, 6:26] - 30.0) % 180.0

    ds.vars = [
        Variable("Rho", values=rho_vals),
        Variable("Psi", values=psi_vals),
        Variable("Rho_angle", values=rho_angle_vals),
    ]
    ds.rois = [
        {
            "indx": 1,
            "label": (6.0, 4.0),
            "vertices": np.array([[6.0, 25.0, 25.0, 6.0], [4.0, 4.0, 19.0, 19.0]]),
            "ILow": 1200.0,
            "label 1": "Fiber A",
            "label 2": "",
            "label 3": "",
            "select": True,
        }
    ]
    return ds


class TestPyfigFormat(unittest.TestCase):
    def tearDown(self) -> None:
        plt.close("all")

    def test_version_3_0_1_and_date(self) -> None:
        self.assertEqual(__version__, "3.0.1")
        self.assertEqual(__version_date__, "December 31, 2026")

    def test_roundtrip_all_four_figure_types_structured_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            ds = _make_sample_datastack(tmp)
            roi_map = np.ones((ds.height, ds.width), dtype=np.int32)
            contours = [
                np.array([[6.0, 4.0], [15.0, 10.0], [24.0, 18.0]], dtype=float)
            ]
            opts = PlotOptions(
                figsize=(5.0, 4.5),
                contrast=2.0,
                colorblind=True,
                show_axes=True,
                show_colorbar=True,
                show_scale_bar=True,
                pixel_size_nm=100.0,
                scale_bar_length_um=1.0,
                scale_bar_location="lower left",
                scale_bar_color="yellow",
                nbins=24,
                step_x=2,
                step_y=2,
                figure_extension=".pyfig",
            )

            # 1. Composite (docked=True -> used to crash with pickle AttributeError)
            res_c = plot_composite(
                ds.vars[0], ds, 0.0, 180.0, opts, show_ui=True, save_to_disk=True, docked=True
            )
            self.assertIsNotNone(res_c)
            comp_file = tmp / "sample_cell_RhoComposite.pyfig"
            self.assertTrue(comp_file.exists())
            self.assertTrue(is_structured_pyfig(comp_file))

            # Verify live zoom bounds snapshot when saving again
            fig_c, _ = res_c  # type: ignore[misc]
            fig_c.axes[0].set_xlim(5.0, 20.0)
            fig_c.axes[0].set_ylim(18.0, 4.0)
            zoomed_file = tmp / "zoomed_comp.pyfig"
            save_figure(fig_c, zoomed_file, ".pyfig")
            with patch("pypolar.io.pyfig.pickle.load") as mock_pload:
                loaded_c = load_pyfig(zoomed_file, docked=True)
                mock_pload.assert_not_called()
            self.assertEqual(loaded_c.type, "Composite")
            self.assertEqual(loaded_c.var, "Rho")
            self.assertAlmostEqual(loaded_c.axes[0].get_xlim()[0], 5.0, places=4)
            self.assertAlmostEqual(loaded_c.axes[0].get_xlim()[1], 20.0, places=4)
            self.assertAlmostEqual(loaded_c.axes[0].get_ylim()[0], 18.0, places=4)
            self.assertAlmostEqual(loaded_c.axes[0].get_ylim()[1], 4.0, places=4)

            # 2. Sticks for non-Rho variable (Psi) preserves Rho orientations too
            res_s = plot_sticks(
                ds.vars[1], ds, 40.0, 180.0, opts, show_ui=True, save_to_disk=True, docked=True
            )
            self.assertIsNotNone(res_s)
            sticks_file = tmp / "sample_cell_Psi_Sticks.pyfig"
            self.assertTrue(is_structured_pyfig(sticks_file))
            spec_s = read_pyfig_spec(sticks_file)
            self.assertIsNotNone(spec_s)
            self.assertIsNotNone(spec_s.rho_values)  # type: ignore[union-attr]
            loaded_s = load_pyfig(sticks_file, docked=True)
            self.assertEqual(loaded_s.type, "Sticks")
            self.assertEqual(loaded_s.var, "Psi")
            self.assertEqual(len(loaded_s.axes[0].collections), 1)

            # 3. Histograms: linear Psi and polar1/polar3 Rho_angle
            hist_psi = plot_histogram(
                ds.vars[1], ds, roi_map, 40.0, 180.0, opts, show_ui=True, save_to_disk=True, docked=True
            )
            self.assertEqual(len(hist_psi), 1)
            hist_psi_file = tmp / "sample_cell_HistoPsi.pyfig"
            self.assertTrue(is_structured_pyfig(hist_psi_file))
            loaded_h_psi = load_pyfig(hist_psi_file, docked=True)
            self.assertEqual(loaded_h_psi.type, "Histogram")
            self.assertEqual(len(loaded_h_psi.axes[0].patches), 24)

            hist_ra = plot_histogram(
                ds.vars[2], ds, roi_map, 0.0, 180.0, opts, show_ui=True, save_to_disk=True, docked=True
            )
            self.assertEqual(len(hist_ra), 2)
            hist_ra90_file = tmp / "sample_cell_Histo(0-90)Rho_angle.pyfig"
            self.assertTrue(is_structured_pyfig(hist_ra90_file))
            loaded_h_90 = load_pyfig(hist_ra90_file, docked=True)
            self.assertEqual(loaded_h_90.axes[0].name, "polar")
            self.assertEqual(len(loaded_h_90.axes[0].patches), 24)

            # 4. Intensity with ROIs and edge contours
            res_i = plot_intensity(
                ds, opts, show_ui=True, save_to_disk=True, edge_contours=contours, docked=True
            )
            self.assertIsNotNone(res_i)
            int_file = tmp / "sample_cell_Intensity.pyfig"
            self.assertTrue(is_structured_pyfig(int_file))
            spec_i = read_pyfig_spec(int_file)
            self.assertIsNotNone(spec_i)
            self.assertEqual(len(spec_i.rois), 1)  # type: ignore[union-attr]
            self.assertEqual(len(spec_i.edge_contours or []), 1)  # type: ignore[union-attr]
            loaded_i = load_pyfig(int_file, docked=True)
            self.assertEqual(loaded_i.type, "Intensity")
            self.assertIsNone(loaded_i.var)
            self.assertEqual(len(loaded_i.axes[0].patches), 1)
            self.assertEqual(len(loaded_i.axes[0].collections), 1)

            # Verify archive structure
            with zipfile.ZipFile(int_file, "r") as zf:
                self.assertIn("manifest.json", zf.namelist())
                self.assertIn("arrays.npz", zf.namelist())

    def test_legacy_pickle_and_gzip_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            fig = Figure(figsize=(4, 3))
            ax = fig.add_subplot(111)
            ax.plot([0, 1, 2], [0, 1, 4])
            fig.type = "Composite"  # type: ignore[attr-defined]
            fig.var = "Rho"  # type: ignore[attr-defined]

            raw_legacy = tmp / "legacy_raw.pyfig"
            with raw_legacy.open("wb") as fh:
                pickle.dump(fig, fh)
            self.assertFalse(is_structured_pyfig(raw_legacy))
            spec, loaded = load_pyfig_payload(raw_legacy)
            self.assertIsNone(spec)
            self.assertIsInstance(loaded, Figure)

            gz_legacy = tmp / "legacy_gz.pyfig"
            with gzip.open(gz_legacy, "wb") as gz:
                pickle.dump(fig, gz)
            spec2, loaded2 = load_pyfig_payload(gz_legacy)
            self.assertIsNone(spec2)
            self.assertIsInstance(loaded2, Figure)

            # Fallback save_pyfig on non-PyPOLAR figure strips local closures and writes gzipped pickle
            ax.format_coord = lambda x, y: f"{x},{y}"
            fb_file = tmp / "fallback.pyfig"
            save_pyfig(fig, fb_file)
            self.assertTrue(fb_file.exists())
            reloaded = load_pyfig(fb_file)
            self.assertIsInstance(reloaded, Figure)

    def test_multi_pyfig_drop_classification_and_sync_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            ds = _make_sample_datastack(tmp)
            opts = PlotOptions(figsize=(4.5, 4.5), figure_extension=".pyfig")
            plot_composite(
                ds.vars[0], ds, 0.0, 180.0, opts, show_ui=False, save_to_disk=True
            )
            plot_sticks(
                ds.vars[0], ds, 0.0, 180.0, opts, show_ui=False, save_to_disk=True
            )
            f1 = tmp / "sample_cell_RhoComposite.pyfig"
            f2 = tmp / "sample_cell_Rho_Sticks.pyfig"

            payload = classify_dropped_paths([f1, f2])
            self.assertEqual(payload.kind, "pyfig")
            self.assertEqual(
                payload.paths, sorted([f1, f2], key=lambda p: p.name.lower())
            )

            links = FigureLinkManager()
            fig1 = load_pyfig(f1, docked=True, link_manager=links)
            fig2 = load_pyfig(f2, docked=True, link_manager=links)
            fig1.axes[0].set_xlim(4.0, 16.0)
            self.assertAlmostEqual(fig2.axes[0].get_xlim()[0], 4.0, places=4)
            self.assertAlmostEqual(fig2.axes[0].get_xlim()[1], 16.0, places=4)


class TestPyfigUIIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    def tearDown(self) -> None:
        plt.close("all")

    def test_reopen_docked_pyfigs_live_preferences_and_crop(self) -> None:
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry
        from pypolar.ui.dialogs import CropManagerDialog

        app = QApplication.instance() or QApplication([])
        win = Polarimetry(initial_theme_mode="dark")
        try:
            with tempfile.TemporaryDirectory() as tmp_str:
                tmp = Path(tmp_str)
                ds = _make_sample_datastack(tmp)
                roi_map = np.ones((ds.height, ds.width), dtype=np.int32)
                opts = PlotOptions(
                    figsize=(4.5, 4.5),
                    show_scale_bar=True,
                    pixel_size_nm=100.0,
                    nbins=20,
                    step_x=1,
                    step_y=1,
                    figure_extension=".pyfig",
                )
                plot_sticks(
                    ds.vars[1], ds, 40.0, 180.0, opts, show_ui=False, save_to_disk=True
                )
                plot_histogram(
                    ds.vars[1], ds, roi_map, 40.0, 180.0, opts, show_ui=False, save_to_disk=True
                )
                plot_intensity(
                    ds, opts, show_ui=False, save_to_disk=True
                )

                f_sticks = tmp / "sample_cell_Psi_Sticks.pyfig"
                f_hist = tmp / "sample_cell_HistoPsi.pyfig"
                f_int = tmp / "sample_cell_Intensity.pyfig"

                win.dock_figures_checkbox.setChecked(True)
                win.handle_dropped_paths([f_sticks, f_hist, f_int])
                app.processEvents()

                self.assertEqual(win.open_mode, "Open figure")
                self.assertIsNotNone(win.docked_figures_widget)
                figs = win.docked_figures_widget.figures
                self.assertEqual(len(figs), 3)

                # Titles should be clean (never "None Intensity")
                titles = [win._figure_title(f) for f in figs]
                self.assertTrue(any(t == "Intensity  sample_cell" for t in titles))
                self.assertFalse(any("None" in t for t in titles))

                # Live histogram re-binning without any datastack loaded
                hist_fig = next(f for f in figs if f.type == "Histogram")
                self.assertEqual(len(hist_fig.axes[0].patches), 20)
                win.histo_nbins_spin.setValue(12)
                win.update_histogram_bins()
                self.assertEqual(len(hist_fig.axes[0].patches), 12)

                # Live stick spacing rebuild without any datastack loaded
                sticks_fig = next(f for f in figs if f.type == "Sticks")
                n_before = len(sticks_fig.axes[0].collections[0].get_paths())
                win.stick_x_spin.setValue(2)
                win.stick_y_spin.setValue(2)
                win.pixelsperstick_spinbox_callback()
                n_after = len(sticks_fig.axes[0].collections[0].get_paths())
                self.assertLess(n_after, n_before)

                # Live colorblind toggle without any datastack loaded
                win.colorblind_checkbox.setChecked(True)
                win.colorblind_on_all_figures()
                self.assertEqual(
                    sticks_fig.axes[0].collections[0].get_cmap().name, "viridis"
                )

                # CropManagerDialog detects exact image size of docked reopened .pyfig
                crop_dlg = CropManagerDialog(win)
                try:
                    self.assertEqual(crop_dlg._image_size(), (32, 24))
                finally:
                    crop_dlg.close()

                # Reopening a legacy unmanaged Figure() pickle does NOT crash
                legacy_fig = Figure(figsize=(4, 3))
                legacy_fig.add_subplot(111).plot([0, 1], [1, 2])
                legacy_fig.type = "Composite"  # type: ignore[attr-defined]
                legacy_fig.var = "Rho"  # type: ignore[attr-defined]
                legacy_path = tmp / "legacy_docked.pyfig"
                with legacy_path.open("wb") as fh:
                    pickle.dump(legacy_fig, fh)
                win._open_pyfig_file(legacy_path)
                self.assertEqual(len(win.docked_figures_widget.figures), 4)
        finally:
            win.close_all_figures()
            win.close()


if __name__ == "__main__":
    unittest.main()
