"""Unit tests for pypolar.ui.settings (AppSettings, SettingsStore, recent paths)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict

from pypolar.ui.settings import (
    AppSettings,
    SettingsStore,
    prune_missing_paths,
    update_recent_paths,
)


class _FakeQSettings:
    """In-memory stand-in matching the ``QSettings`` subset used by ``SettingsStore``."""

    def __init__(self) -> None:
        self.data: Dict[str, Any] = {}
        self.synced: int = 0

    def contains(self, key: str) -> bool:
        return key in self.data

    def value(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def setValue(self, key: str, value: Any) -> None:
        self.data[key] = value

    def sync(self) -> None:
        self.synced += 1


class TestSettings(unittest.TestCase):
    def test_app_settings_roundtrip_and_store_persistence(self) -> None:
        backend = _FakeQSettings()
        store = SettingsStore(backend=backend)

        original = AppSettings(
            window_width=1360,
            window_height=880,
            window_x=120,
            window_y=80,
            last_dir="/tmp/microscopy",
            method="SHG",
            pixel_size=108,
            show_figures=(True, False, True, False),
            save_figures=(True, True, False, False),
            figure_extension=".png",
            export_extensions=(True, False, True, False),
            per_roi=True,
            show_axes=False,
            show_colorbar=True,
            colorblind=True,
            stick_x=4,
            stick_y=5,
            histo_nbins=45,
            auto_threshold_method="Triangle",
            hist_log_scale=False,
            roi_shape="Ellipse",
            theme_mode="light",
            recent_paths=["/tmp/a.tif", "/tmp/folder"],
        )
        store.save(original)
        self.assertEqual(backend.synced, 1)

        restored = store.load()
        self.assertEqual(restored, original)

    def test_from_mapping_handles_qsettings_string_booleans_and_invalid_values(self) -> None:
        raw = {
            "window/width": "200",  # clamped to min 640
            "window/height": "bad",  # fallback to default
            "analysis/method": "INVALID_METHOD",
            "analysis/pixel_size": "25000",  # clamped to 10000
            "export/figure_extension": ".bmp",  # invalid -> default .pdf
            "export/per_roi": "true",
            "preferences/show_axes": "false",
            "preferences/colorblind": "1",
            "analysis/roi_shape": "Triangle",  # invalid -> default
            "appearance/theme_mode": "neon",  # invalid -> default dark
        }
        parsed = AppSettings.from_mapping(raw)
        self.assertEqual(parsed.window_width, 640)
        self.assertEqual(parsed.method, "1PF")
        self.assertEqual(parsed.pixel_size, 10000)
        self.assertEqual(parsed.figure_extension, ".pdf")
        self.assertTrue(parsed.per_roi)
        self.assertFalse(parsed.show_axes)
        self.assertTrue(parsed.colorblind)
        self.assertEqual(parsed.roi_shape, "Polygon / Freeform")
        self.assertEqual(parsed.theme_mode, "dark")

    def test_update_and_prune_recent_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f1 = root / "a.tif"
            f2 = root / "b.tif"
            f3 = root / "c.tif"
            f1.write_bytes(b"")
            f2.write_bytes(b"")

            recent = update_recent_paths([], f1, max_items=3)
            recent = update_recent_paths(recent, f2, max_items=3)
            recent = update_recent_paths(recent, f3, max_items=3)
            # Moving f1 back to top deduplicates
            recent = update_recent_paths(recent, f1, max_items=3)
            self.assertEqual(recent, [str(f1), str(f3), str(f2)])

            # Cap at max_items=2
            capped = update_recent_paths(recent, root, max_items=2)
            self.assertEqual(capped, [str(root), str(f1)])

            # Prune non-existent f3
            pruned = prune_missing_paths(recent)
            self.assertEqual(pruned, [str(f1), str(f2)])

    def test_save_recent_paths_updates_only_recent_key(self) -> None:
        backend = _FakeQSettings()
        store = SettingsStore(backend=backend)
        store.save_recent_paths(["/tmp/one.tif", "/tmp/two.tif"])
        loaded = store.load()
        self.assertEqual(loaded.recent_paths, ["/tmp/one.tif", "/tmp/two.tif"])

    def test_reopening_app_uses_default_analysis_parameters(self) -> None:
        import os
        from unittest.mock import patch

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        backend = _FakeQSettings()
        store = SettingsStore(backend=backend)
        # Seed store with non-default window size and analysis parameters from a previous session
        store.save(
            AppSettings(
                window_width=1400,
                window_height=980,
                method="SHG",
                pixel_size=120,
                show_figures=(True, True, False, True),
                save_figures=(True, False, True, False),
                figure_extension=".png",
                export_extensions=(True, True, False, False),
                per_roi=True,
                show_axes=False,
                show_colorbar=False,
                show_scale_bar=True,
                scale_bar_length_um=5.0,
                scale_bar_location="upper left",
                scale_bar_color="yellow",
                colorblind=True,
                link_figures=False,
                dock_results=True,
                dock_figures=True,
                stick_x=5,
                stick_y=6,
                histo_nbins=30,
                hist_log_scale=False,
                theme_mode="dark",
            )
        )

        win = Polarimetry()
        try:
            win.settings_store = store
            with patch(
                "pypolar.ui.app.detect_desktop_theme_mode", return_value="light"
            ):
                win._restore_settings()
            app.processEvents()

            # Reopening always restores 2/3 of the active screen height (ignoring saved window_height)
            from PySide6.QtGui import QGuiApplication

            scr = win.screen() or QGuiApplication.primaryScreen()
            if scr is not None:
                expected_h = max(
                    win.minimumHeight(),
                    min(
                        scr.availableGeometry().height(),
                        int(round(scr.geometry().height() * (2.0 / 3.0))),
                    ),
                )
                self.assertEqual(win.height(), expected_h)

            defaults = AppSettings()
            self.assertEqual(win.method_combo.currentText(), defaults.method)
            self.assertEqual(win.pixel_size_spin.value(), defaults.pixel_size)
            self.assertEqual(
                tuple(cb.isChecked() for cb in win.show_checks), defaults.show_figures
            )
            self.assertEqual(
                tuple(cb.isChecked() for cb in win.save_checks), defaults.save_figures
            )
            self.assertEqual(
                win.figure_ext_combo.currentText(), defaults.figure_extension
            )
            self.assertEqual(
                tuple(cb.isChecked() for cb in win.extension_checks),
                defaults.export_extensions,
            )
            self.assertEqual(win.per_roi_check.isChecked(), defaults.per_roi)
            self.assertEqual(win.add_axes_checkbox.isChecked(), defaults.show_axes)
            self.assertEqual(win.colorbar_checkbox.isChecked(), defaults.show_colorbar)
            self.assertEqual(
                win.scale_bar_checkbox.isChecked(), defaults.show_scale_bar
            )
            self.assertEqual(
                win.scale_bar_length_spin.value(), defaults.scale_bar_length_um
            )
            self.assertEqual(win.colorblind_checkbox.isChecked(), defaults.colorblind)
            self.assertEqual(
                win.link_figures_checkbox.isChecked(), defaults.link_figures
            )
            self.assertEqual(
                win.dock_results_checkbox.isChecked(), defaults.dock_results
            )
            self.assertEqual(
                win.dock_figures_checkbox.isChecked(), defaults.dock_figures
            )
            self.assertEqual(win.stick_x_spin.value(), defaults.stick_x)
            self.assertEqual(win.stick_y_spin.value(), defaults.stick_y)
            self.assertEqual(win.histo_nbins_spin.value(), defaults.histo_nbins)
            # Startup theme matches the Desktop theme rather than previous session
            self.assertEqual(win.theme_mode, "light")

            with patch(
                "pypolar.ui.app.detect_desktop_theme_mode", return_value="dark"
            ):
                win._restore_settings()
            self.assertEqual(win.theme_mode, "dark")

            # Mutate analysis parameters and verify _save_settings does not persist them
            win._apply_method_silently("2PF")
            win.pixel_size_spin.setValue(250)
            win.per_roi_check.setChecked(True)
            win.stick_x_spin.setValue(4)
            win._save_settings()

            saved = store.load()
            self.assertEqual(saved.method, defaults.method)
            self.assertEqual(saved.pixel_size, defaults.pixel_size)
            self.assertEqual(saved.per_roi, defaults.per_roi)
            self.assertEqual(saved.stick_x, defaults.stick_x)
        finally:
            win.set_theme_mode("dark")
            win.close()


if __name__ == "__main__":
    unittest.main()
