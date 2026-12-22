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

    def test_ok_buttons_use_standard_icon_and_text_format(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import numpy as np
        from PySide6.QtWidgets import QApplication, QPushButton

        from pypolar.ui.roi_dialogs import RotateROIDialog
        from pypolar.ui.widgets import ActionPromptDialog

        QApplication.instance() or QApplication([])

        # 1. ActionPromptDialog OK button has an icon and standard (non-accent) style
        prompt_dlg = ActionPromptDialog("Test message", ("OK",), title="Info")
        try:
            ok_btns = [
                b for b in prompt_dlg.findChildren(QPushButton) if b.text() == "OK"
            ]
            self.assertEqual(len(ok_btns), 1)
            self.assertFalse(ok_btns[0].icon().isNull())
            self.assertNotEqual(ok_btns[0].property("variant"), "accent")
        finally:
            prompt_dlg.close()

        # 2. ROI transform dialogs (Rotate/Translate/Scale/Enlarge) OK & Cancel buttons have icons & standard style
        dummy_roi = {
            "indx": 1,
            "label": (5.0, 5.0),
            "vertices": np.array([[0.0, 10.0, 10.0, 0.0], [0.0, 0.0, 10.0, 10.0]]),
            "angle": 0.0,
        }
        rot_dlg = RotateROIDialog([dummy_roi], image_size=(20, 20))
        try:
            for label in ("OK", "Cancel"):
                btns = [
                    b for b in rot_dlg.findChildren(QPushButton) if b.text() == label
                ]
                self.assertEqual(len(btns), 1)
                self.assertFalse(btns[0].icon().isNull())
                self.assertNotEqual(btns[0].property("variant"), "accent")
        finally:
            rot_dlg.close()

    def test_sidebar_toggle_wedge_collapses_and_reopens_left_panel(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            win.show()
            app.processEvents()
            self.assertFalse(win.sidebar.isHidden())
            self.assertTrue(win.mini_sidebar.isHidden())
            self.assertTrue(win.sidebar_toggle_btn.sidebar_open)
            self.assertIn("Hide left panel", win.sidebar_toggle_btn.toolTip())

            full_ys = (
                win._sidebar_brand_btn.y(),
                win._sidebar_roi_split.y(),
                win._sidebar_roi_mgr_btn.y(),
                win._sidebar_crop_mgr_btn.y(),
                win.analysis_button.y(),
                win._sidebar_close_figs_btn.y(),
            )

            # Click wedge to collapse left panel -> shows compact 6-icon mini rail aligned with full mode
            win.sidebar_toggle_btn.click()
            app.processEvents()
            self.assertTrue(win.sidebar.isHidden())
            self.assertFalse(win.mini_sidebar.isHidden())
            self.assertFalse(win.sidebar_toggle_btn.sidebar_open)
            self.assertFalse(win._act_toggle_sidebar.isChecked())
            self.assertIn("Show left panel", win.sidebar_toggle_btn.toolTip())
            mini_btns = (
                win.mini_logo_btn,
                win.mini_add_roi_btn,
                win.mini_roi_mgr_btn,
                win.mini_crop_mgr_btn,
                win.mini_analysis_btn,
                win.mini_close_figs_btn,
            )
            for mini_btn, expected_y in zip(mini_btns, full_ys):
                self.assertFalse(mini_btn.icon().isNull())
                self.assertLessEqual(
                    abs(mini_btn.y() - expected_y),
                    2,
                    f"Mini sidebar button y={mini_btn.y()} did not align with full y={expected_y}",
                )

            # Click wedge again to reopen left panel -> hides mini rail
            win.sidebar_toggle_btn.click()
            self.assertFalse(win.sidebar.isHidden())
            self.assertTrue(win.mini_sidebar.isHidden())
            self.assertTrue(win.sidebar_toggle_btn.sidebar_open)
            self.assertTrue(win._act_toggle_sidebar.isChecked())

            # Card buttons have bounded maximum widths and do not stretch across the card
            from PySide6.QtWidgets import QPushButton

            from pypolar.ui.widgets import CardFrame

            for card in win.findChildren(CardFrame):
                for btn in card.findChildren(QPushButton):
                    self.assertLessEqual(
                        btn.maximumWidth(),
                        260,
                        f"Card button '{btn.text()}' lacks a bounded maximumWidth",
                    )

            # About tab uses CardFrames and includes Citation, Shortcuts, Formats & System Info
            from pypolar.ui.platform_integration import (
                collect_system_info,
                format_citation_text,
                format_system_info,
            )

            sys_info = dict(collect_system_info())
            for expected_key in (
                "PyPOLAR",
                "Distribution",
                "Operating System",
                "Python",
                "GUI",
                "NumPy",
                "SciPy",
                "Matplotlib",
            ):
                self.assertIn(expected_key, sys_info)
                self.assertTrue(sys_info[expected_key])
            self.assertIn("PyPOLAR:", format_system_info())
            self.assertIn("RRID:SCR_024681", format_citation_text())
            self.assertTrue(hasattr(win, "copy_sysinfo_btn"))
            self.assertFalse(win.copy_sysinfo_btn.icon().isNull())
            self.assertTrue(hasattr(win, "copy_citation_btn"))
            self.assertFalse(win.copy_citation_btn.icon().isNull())

            # Right-aligned toolbar cursor capsule renders x, y, I, Histogram & Disk Cone readouts cleanly
            from PySide6.QtCore import Qt

            from pypolar.plotting.toolbar import CursorOverlayHUD, parse_cursor_readout

            self.assertEqual(
                parse_cursor_readout("(x=128, y=256)   |   I=12450"),
                [("x", "128", False), ("y", "256", False), ("I", "12450", True)],
            )
            self.assertEqual(
                parse_cursor_readout("(x=10, y=20)\n  \u03C1=45.2\u00B0  |  I=820"),
                [
                    ("x", "10", False),
                    ("y", "20", False),
                    ("\u03C1", "45.2\u00B0", True),
                    ("I", "820", False),
                ],
            )
            self.assertEqual(
                parse_cursor_readout("\u03C1=45.2\u00B0   |   Count=128"),
                [("\u03C1", "45.2\u00B0", True), ("Count", "128", False)],
            )
            self.assertEqual(
                parse_cursor_readout("(B2=0.12, A2=-0.34)\n \u03C1=45\u00B0"),
                [("B2", "0.12", False), ("A2", "-0.34", False), ("\u03C1", "45\u00B0", True)],
            )
            hud = win.intensity_canvas_widget.cursor_hud
            self.assertIs(hud.parent(), win.intensity_canvas_widget.toolbar)
            self.assertTrue(
                hud.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            )
            self.assertTrue(hud.isHidden())
            self.assertTrue(win.intensity_canvas_widget.toolbar._coord_label.isHidden())
            win.intensity_canvas_widget.toolbar.set_message("(x=42, y=99)   |   I=5120")
            app.processEvents()
            self.assertFalse(hud.isHidden())
            self.assertGreater(hud.x(), win.intensity_canvas_widget.toolbar.width() // 2)
            win.intensity_canvas_widget.toolbar.set_message("")
            app.processEvents()
            self.assertTrue(hud.isHidden())

            # Standalone Matplotlib QtAgg toolbars also get the styled cursor capsule
            from matplotlib.backends.backend_qtagg import (
                FigureCanvasQTAgg,
                NavigationToolbar2QT,
            )
            from matplotlib.figure import Figure

            from pypolar.plotting.toolbar import install_pypolar_matplotlib_toolbar

            install_pypolar_matplotlib_toolbar()
            sb_canvas = FigureCanvasQTAgg(Figure())
            sb_tb = NavigationToolbar2QT(sb_canvas, None)
            try:
                self.assertIsInstance(getattr(sb_tb, "cursor_hud", None), CursorOverlayHUD)
                self.assertTrue(sb_tb.cursor_hud.isHidden())
                if getattr(sb_tb, "locLabel", None) is not None:
                    self.assertTrue(sb_tb.locLabel.isHidden())
                sb_tb.set_message("(B2=0.12, A2=-0.34)\n \u03C1=45\u00B0")
                app.processEvents()
                self.assertFalse(sb_tb.cursor_hud.isHidden())
                self.assertEqual(
                    sb_tb.cursor_hud.raw_message, "(B2=0.12, A2=-0.34) \u03C1=45\u00B0"
                )
                sb_tb.set_message("")
                app.processEvents()
                self.assertTrue(sb_tb.cursor_hud.isHidden())
            finally:
                sb_tb.deleteLater()
                sb_canvas.deleteLater()
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
