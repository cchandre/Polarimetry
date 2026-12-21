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


if __name__ == "__main__":
    unittest.main()
