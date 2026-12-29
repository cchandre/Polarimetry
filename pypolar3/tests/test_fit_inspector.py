"""Unit tests for Live Hover Modulation Curve extraction and LiveFitInspectorDialog."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from pypolar.core.analysis import compute_fields
from pypolar.core.models import DataStack, Stack
from pypolar.plotting.figures import (
    PlotOptions,
    canvas_xy_to_pixel,
    extract_pixel_modulation,
    plot_composite,
)


def _make_analyzed_shg_datastack(
    rho_deg: float = 35.0, nangle: int = 18, size: int = 16
) -> DataStack:
    alphas = -np.linspace(0.0, 180.0, nangle, endpoint=False)
    stack = Stack(Path("/tmp/live_fit_sample.tif"))
    stack.nangle, stack.height, stack.width = nangle, size, size
    stack.values = np.full((nangle, size, size), 10.0, dtype=float)
    signal = (
        800.0
        + 320.0 * np.cos(2.0 * np.deg2rad(alphas - rho_deg))
        + 80.0 * np.cos(4.0 * np.deg2rad(alphas - rho_deg))
    )
    rng = np.random.default_rng(7)
    for k in range(nangle):
        stack.values[k, 2 : size - 2, 2 : size - 2] = signal[k]
    stack.values += rng.normal(0.0, 2.0, size=stack.values.shape)
    stack.values = np.clip(stack.values, 1.0, None)
    stack.intensity = stack.get_intensity(dark=0.0)

    ds = DataStack(stack)
    ds.method = "SHG"
    mask = np.zeros((size, size), dtype=bool)
    mask[2 : size - 2, 2 : size - 2] = True
    compute_fields(stack.values, ds, mask, method="SHG")
    return ds


class TestLiveFitInspector(unittest.TestCase):
    def test_canvas_xy_to_pixel_and_extract_pixel_modulation(self) -> None:
        self.assertEqual(canvas_xy_to_pixel(10.4, 12.6, 32, 32), (10, 13))
        # 90-degree figure rotation maps center onto itself
        self.assertEqual(
            canvas_xy_to_pixel(16.0, 16.0, 32, 32, figure_rotation=90.0), (16, 16)
        )

        ds = _make_analyzed_shg_datastack(rho_deg=42.0)
        # Masked corner pixel returns None
        self.assertIsNone(extract_pixel_modulation(ds, 0, 0))
        # Out-of-bounds pixel returns None
        self.assertIsNone(extract_pixel_modulation(ds, 999, 5))

        data = extract_pixel_modulation(
            ds, 8, 8, polar_dir="clockwise", offset_angle=15.0, figure_rotation=0.0
        )
        self.assertIsNotNone(data)
        assert data is not None
        self.assertEqual((data.x, data.y), (8, 8))
        self.assertEqual(data.signal.shape, (18,))
        self.assertEqual(data.signal_fit.shape, (18,))
        self.assertAlmostEqual(data.angles_deg[0], 15.0, places=6)
        self.assertAlmostEqual(data.var_values[0][2], 42.0, delta=0.5)
        self.assertGreater(data.r_squared, 0.99)

    def test_live_fit_inspector_dialog_hover_lock_residuals_and_app_hooks(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry
        from pypolar.ui.fit_inspector import LiveFitInspectorDialog
        from pypolar.ui.widgets import IconRegistry

        app = QApplication.instance() or QApplication([])
        ds = _make_analyzed_shg_datastack(rho_deg=30.0)
        data_a = extract_pixel_modulation(ds, 6, 6)
        data_b = extract_pixel_modulation(ds, 9, 9)
        assert data_a is not None and data_b is not None

        import tempfile
        from unittest.mock import patch
        from PySide6.QtWidgets import QPushButton

        dlg = LiveFitInspectorDialog(IconRegistry())
        try:
            self.assertFalse(hasattr(dlg, "pop_out_btn"))
            self.assertNotIn(
                "Open Full Fit",
                [btn.text() for btn in dlg.findChildren(QPushButton)],
            )
            self.assertFalse(dlg.save_btn.isEnabled())
            self.assertFalse(dlg.save_btn.icon().isNull())
            self.assertTrue(dlg.update_pixel(data_a))
            self.assertTrue(dlg.save_btn.isEnabled())
            self.assertIn("(6, 6)", dlg.coord_label.text())
            self.assertIn("R\u00B2", dlg.metrics_label.text())

            # Duplicate hover on same pixel is a fast no-op
            self.assertFalse(dlg.update_pixel(data_a))

            # Locking prevents hover updates until unlocked
            dlg.lock_switch.setChecked(True)
            self.assertFalse(dlg.update_pixel(data_b))
            self.assertEqual((dlg.current_data.x, dlg.current_data.y), (6, 6))  # type: ignore[union-attr]

            # Save button exports the embedded fit figure via the navigation toolbar dialog
            with tempfile.TemporaryDirectory() as tmp:
                out_png = Path(tmp) / "live_fit_saved.png"
                with patch(
                    "pypolar.plotting.toolbar.QFileDialog.getSaveFileName",
                    return_value=(str(out_png), "Portable Network Graphics (*.png)"),
                ):
                    dlg.save_btn.click()
                self.assertTrue(out_png.is_file())
                self.assertGreater(out_png.stat().st_size, 0)

            # Toggling residuals hides/shows bottom axes cleanly and keeps mathtext alpha x-label
            self.assertIn(r"$\alpha$", dlg._ax_resid.get_xlabel())
            dlg.residuals_switch.setChecked(False)
            self.assertFalse(dlg._ax_resid.get_visible())
            self.assertIn(r"$\alpha$", dlg._ax_signal.get_xlabel())
            dlg.residuals_switch.setChecked(True)
            self.assertTrue(dlg._ax_resid.get_visible())
            self.assertIn(r"$\alpha$", dlg._ax_resid.get_xlabel())

            # Individual Fit also uses mathtext alpha on the primary x-axis
            import matplotlib.pyplot as plt
            from pypolar.plotting.figures import plot_individual_fit

            before = set(plt.get_fignums())
            plot_individual_fit(
                ds,
                6,
                6,
                polar_dir="clockwise",
                offset_angle=0.0,
                figure_rotation=0.0,
            )
            created = [plt.figure(n) for n in plt.get_fignums() if n not in before]
            self.assertEqual(len(created), 1)
            try:
                for ax in created[0].axes:
                    self.assertIn(r"$\alpha$", ax.get_xlabel())
            finally:
                for f in created:
                    plt.close(f)

            # Unlocking allows subsequent hover updates
            dlg.lock_switch.setChecked(False)
            self.assertTrue(dlg.update_pixel(data_b))
            self.assertEqual((dlg.current_data.x, dlg.current_data.y), (9, 9))  # type: ignore[union-attr]
        finally:
            dlg.close()

        # Integration with Polarimetry window & docked Composite figure
        win = Polarimetry()
        try:
            win.datastack = ds
            win.dock_figures_checkbox.setChecked(True)
            win._sync_figures_tab(True)
            assert win.docked_figures_widget is not None

            res = plot_composite(
                ds.vars[0],
                ds,
                0.0,
                180.0,
                PlotOptions(figsize=(4.0, 4.0)),
                show_ui=True,
                save_to_disk=False,
                docked=True,
            )
            assert res is not None
            fig, title = res
            win.docked_figures_widget.add_figure(fig, title)

            win.toggle_live_fit_inspector(True)
            app.processEvents()
            self.assertTrue(win.live_inspector_btn.isChecked())
            self.assertTrue(win._act_live_fit.isChecked())
            self.assertGreaterEqual(len(win._live_fit_cids), 2)
            assert win._live_fit_inspector is not None

            # Simulate hover motion event on Composite axes
            fake_move = SimpleNamespace(inaxes=fig.axes[0], xdata=7.0, ydata=8.0)
            win._on_live_inspector_motion(fake_move, fig.axes[0])  # type: ignore[arg-type]
            self.assertIsNotNone(win._live_fit_inspector.current_data)
            self.assertEqual(
                (
                    win._live_fit_inspector.current_data.x,  # type: ignore[union-attr]
                    win._live_fit_inspector.current_data.y,  # type: ignore[union-attr]
                ),
                (7, 8),
            )
            # Crosshair appears at hovered (x, y)
            xhair = win._live_fit_crosshairs.get(id(fig.axes[0]))
            self.assertIsNotNone(xhair)
            assert xhair is not None
            _canvas, vline, hline = xhair
            self.assertTrue(vline.get_visible())
            self.assertTrue(hline.get_visible())
            self.assertEqual(list(vline.get_xdata()), [7.0, 7.0])
            self.assertEqual(list(hline.get_ydata()), [8.0, 8.0])

            # Single-click while unlocked does not lock; clicking twice (even with dblclick=False) locks pixel
            single_click = SimpleNamespace(
                inaxes=fig.axes[0], xdata=7.0, ydata=8.0, button=1, dblclick=False
            )
            win._on_live_inspector_click(single_click, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
            self.assertFalse(win._live_fit_inspector.is_locked)

            # Second click at same spot locks even if Qt/macOS reported dblclick=False
            win._on_live_inspector_click(single_click, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
            self.assertTrue(win._live_fit_inspector.is_locked)
            self.assertTrue(vline.get_visible())
            # Leaving axes while locked keeps crosshair visible
            win._on_live_inspector_leave(SimpleNamespace(inaxes=fig.axes[0]), fig.axes[0])
            self.assertTrue(vline.get_visible())

            # Single-click while locked unlocks and resumes live hover
            win._live_fit_last_click = None
            win._live_fit_locked_at = 0.0
            win._on_live_inspector_click(single_click, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
            self.assertFalse(win._live_fit_inspector.is_locked)

            # Native dblclick=True also locks immediately and debounce prevents instant unlock
            win._live_fit_last_click = None
            double_click = SimpleNamespace(
                inaxes=fig.axes[0], xdata=7.0, ydata=8.0, button=1, dblclick=True
            )
            win._on_live_inspector_click(double_click, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
            self.assertTrue(win._live_fit_inspector.is_locked)
            # Immediate stray press within debounce window does not unlock
            win._on_live_inspector_click(single_click, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
            self.assertTrue(win._live_fit_inspector.is_locked)

            # Native Qt MouseButtonDblClick event filter on canvas also locks directly
            win._live_fit_inspector.lock_switch.setChecked(False)
            win._live_fit_locked_at = 0.0
            from PySide6.QtCore import QEvent, QPointF, Qt
            from PySide6.QtGui import QMouseEvent

            fig.canvas.draw()
            x_px, y_px = fig.axes[0].transData.transform((8.0, 8.0))
            dpr = float(getattr(fig.canvas, "device_pixel_ratio", 1.0) or 1.0)
            qt_pos = QPointF(
                x_px / dpr, (fig.bbox.height - y_px) / dpr
            )
            qt_dbl = QMouseEvent(
                QEvent.Type.MouseButtonDblClick,
                qt_pos,
                qt_pos,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            self.assertEqual(len(win._live_fit_event_filters), 1)
            _, ev_filter = win._live_fit_event_filters[0]
            ev_filter.eventFilter(fig.canvas, qt_dbl)
            self.assertTrue(win._live_fit_inspector.is_locked)
            self.assertEqual(
                (
                    win._live_fit_inspector.current_data.x,  # type: ignore[union-attr]
                    win._live_fit_inspector.current_data.y,  # type: ignore[union-attr]
                ),
                (8, 8),
            )

            # Hovering a NaN / masked pixel clears all curves into empty figures
            win._live_fit_inspector.lock_switch.setChecked(False)
            fake_nan_move = SimpleNamespace(inaxes=fig.axes[0], xdata=0.0, ydata=0.0)
            win._on_live_inspector_motion(fake_nan_move, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
            self.assertIsNone(win._live_fit_inspector.current_data)
            self.assertFalse(win._live_fit_inspector.save_btn.isEnabled())
            for line in (
                win._live_fit_inspector._line_meas,
                win._live_fit_inspector._line_fit,
                win._live_fit_inspector._line_res,
                win._live_fit_inspector._line_sig_hi,
                win._live_fit_inspector._line_sig_lo,
            ):
                self.assertEqual(len(line.get_xdata()), 0)

            # Valid hover repopulates; activating Zoom stops hover updates and hides crosshair
            win._on_live_inspector_motion(fake_move, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
            self.assertIsNotNone(win._live_fit_inspector.current_data)
            self.assertEqual(
                (
                    win._live_fit_inspector.current_data.x,  # type: ignore[union-attr]
                    win._live_fit_inspector.current_data.y,  # type: ignore[union-attr]
                ),
                (7, 8),
            )
            tb = getattr(fig.canvas, "toolbar", None)
            assert tb is not None
            tb.zoom()
            try:
                fake_move_other = SimpleNamespace(
                    inaxes=fig.axes[0], xdata=9.0, ydata=9.0
                )
                win._on_live_inspector_motion(
                    fake_move_other, fig.axes[0], fig.canvas  # type: ignore[arg-type]
                )
                # Still on (7, 8), not updated to (9, 9), and crosshair hidden
                self.assertEqual(
                    (
                        win._live_fit_inspector.current_data.x,  # type: ignore[union-attr]
                        win._live_fit_inspector.current_data.y,  # type: ignore[union-attr]
                    ),
                    (7, 8),
                )
                self.assertFalse(vline.get_visible())
                # Double-click while Zoom is active does not lock
                win._on_live_inspector_click(double_click, fig.axes[0], fig.canvas)  # type: ignore[arg-type]
                self.assertFalse(win._live_fit_inspector.is_locked)
            finally:
                tb.reset_mode()

            # Closing inspector cleans up hooks, event filters, crosshairs, unchecks toggle, and refreshes status bar
            self.assertIn("Live Fit Inspector", win.status_label.text())
            win.toggle_live_fit_inspector(False)
            app.processEvents()
            self.assertFalse(win.live_inspector_btn.isChecked())
            self.assertEqual(len(win._live_fit_cids), 0)
            self.assertEqual(len(win._live_fit_event_filters), 0)
            self.assertEqual(len(win._live_fit_crosshairs), 0)
            self.assertNotIn("Live Fit Inspector", win.status_label.text())
            self.assertEqual(win.status_label.text(), win._default_status_message())

            # Closing via window X (closeEvent -> closed signal) also refreshes status bar
            win.toggle_live_fit_inspector(True)
            app.processEvents()
            self.assertIn("Live Fit Inspector", win.status_label.text())
            assert win._live_fit_inspector is not None
            win._live_fit_inspector.close()
            app.processEvents()
            self.assertNotIn("Live Fit Inspector", win.status_label.text())
            self.assertEqual(win.status_label.text(), win._default_status_message())

            # Transient status messages automatically revert to the default status
            win._update_status_bar("Temporary notice", timeout_ms=25)
            self.assertEqual(win.status_label.text(), "Temporary notice")
            self.assertTrue(win._status_reset_timer.isActive())
            win._status_reset_timer.timeout.emit()
            self.assertEqual(win.status_label.text(), win._default_status_message())

            # Live Fit Inspector is enabled only for 1PF
            self.assertTrue(win.live_inspector_btn.isEnabled())
            self.assertTrue(win._act_live_fit.isEnabled())
            win._apply_method_silently("SHG")
            self.assertFalse(win.live_inspector_btn.isEnabled())
            self.assertFalse(win._act_live_fit.isEnabled())
            win.toggle_live_fit_inspector(True)
            self.assertFalse(win.live_inspector_btn.isChecked())
            win._apply_method_silently("1PF")
            self.assertTrue(win.live_inspector_btn.isEnabled())
            self.assertTrue(win._act_live_fit.isEnabled())
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
