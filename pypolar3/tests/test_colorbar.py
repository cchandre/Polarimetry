"""Unit tests for pypolar.plotting.colorbar and ColorbarDialog."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import matplotlib as mpl
from PIL import Image

from pypolar.plotting.colorbar import (
    COLORBAR_VARIABLES,
    ColorbarSpec,
    build_colorbar_figure,
    save_colorbar_figure,
)


class TestColorbarGenerator(unittest.TestCase):
    def test_all_variables_and_allowed_types_build_without_mutating_rcparams(self) -> None:
        orig_lw = mpl.rcParams["axes.linewidth"]
        orig_edge = mpl.rcParams["axes.edgecolor"]
        orig_weight = mpl.rcParams["font.weight"]

        for var_name, info in COLORBAR_VARIABLES.items():
            for cbar_type in info.allowed_types:
                spec = ColorbarSpec(
                    variable=var_name,
                    colorbar_type=cbar_type,
                    color="k",
                    label_side="bottom" if cbar_type != "vertical" else "right",
                    colorblind=True,
                    nbr_ticks=5,
                )
                fig = build_colorbar_figure(spec)
                self.assertEqual(len(fig.axes), 1)
                ax = fig.axes[0]
                if cbar_type.startswith("polar"):
                    self.assertEqual(ax.name, "polar")
                else:
                    self.assertEqual(ax.name, "rectilinear")

        # Global rcParams must remain untouched
        self.assertEqual(mpl.rcParams["axes.linewidth"], orig_lw)
        self.assertEqual(mpl.rcParams["axes.edgecolor"], orig_edge)
        self.assertEqual(mpl.rcParams["font.weight"], orig_weight)

    def test_label_side_none_and_validation_errors(self) -> None:
        for var, cbar_type in (
            ("Rho", "polar180"),
            ("Eta", "polar90"),
            ("Rho", "horizontal"),
            ("Psi", "vertical"),
        ):
            fig_none = build_colorbar_figure(
                ColorbarSpec(variable=var, colorbar_type=cbar_type, label_side="none")
            )
            ax = fig_none.axes[0]
            tick_labels = (
                [t.get_text() for t in ax.get_yticklabels()]
                if cbar_type == "vertical"
                else [t.get_text() for t in ax.get_xticklabels()]
            )
            self.assertTrue(
                all(lbl == "" for lbl in tick_labels),
                f"Expected empty tick labels for {var}/{cbar_type} with label_side='none'",
            )

        with self.assertRaises(ValueError):
            build_colorbar_figure(ColorbarSpec(variable="UnknownVar"))
        with self.assertRaises(ValueError):
            build_colorbar_figure(ColorbarSpec(variable="Psi", colorbar_type="polar180"))
        with self.assertRaises(ValueError):
            build_colorbar_figure(ColorbarSpec(variable="Rho", color="not-a-color"))

    def test_save_colorbar_figure_transparent_png_and_tif(self) -> None:
        spec = ColorbarSpec(
            variable="Eta",
            colorbar_type="polar90",
            color="w",
            resolution=150,
            save_extension=".png",
        )
        self.assertEqual(spec.default_filename(), "EtaColorbar.png")
        self.assertEqual(spec.effective_range(), (0.0, 90.0))

        fig = build_colorbar_figure(spec)
        with tempfile.TemporaryDirectory() as tmp:
            png_path = save_colorbar_figure(fig, Path(tmp) / "eta.png", dpi=150, transparent=True)
            tif_path = save_colorbar_figure(fig, Path(tmp) / "eta.tif", dpi=150, transparent=True)
            self.assertTrue(png_path.is_file())
            self.assertTrue(tif_path.is_file())
            with Image.open(png_path) as im:
                self.assertEqual(im.mode, "RGBA")
                # Corner pixel should be transparent
                self.assertEqual(im.getpixel((0, 0))[3], 0)

    def test_colorbar_dialog_updates_types_and_opens_new_figure_window(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.colorbar_dialog import ColorbarDialog
        from pypolar.ui.widgets import IconRegistry

        from matplotlib.colors import to_hex

        from pypolar.theme import DARK_PALETTE, LIGHT_PALETTE, apply_theme

        app = QApplication.instance() or QApplication([])
        apply_theme(app, theme_mode="dark")
        dlg = ColorbarDialog(IconRegistry(), initial_colorblind=False)
        self.assertEqual(dlg.variable_combo.currentText(), "Rho")
        self.assertEqual(dlg.type_combo.currentText(), "horizontal")
        self.assertEqual(
            [dlg.color_combo.itemText(i) for i in range(dlg.color_combo.count())],
            ["black", "white"],
        )
        # Axis/text color defaults opposite to active theme (white in dark mode)
        self.assertEqual(dlg.color_combo.currentText(), "white")
        self.assertEqual(dlg.font_combo.currentText(), "Nunito")
        self.assertEqual(dlg.ticks_spin.value(), 10)
        dlg.show()
        app.processEvents()
        for spin in (
            dlg.vmin_spin,
            dlg.vmax_spin,
            dlg.ticks_spin,
            dlg.figsize_spin,
            dlg.aspect_spin,
            dlg.font_size_spin,
        ):
            self.assertGreaterEqual(spin.width(), 116)
            self.assertLessEqual(spin.width(), 124)

        # Live preview renders on open with compact height and matches the active theme card background
        self.assertLessEqual(dlg.preview_frame.height(), 110)
        self.assertLessEqual(dlg.height(), 680)
        self.assertIsNotNone(dlg._preview_canvas)
        self.assertTrue(dlg.preview_error_label.isHidden())
        self.assertTrue(dlg.refresh_preview())
        assert dlg._preview_canvas is not None
        self.assertEqual(
            to_hex(dlg._preview_canvas.figure.get_facecolor()),
            DARK_PALETTE.bg_card.lower(),
        )
        # Font size updates the live preview interactively across the full spinner range (not capped at 12 pt)
        for pt in (6, 12, 24, 40):
            dlg.font_size_spin.setValue(pt)
            self.assertTrue(dlg.refresh_preview())
            assert dlg._preview_canvas is not None
            tick_sizes = [
                lbl.get_fontsize()
                for lbl in dlg._preview_canvas.figure.axes[0].get_xticklabels()
                if lbl.get_text()
            ]
            self.assertTrue(tick_sizes)
            self.assertEqual(tick_sizes[0], float(pt))
        dlg.font_size_spin.setValue(12)
        self.assertTrue(dlg.refresh_preview())
        apply_theme(app, theme_mode="light")
        dlg.apply_theme_palette()
        assert dlg._preview_canvas is not None
        self.assertEqual(dlg.color_combo.currentText(), "black")
        self.assertEqual(
            to_hex(dlg._preview_canvas.figure.get_facecolor()),
            LIGHT_PALETTE.bg_card.lower(),
        )
        # Newly opened dialog in Light mode also starts with black axis/text color
        dlg_light = ColorbarDialog(IconRegistry(), initial_colorblind=False)
        try:
            self.assertEqual(dlg_light.color_combo.currentText(), "black")
        finally:
            dlg_light.close()
        apply_theme(app, theme_mode="dark")
        dlg.apply_theme_palette()
        self.assertEqual(dlg.color_combo.currentText(), "white")

        # Switching to Psi restricts types to linear only and enforces [0, 180] bounds
        dlg.variable_combo.setCurrentText("Psi")
        types_psi = [dlg.type_combo.itemText(i) for i in range(dlg.type_combo.count())]
        self.assertEqual(types_psi, ["vertical", "horizontal"])
        self.assertEqual((dlg.vmin_spin.minimum(), dlg.vmin_spin.maximum()), (0.0, 180.0))
        self.assertEqual((dlg.vmax_spin.minimum(), dlg.vmax_spin.maximum()), (0.0, 180.0))
        self.assertEqual(dlg.vmin_spin.value(), 40.0)
        self.assertEqual(dlg.vmax_spin.value(), 180.0)
        dlg.vmin_spin.setValue(-50.0)
        dlg.vmax_spin.setValue(300.0)
        self.assertEqual((dlg.vmin_spin.value(), dlg.vmax_spin.value()), (0.0, 180.0))
        self.assertTrue(dlg.refresh_preview())
        # Vertical colorbar displays as a 90° CW rotated horizontal preview (perpendicular labels) while keeping spec vertical
        dlg.type_combo.setCurrentText("vertical")
        self.assertTrue(dlg.refresh_preview())
        assert dlg._preview_canvas is not None
        self.assertEqual(dlg.current_spec().colorbar_type, "vertical")
        self.assertIn("rotated preview", dlg.preview_info_label.text())
        prev_ax = dlg._preview_canvas.figure.axes[0]
        self.assertLess(float(prev_ax.get_aspect()), 1.0)
        rot_ticks = [
            lbl.get_rotation() % 360.0
            for lbl in prev_ax.get_xticklabels()
            if lbl.get_text()
        ]
        self.assertTrue(rot_ticks)
        self.assertEqual(rot_ticks[0], 270.0)

        # S2 enforces [0, 1], S4 and S_SHG enforce [-1, 1]
        for var_name, expected_lim in (
            ("S2", (0.0, 1.0)),
            ("S4", (-1.0, 1.0)),
            ("S_SHG", (-1.0, 1.0)),
        ):
            dlg.variable_combo.setCurrentText(var_name)
            self.assertEqual(
                (dlg.vmin_spin.minimum(), dlg.vmin_spin.maximum()), expected_lim
            )
            self.assertEqual(
                (dlg.vmax_spin.minimum(), dlg.vmax_spin.maximum()), expected_lim
            )
            dlg.vmin_spin.setValue(-5.0)
            dlg.vmax_spin.setValue(5.0)
            self.assertEqual(
                (dlg.vmin_spin.value(), dlg.vmax_spin.value()), expected_lim
            )

        # Invalid bounds (vmax <= vmin) show inline preview error gracefully
        dlg.variable_combo.setCurrentText("Psi")
        dlg.vmin_spin.setValue(180.0)
        dlg.vmax_spin.setValue(40.0)
        self.assertFalse(dlg.refresh_preview())
        self.assertFalse(dlg.preview_error_label.isHidden())

        # Reset Defaults restores valid preview
        dlg.reset_defaults()
        self.assertTrue(dlg.preview_error_label.isHidden())

        # Switching to Eta -> polar90 disables aspect ratio and sets [0, 90]
        dlg.variable_combo.setCurrentText("Eta")
        dlg.type_combo.setCurrentText("polar90")
        self.assertFalse(dlg.aspect_spin.isEnabled())
        self.assertEqual(dlg.vmin_spin.value(), 0.0)
        self.assertEqual(dlg.vmax_spin.value(), 90.0)
        self.assertTrue(dlg.refresh_preview())

        # Clicking outside the window deactivates active spinners and the Resolution (DPI) box
        from PySide6.QtCore import QEvent

        dlg.activateWindow()
        dlg.ticks_spin.setFocus()
        app.processEvents()
        self.assertIsNotNone(dlg.focusWidget())
        QApplication.sendEvent(dlg, QEvent(QEvent.Type.WindowDeactivate))
        app.processEvents()
        self.assertIsNone(dlg.focusWidget())
        self.assertFalse(dlg.ticks_spin.hasFocus())
        self.assertFalse(dlg.ticks_spin.lineEdit().hasFocus())

        dlg.activateWindow()
        dlg.resolution_combo.setFocus()
        app.processEvents()
        res_le = dlg.resolution_combo.lineEdit()
        assert res_le is not None
        self.assertIsNotNone(dlg.focusWidget())
        QApplication.sendEvent(dlg, QEvent(QEvent.Type.WindowDeactivate))
        app.processEvents()
        self.assertIsNone(dlg.focusWidget())
        self.assertFalse(dlg.resolution_combo.hasFocus())
        self.assertFalse(res_le.hasFocus())

        win = dlg.show_colorbar()
        self.assertIsNotNone(win)
        assert win is not None
        self.assertEqual(len(dlg._open_windows), 1)
        app.processEvents()
        dlg.close_colorbar_windows()
        dlg.close()

    def test_polar90_rho_contour_uses_180_degree_colormap_cycle(self) -> None:
        import math
        import matplotlib.pyplot as plt

        spec = ColorbarSpec(
            variable="Rho_contour",
            colorbar_type="polar90",
            value_range=(0.0, 90.0),
            colorblind=False,
        )
        fig = build_colorbar_figure(spec)
        try:
            mesh = fig.axes[0].collections[0]
            # Rho_contour spans 0..180° in the colormap (so 90° is half-cycle, not wrapped to 0°)
            self.assertAlmostEqual(float(mesh.norm.vmin), 0.0, places=5)
            self.assertAlmostEqual(float(mesh.norm.vmax), math.pi, places=5)
        finally:
            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
