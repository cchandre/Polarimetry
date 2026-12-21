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
        fig_none = build_colorbar_figure(
            ColorbarSpec(variable="Rho", colorbar_type="polar180", label_side="none")
        )
        labels = [t.get_text() for t in fig_none.axes[0].get_xticklabels()]
        self.assertTrue(all(lbl == "" for lbl in labels))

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

        app = QApplication.instance() or QApplication([])
        dlg = ColorbarDialog(IconRegistry(), initial_colorblind=False)
        self.assertEqual(dlg.variable_combo.currentText(), "Rho")
        self.assertEqual(dlg.type_combo.currentText(), "horizontal")

        # Live preview renders on open and updates cleanly across parameter changes
        self.assertIsNotNone(dlg._preview_canvas)
        self.assertTrue(dlg.preview_error_label.isHidden())
        self.assertTrue(dlg.refresh_preview())

        # Switching to Psi restricts types to linear only and updates bounds
        dlg.variable_combo.setCurrentText("Psi")
        types_psi = [dlg.type_combo.itemText(i) for i in range(dlg.type_combo.count())]
        self.assertEqual(types_psi, ["vertical", "horizontal"])
        self.assertEqual(dlg.vmin_spin.value(), 40.0)
        self.assertEqual(dlg.vmax_spin.value(), 180.0)
        self.assertTrue(dlg.refresh_preview())

        # Invalid bounds (vmax <= vmin) show inline preview error gracefully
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

        win = dlg.show_colorbar()
        self.assertIsNotNone(win)
        assert win is not None
        self.assertEqual(len(dlg._open_windows), 1)
        app.processEvents()
        dlg.close_colorbar_windows()
        dlg.close()


if __name__ == "__main__":
    unittest.main()
