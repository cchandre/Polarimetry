"""Unit tests for pypolar.theme."""

from __future__ import annotations

import unittest

from pypolar.theme import (
    BG_CARD,
    BG_SIDEBAR,
    BG_WINDOW,
    DEFAULT_FONTNAME,
    LIGHT_PALETTE,
    ORANGE,
    TEXT_PRIMARY,
    build_stylesheet,
    get_palette,
    normalize_theme_mode,
)


class TestTheme(unittest.TestCase):
    def test_build_stylesheet_contains_expected_tokens(self) -> None:
        qss = build_stylesheet()
        self.assertIn(BG_WINDOW, qss)
        self.assertIn(BG_SIDEBAR, qss)
        self.assertIn(BG_CARD, qss)
        self.assertIn(TEXT_PRIMARY, qss)
        self.assertIn(ORANGE[0], qss)
        self.assertIn(DEFAULT_FONTNAME, qss)
        self.assertIn("QFrame#Sidebar", qss)
        self.assertIn("QFrame#Card", qss)
        self.assertIn("QFrame#CardAccentBar", qss)
        self.assertIn('QFrame#CardAccentBar[variant="blue"]', qss)
        self.assertIn("QScrollArea#EdgeDetectionTab QLabel", qss)
        self.assertIn("QScrollArea#EdgeDetectionTab QSpinBox::up-arrow", qss)
        self.assertIn("QLabel#StatusPill", qss)
        self.assertIn("QFrame#EmptyStateBox", qss)
        self.assertIn("QTableWidget", qss)
        self.assertIn("QSpinBox::up-button", qss)
        self.assertIn("QSpinBox::down-button", qss)
        self.assertIn("spin_up_orange.png", qss)
        self.assertIn("spin_down_orange.png", qss)
        self.assertIn("check_dark.png", qss)
        self.assertIn("QScrollBar:horizontal", qss)
        self.assertIn("QFrame#RailDivider", qss)

    def test_build_stylesheet_custom_font_family(self) -> None:
        qss = build_stylesheet(font_family="Inter")
        self.assertIn('"Inter"', qss)

    def test_build_stylesheet_light_theme_mode(self) -> None:
        qss = build_stylesheet(theme_mode="light")
        self.assertIn(LIGHT_PALETTE.bg_window, qss)
        self.assertIn(LIGHT_PALETTE.bg_card, qss)
        self.assertIn(LIGHT_PALETTE.orange[0], qss)
        self.assertIn("spin_down_orange.png", qss)
        self.assertIn("check_light.png", qss)
        self.assertEqual(normalize_theme_mode("LIGHT"), "light")
        self.assertEqual(normalize_theme_mode("unknown"), "dark")
        self.assertEqual(get_palette("light"), LIGHT_PALETTE)

    def test_build_stylesheet_caps_slider_and_spinbox_sizes(self) -> None:
        qss = build_stylesheet()
        self.assertIn("QSlider:horizontal {", qss)
        self.assertIn("max-width: 220px;", qss)
        self.assertIn("QSlider:vertical {", qss)
        self.assertIn("max-height: 160px;", qss)
        self.assertIn("max-width: 160px;", qss)

    def test_matplotlib_figure_theme_adapts_to_dark_and_light(self) -> None:
        from matplotlib.colors import to_hex
        from matplotlib.figure import Figure

        from pypolar.plotting.figures import apply_figure_theme, apply_matplotlib_theme
        from pypolar.theme import DARK_PALETTE

        fig = Figure()
        ax = fig.add_subplot(111)
        ax.set_title("Test")
        ax.set_xlabel("X")

        apply_matplotlib_theme("dark")
        apply_figure_theme(fig, "dark")
        self.assertEqual(to_hex(fig.get_facecolor()), DARK_PALETTE.plot_bg.lower())
        self.assertEqual(to_hex(ax.get_facecolor()), DARK_PALETTE.plot_bg.lower())
        self.assertEqual(to_hex(ax.title.get_color()), DARK_PALETTE.text_primary.lower())

        apply_matplotlib_theme("light")
        apply_figure_theme(fig, "light")
        self.assertEqual(to_hex(fig.get_facecolor()), LIGHT_PALETTE.plot_bg.lower())
        self.assertEqual(to_hex(ax.get_facecolor()), LIGHT_PALETTE.plot_bg.lower())
        self.assertEqual(to_hex(ax.title.get_color()), LIGHT_PALETTE.text_primary.lower())

        # Restore dark defaults for subsequent tests
        apply_matplotlib_theme("dark")

    def test_detect_desktop_theme_mode_uses_qt_color_scheme_and_fallbacks(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        from pypolar.theme import VALID_THEME_MODES, detect_desktop_theme_mode

        detected = detect_desktop_theme_mode()
        self.assertIn(detected, VALID_THEME_MODES)

        # Verify Qt ColorScheme.Light / ColorScheme.Dark detection when available
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        color_scheme_enum = getattr(Qt, "ColorScheme", None)
        if color_scheme_enum is not None:
            light_hints = SimpleNamespace(colorScheme=lambda: color_scheme_enum.Light)
            dark_hints = SimpleNamespace(colorScheme=lambda: color_scheme_enum.Dark)
            with patch(
                "PySide6.QtGui.QGuiApplication.styleHints", return_value=light_hints
            ):
                self.assertEqual(detect_desktop_theme_mode(), "light")
            with patch(
                "PySide6.QtGui.QGuiApplication.styleHints", return_value=dark_hints
            ):
                self.assertEqual(detect_desktop_theme_mode(), "dark")

    def test_matplotlib_toolbar_uses_pypolar_orange_icons(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from matplotlib.backends.backend_qtagg import (
            FigureCanvasQTAgg,
            NavigationToolbar2QT,
        )
        from matplotlib.figure import Figure
        from PySide6.QtCore import QSize, Qt
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QApplication

        from pypolar.plotting.toolbar import (
            TOOLBAR_ICON_MAP,
            TOOLBAR_VECTOR_ICON_MAP,
            install_pypolar_matplotlib_toolbar,
        )

        QApplication.instance() or QApplication([])
        install_pypolar_matplotlib_toolbar()

        fig = Figure()
        canvas = FigureCanvasQTAgg(fig)
        toolbar = NavigationToolbar2QT(canvas, None)
        try:
            self.assertEqual(toolbar.objectName(), "PyPOLARToolbar")
            self.assertEqual(
                toolbar.toolButtonStyle(), Qt.ToolButtonStyle.ToolButtonIconOnly
            )
            expected = QColor(ORANGE[0])
            all_keys = list(TOOLBAR_ICON_MAP) + [
                k for k in TOOLBAR_VECTOR_ICON_MAP if k in toolbar._actions
            ]
            for key in all_keys:
                action = toolbar._actions.get(key)
                self.assertIsNotNone(action, f"Missing toolbar action '{key}'")
                img = action.icon().pixmap(QSize(22, 22)).toImage()
                self.assertFalse(img.isNull())
                # Verify visible icon pixels are tinted PyPOLAR orange and full-sized
                xs, ys = [], []
                for y in range(img.height()):
                    for x in range(img.width()):
                        c = img.pixelColor(x, y)
                        if c.alpha() > 200:
                            if (
                                abs(c.red() - expected.red()) <= 3
                                and abs(c.green() - expected.green()) <= 3
                                and abs(c.blue() - expected.blue()) <= 3
                            ):
                                xs.append(x)
                                ys.append(y)
                self.assertTrue(
                    bool(xs),
                    f"Toolbar action '{key}' icon was not tinted PyPOLAR orange",
                )
                # Visible glyph should span most of the icon box (not shrunken)
                span_x = (max(xs) - min(xs) + 1) / max(1, img.width())
                span_y = (max(ys) - min(ys) + 1) / max(1, img.height())
                min_span = 0.70 if key in TOOLBAR_VECTOR_ICON_MAP else 0.60
                self.assertGreaterEqual(
                    max(span_x, span_y),
                    min_span,
                    f"Toolbar action '{key}' icon is too small ({span_x:.2f}x{span_y:.2f})",
                )
        finally:
            toolbar.deleteLater()
            canvas.deleteLater()


if __name__ == "__main__":
    unittest.main()
