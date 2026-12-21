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


if __name__ == "__main__":
    unittest.main()
