"""Unit tests for calibrated scale bar overlays, persistence, and live figure updates."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from pypolar.core.models import DataStack, Stack, Variable
from pypolar.core.presets import AnalysisPreset, load_preset, save_preset
from pypolar.plotting.figures import (
    PlotOptions,
    apply_scale_bar,
    compute_scale_bar_spec,
    format_scale_bar_label,
    plot_composite,
    plot_intensity,
    plot_sticks,
    remove_scale_bar,
    resolve_scale_bar_color,
)
from pypolar.ui.settings import AppSettings


def _make_dummy_datastack(width: int = 256, height: int = 256) -> DataStack:
    stack = Stack(Path("/tmp/scalebar_sample.tif"))
    stack.nangle, stack.height, stack.width = 4, height, width
    stack.values = np.ones((4, height, width), dtype=float) * 100.0
    stack.intensity = stack.get_intensity(dark=0.0)
    ds = DataStack(stack)
    ds.method = "1PF"
    ds.vars = [
        Variable("Rho", np.full((height, width), 45.0, dtype=float), ds),
        Variable("Psi", np.full((height, width), 90.0, dtype=float), ds),
    ]
    return ds


class TestCalibratedScaleBar(unittest.TestCase):
    def test_format_and_compute_scale_bar_spec_auto_and_manual(self) -> None:
        self.assertEqual(format_scale_bar_label(500.0), "500 nm")
        self.assertEqual(format_scale_bar_label(5000.0), "5 \u00b5m")
        self.assertEqual(format_scale_bar_label(2500.0), "2.5 \u00b5m")
        self.assertEqual(format_scale_bar_label(2_000_000.0), "2 mm")

        # 256 px @ 100 nm/px -> 25.6 um FOV -> ~20% = 5.12 um -> snaps cleanly to 5 um (50 px)
        spec = compute_scale_bar_spec(256.0, 100.0, length_um=0.0)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertAlmostEqual(spec[0], 50.0, places=6)
        self.assertEqual(spec[1], "5 \u00b5m")

        # Sub-micron FOV: 50 px @ 50 nm/px -> 2.5 um FOV -> snaps to 500 nm (10 px)
        sub_spec = compute_scale_bar_spec(50.0, 50.0, length_um=0.0)
        self.assertIsNotNone(sub_spec)
        assert sub_spec is not None
        self.assertAlmostEqual(sub_spec[0], 10.0, places=6)
        self.assertEqual(sub_spec[1], "500 nm")

        # Explicit user length (2.5 um at 100 nm/px = 25 px)
        manual = compute_scale_bar_spec(256.0, 100.0, length_um=2.5)
        self.assertIsNotNone(manual)
        assert manual is not None
        self.assertAlmostEqual(manual[0], 25.0, places=6)
        self.assertEqual(manual[1], "2.5 \u00b5m")

        # Uncalibrated (pixel_size_nm <= 0) returns None
        self.assertIsNone(compute_scale_bar_spec(256.0, 0.0))
        self.assertIsNone(compute_scale_bar_spec(256.0, -50.0))

    def test_resolve_color_and_apply_remove_on_axes(self) -> None:
        self.assertEqual(resolve_scale_bar_color("white"), "#FFFFFF")
        self.assertEqual(resolve_scale_bar_color("BLACK"), "#000000")
        self.assertEqual(resolve_scale_bar_color("#00FF00"), "#00FF00")
        self.assertEqual(resolve_scale_bar_color("not-a-color"), "#FFFFFF")

        fig, ax = plt.subplots()
        try:
            ax.imshow(np.zeros((100, 100)))
            sb = apply_scale_bar(
                ax,
                show=True,
                pixel_size_nm=100.0,
                length_um=2.0,
                location="upper left",
                color="yellow",
            )
            self.assertIsNotNone(sb)
            self.assertIs(getattr(ax, "_pypolar_scalebar", None), sb)

            # Replacing updates cleanly without leaving duplicates
            sb2 = apply_scale_bar(
                ax,
                show=True,
                pixel_size_nm=100.0,
                length_um=5.0,
                location="lower right",
                color="black",
            )
            self.assertIsNotNone(sb2)
            self.assertEqual(
                len([a for a in ax.artists if a.get_gid() == "pypolar_scalebar"]), 1
            )

            # Toggling off removes artist cleanly
            self.assertIsNone(
                apply_scale_bar(ax, show=False, pixel_size_nm=100.0)
            )
            self.assertEqual(
                len([a for a in ax.artists if a.get_gid() == "pypolar_scalebar"]), 0
            )
            self.assertFalse(remove_scale_bar(ax))
        finally:
            plt.close(fig)

    def test_plot_intensity_composite_and_sticks_render_scale_bar(self) -> None:
        ds = _make_dummy_datastack(128, 128)
        opts_on = PlotOptions(
            figsize=(4.0, 4.0),
            show_scale_bar=True,
            pixel_size_nm=100.0,
            scale_bar_length_um=0.0,
            scale_bar_location="lower right",
            scale_bar_color="white",
            step_x=8,
            step_y=8,
        )
        opts_uncal = PlotOptions(
            figsize=(4.0, 4.0),
            show_scale_bar=True,
            pixel_size_nm=0.0,
        )

        res_int = plot_intensity(ds, opts_on, show_ui=True, save_to_disk=False, docked=True)
        res_comp = plot_composite(
            ds.vars[0], ds, 0.0, 180.0, opts_on, show_ui=True, save_to_disk=False, docked=True
        )
        res_sticks = plot_sticks(
            ds.vars[0], ds, 0.0, 180.0, opts_on, show_ui=True, save_to_disk=False, docked=True
        )
        res_uncal = plot_intensity(ds, opts_uncal, show_ui=True, save_to_disk=False, docked=True)

        assert res_int is not None and res_comp is not None and res_sticks is not None and res_uncal is not None
        for fig, _title in (res_int, res_comp, res_sticks):
            self.assertIsNotNone(getattr(fig.axes[0], "_pypolar_scalebar", None))
        self.assertIsNone(getattr(res_uncal[0].axes[0], "_pypolar_scalebar", None))

    def test_settings_preset_and_live_ui_toggle(self) -> None:
        # AppSettings roundtrip + invalid location fallback
        s = AppSettings(
            pixel_size=120,
            show_scale_bar=True,
            scale_bar_length_um=5.0,
            scale_bar_location="upper right",
            scale_bar_color="cyan",
        )
        restored = AppSettings.from_mapping(s.to_mapping())
        self.assertTrue(restored.show_scale_bar)
        self.assertEqual(restored.scale_bar_length_um, 5.0)
        self.assertEqual(restored.scale_bar_location, "upper right")
        self.assertEqual(restored.scale_bar_color, "cyan")

        invalid = AppSettings.from_mapping(
            {"preferences/scale_bar_location": "center", "preferences/scale_bar_length_um": "-4"}
        )
        self.assertEqual(invalid.scale_bar_location, "lower right")
        self.assertEqual(invalid.scale_bar_length_um, 0.0)

        # AnalysisPreset JSON roundtrip
        preset = AnalysisPreset(
            pixel_size=80,
            show_scale_bar=True,
            scale_bar_length_um=2.0,
            scale_bar_location="lower left",
            scale_bar_color="orange",
        )
        with tempfile.TemporaryDirectory() as tmp:
            p_path = save_preset(preset, Path(tmp) / "sb_params.json")
            loaded = load_preset(p_path)
            self.assertEqual(loaded, preset)

        # Live GUI toggle updates docked Intensity figure immediately
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            ds = _make_dummy_datastack(100, 100)
            win.datastack = ds
            win.pixel_size_spin.setValue(100)
            win.scale_bar_checkbox.setChecked(False)
            win.ontab_intensity(update=False)
            self.assertIsNone(getattr(win.intensity_axis, "_pypolar_scalebar", None))
            win.dock_figures_checkbox.setChecked(True)
            win._sync_figures_tab(True)
            assert win.docked_figures_widget is not None

            res = plot_intensity(
                ds,
                win._current_plot_options(),
                show_ui=True,
                save_to_disk=False,
                docked=True,
            )
            assert res is not None
            fig, title = res
            win.docked_figures_widget.add_figure(fig, title)
            self.assertIsNone(getattr(fig.axes[0], "_pypolar_scalebar", None))

            win.scale_bar_checkbox.setChecked(True)
            app.processEvents()
            self.assertTrue(win.scale_bar_length_spin.isEnabled())
            self.assertIsNotNone(getattr(fig.axes[0], "_pypolar_scalebar", None))
            self.assertIsNotNone(getattr(win.intensity_axis, "_pypolar_scalebar", None))

            win.scale_bar_checkbox.setChecked(False)
            app.processEvents()
            self.assertFalse(win.scale_bar_length_spin.isEnabled())
            self.assertIsNone(getattr(fig.axes[0], "_pypolar_scalebar", None))
            self.assertIsNone(getattr(win.intensity_axis, "_pypolar_scalebar", None))
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
