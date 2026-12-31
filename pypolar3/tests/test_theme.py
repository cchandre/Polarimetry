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
        self.assertIn("font-size: 15px;", qss)

    def test_build_stylesheet_custom_font_family(self) -> None:
        qss = build_stylesheet(font_family="Inter")
        self.assertIn('"Inter"', qss)

    def test_build_stylesheet_light_theme_mode(self) -> None:
        from PIL import Image
        from pypolar.config import ICONS_DIR
        from pypolar.theme import DARK_PALETTE

        qss = build_stylesheet(theme_mode="light")
        self.assertIn(LIGHT_PALETTE.bg_window, qss)
        self.assertIn(LIGHT_PALETTE.bg_card, qss)
        self.assertEqual(DARK_PALETTE.orange, ("#FF7F4F", "#FF9870"))
        self.assertEqual(LIGHT_PALETTE.orange, DARK_PALETTE.orange)
        self.assertIn(LIGHT_PALETTE.orange[0], qss)
        self.assertIn("spin_down_orange.png", qss)
        self.assertIn("check_light.png", qss)
        self.assertEqual(normalize_theme_mode("LIGHT"), "light")
        self.assertEqual(normalize_theme_mode("unknown"), "dark")
        self.assertEqual(get_palette("light"), LIGHT_PALETTE)

        # Verify pre-tinted orange icon assets use exact PyPOLAR orange (#FF7F4F / #FF9870)
        for fname, expected_rgb in (
            ("spin_up_orange.png", (255, 127, 79)),
            ("spin_down_orange.png", (255, 127, 79)),
            ("spin_up_orange_hover.png", (255, 152, 112)),
            ("spin_down_orange_hover.png", (255, 152, 112)),
            ("blur_circular_orange.png", (255, 127, 79)),
        ):
            with Image.open(ICONS_DIR / fname) as im:
                rgba = im.convert("RGBA")
                pixels = (
                    rgba.get_flattened_data()
                    if hasattr(rgba, "get_flattened_data")
                    else rgba.getdata()
                )
                opaque = [(r, g, b) for r, g, b, a in pixels if a > 200]
                self.assertTrue(opaque, f"{fname} has no opaque pixels")
                self.assertTrue(
                    all(rgb == expected_rgb for rgb in opaque),
                    f"{fname} pixels did not match {expected_rgb}",
                )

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
        self.assertEqual(to_hex(fig.get_facecolor()), DARK_PALETTE.figure_bg.lower())
        self.assertEqual(to_hex(ax.get_facecolor()), DARK_PALETTE.figure_bg.lower())
        self.assertEqual(to_hex(ax.title.get_color()), DARK_PALETTE.text_primary.lower())

        apply_matplotlib_theme("light")
        apply_figure_theme(fig, "light")
        self.assertEqual(LIGHT_PALETTE.figure_bg.lower(), "#ffffff")
        self.assertEqual(to_hex(fig.get_facecolor()), "#ffffff")
        self.assertEqual(to_hex(ax.get_facecolor()), "#ffffff")
        self.assertEqual(to_hex(ax.title.get_color()), LIGHT_PALETTE.text_primary.lower())
        self.assertNotEqual(LIGHT_PALETTE.plot_bg.lower(), "#ffffff")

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
            # Startup height is always 2/3 of the active screen height (clamped to min/available)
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
                expected_w = max(
                    win.minimumWidth(),
                    min(
                        scr.availableGeometry().width(),
                        int(round(expected_h * 1.45)),
                    ),
                )
                self.assertEqual(win.height(), expected_h)
                self.assertEqual(win.width(), expected_w)

            win.resize(1120, 760)
            win.show()
            app.processEvents()
            self.assertFalse(win.sidebar.isHidden())
            self.assertEqual(win.sidebar.width(), 212)
            self.assertTrue(win.mini_sidebar.isHidden())
            self.assertTrue(win.sidebar_toggle_btn.sidebar_open)
            self.assertIn("Hide left panel", win.sidebar_toggle_btn.toolTip())

            # All sidebar buttons match dropdown menu height (32 px)
            combo_h = win.method_combo.height()
            self.assertEqual(combo_h, 32)
            for ctrl in (
                win.open_combo,
                win.option_combo,
                win._sidebar_roi_split,
                win._sidebar_roi_mgr_btn,
                win._sidebar_crop_mgr_btn,
                win.analysis_button,
                win._sidebar_close_figs_btn,
            ):
                self.assertEqual(
                    ctrl.height(),
                    combo_h,
                    f"Control {ctrl.objectName() or type(ctrl).__name__} height {ctrl.height()} != combo height {combo_h}",
                )

            full_ys = (
                win._sidebar_brand_btn.y(),
                win.method_combo.y(),
                win.open_combo.y(),
                win.option_combo.y(),
                win._sidebar_roi_split.y(),
                win._sidebar_roi_mgr_btn.y(),
                win._sidebar_crop_mgr_btn.y(),
                win.analysis_button.y(),
                win._sidebar_close_figs_btn.y(),
            )

            # Click wedge to collapse left panel -> shows compact 9-icon mini rail aligned with full mode
            win.sidebar_toggle_btn.click()
            app.processEvents()
            self.assertTrue(win.sidebar.isHidden())
            self.assertFalse(win.mini_sidebar.isHidden())
            self.assertFalse(win.sidebar_toggle_btn.sidebar_open)
            self.assertFalse(win._act_toggle_sidebar.isChecked())
            self.assertIn("Show left panel", win.sidebar_toggle_btn.toolTip())
            mini_btns = (
                win.mini_logo_btn,
                win.mini_method_btn,
                win.mini_open_btn,
                win.mini_mode_btn,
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
            # All compact action/workflow icon buttons share uniform size & sync state
            ref_size = win.mini_roi_mgr_btn.size()
            for mb in (
                win.mini_method_btn,
                win.mini_open_btn,
                win.mini_mode_btn,
                win.mini_add_roi_btn,
                win.mini_crop_mgr_btn,
                win.mini_analysis_btn,
                win.mini_close_figs_btn,
            ):
                self.assertEqual(mb.size(), ref_size)
            self.assertFalse(win.mini_mode_btn.isEnabled())
            win.option_combo.setEnabled(True)
            app.processEvents()
            self.assertTrue(win.mini_mode_btn.isEnabled())
            win.option_combo.setEnabled(False)
            app.processEvents()
            self.assertFalse(win.mini_mode_btn.isEnabled())

            # Background Intensity Removal reset button restores removed_intensity to 0
            win.removed_intensity = 42.0
            win.intensity_removal_label.setText("Removed intensity value = 42")
            self.assertFalse(win.reset_intensity_removal_btn.icon().isNull())
            win.reset_intensity_removal_btn.click()
            app.processEvents()
            self.assertEqual(win.removed_intensity, 0.0)
            self.assertEqual(
                win.intensity_removal_label.text(), "Removed intensity value = 0"
            )

            # Cmd+W / Ctrl+W closes ActionPromptDialog (Edge Detection & Export Mask query windows)
            from PySide6.QtCore import QEvent as _QEv, Qt as _Qt
            from PySide6.QtGui import QKeyEvent as _QKE
            from pypolar.ui.widgets import ActionPromptDialog

            for title, labels in (
                ("Edge Detection", ("Download Mask", "Compute from Threshold", "Cancel")),
                ("Export Mask", ("ROI", "Intensity", "ROI \u00D7 Intensity", "Cancel")),
            ):
                pdlg = ActionPromptDialog(
                    message=f"Test {title}",
                    button_labels=labels,
                    parent=win,
                    title=title,
                    modal=False,
                )
                pdlg.show()
                app.processEvents()
                self.assertTrue(pdlg.isVisible())
                QApplication.sendEvent(
                    pdlg,
                    _QKE(
                        _QEv.Type.KeyPress,
                        _Qt.Key.Key_W,
                        _Qt.KeyboardModifier.ControlModifier,
                        "w",
                    ),
                )
                app.processEvents()
                self.assertFalse(pdlg.isVisible())
                self.assertIsNone(pdlg.selected_label)

            # While analysis is running in compact mode, mini Run Analysis keeps the exact same size
            win._set_analysis_running_ui(True, total=2)
            app.processEvents()
            self.assertEqual(win.mini_analysis_btn.property("variant"), "tool-danger-filled")
            self.assertEqual(win.mini_analysis_btn.size(), ref_size)
            win._set_analysis_running_ui(False)
            app.processEvents()
            self.assertEqual(win.mini_analysis_btn.property("variant"), "tool-primary")
            self.assertEqual(win.mini_analysis_btn.size(), ref_size)

            # Click wedge again to reopen left panel -> hides mini rail
            win.sidebar_toggle_btn.click()
            app.processEvents()
            self.assertFalse(win.sidebar.isHidden())
            self.assertEqual(win.sidebar.width(), 212)
            self.assertTrue(win.mini_sidebar.isHidden())
            self.assertTrue(win.sidebar_toggle_btn.sidebar_open)
            self.assertTrue(win._act_toggle_sidebar.isChecked())

            # Full-sidebar Cancel Analysis keeps exact same size as Run Analysis with filled stop icon
            idle_w, idle_h = win.analysis_button.width(), win.analysis_button.height()
            win._set_analysis_running_ui(True, total=2)
            app.processEvents()
            self.assertEqual(win.analysis_button.property("variant"), "primary-danger")
            self.assertFalse(win.analysis_button.icon().isNull())
            self.assertEqual(win.analysis_button.width(), idle_w)
            self.assertEqual(win.analysis_button.height(), idle_h)
            win._set_analysis_running_ui(False)
            app.processEvents()
            self.assertEqual(win.analysis_button.property("variant"), "primary")
            self.assertEqual(win.analysis_button.width(), idle_w)
            self.assertEqual(win.analysis_button.height(), idle_h)

            # Close Figures cross icon and text are red at rest and white on hover (full & compact, dark & light)
            from PySide6.QtCore import QEvent as _QEvent, QSize as _QSize
            from PySide6.QtGui import QColor as _QColor

            def _opaque_icon_rgbs(btn: object) -> list:
                sz = btn.iconSize()  # type: ignore[attr-defined]
                if not sz.isValid() or sz.isEmpty():
                    sz = _QSize(18, 18)
                img = btn.icon().pixmap(sz).toImage()  # type: ignore[attr-defined]
                return [
                    (c.red(), c.green(), c.blue())
                    for y in range(img.height())
                    for x in range(img.width())
                    for c in (img.pixelColor(x, y),)
                    if c.alpha() > 200
                ]

            orig_mode = win.theme_mode
            for mode in ("dark", "light"):
                win.set_theme_mode(mode)
                app.processEvents()
                p_cur = get_palette(mode)
                qss_cur = build_stylesheet(theme_mode=mode)
                self.assertIn(f"color: {p_cur.danger_text};", qss_cur)
                self.assertIn(
                    f'QPushButton[variant="danger"]:hover {{\n    background-color: {p_cur.red[0]};\n    color: #FFFFFF;\n}}',
                    qss_cur,
                )
                exp_red = _QColor(p_cur.danger_text)
                for cf_btn in (win._sidebar_close_figs_btn, win.mini_close_figs_btn):
                    rest_rgbs = _opaque_icon_rgbs(cf_btn)
                    self.assertTrue(rest_rgbs)
                    self.assertTrue(
                        all(
                            abs(r - exp_red.red()) <= 3
                            and abs(g - exp_red.green()) <= 3
                            and abs(b - exp_red.blue()) <= 3
                            for r, g, b in rest_rgbs
                        )
                    )
                    QApplication.sendEvent(cf_btn, _QEvent(_QEvent.Type.Enter))
                    hover_rgbs = _opaque_icon_rgbs(cf_btn)
                    self.assertTrue(hover_rgbs)
                    self.assertTrue(
                        all(r >= 250 and g >= 250 and b >= 250 for r, g, b in hover_rgbs)
                    )
                    QApplication.sendEvent(cf_btn, _QEvent(_QEvent.Type.Leave))
                    after_rgbs = _opaque_icon_rgbs(cf_btn)
                    self.assertTrue(
                        all(
                            abs(r - exp_red.red()) <= 3
                            and abs(g - exp_red.green()) <= 3
                            and abs(b - exp_red.blue()) <= 3
                            for r, g, b in after_rgbs
                        )
                    )
            win.set_theme_mode(orig_mode)
            app.processEvents()

            # Card buttons have bounded maximum widths and fixed heights invariant to window resize
            from PySide6.QtWidgets import QPushButton, QSizePolicy

            from pypolar.ui.widgets import CardFrame

            for card in win.findChildren(CardFrame):
                for btn in card.findChildren(QPushButton):
                    self.assertLessEqual(
                        btn.maximumWidth(),
                        260,
                        f"Card button '{btn.text()}' lacks a bounded maximumWidth",
                    )

            all_btns = win.findChildren(QPushButton)
            self.assertTrue(all_btns)
            for btn in all_btns:
                self.assertEqual(
                    btn.sizePolicy().verticalPolicy(),
                    QSizePolicy.Policy.Fixed,
                    f"Button '{btn.text() or btn.objectName()}' should have Fixed vertical sizePolicy",
                )
            win.resize(1120, 760)
            app.processEvents()
            heights_before = {
                id(b): b.height() for b in all_btns if b.isVisible() and b.height() > 0
            }
            win.resize(1480, 1080)
            app.processEvents()
            for b in all_btns:
                if id(b) in heights_before and b.isVisible():
                    self.assertEqual(
                        b.height(),
                        heights_before[id(b)],
                        f"Button '{b.text() or b.objectName()}' changed height on window resize "
                        f"({heights_before[id(b)]} -> {b.height()})",
                    )

            # Resizing down to minimum window size succeeds cleanly with scrollbars
            # while left-panel buttons preserve comfortable minimum spacing
            from PySide6.QtWidgets import QFrame, QScrollArea

            win.resize(win.minimumWidth(), win.minimumHeight())
            app.processEvents()
            self.assertEqual(win.width(), win.minimumWidth())
            self.assertEqual(win.height(), win.minimumHeight())
            self.assertGreater(win._sidebar_scroll.verticalScrollBar().maximum(), 0)
            self.assertLess(
                win._brand_title_label.geometry().right(),
                win._version_badge_label.geometry().left(),
            )
            self.assertLessEqual(win._sidebar_brand_btn.y(), 8)
            self.assertEqual(win._sidebar_brand_btn.height(), 36)
            for lbl, cmb in (
                (win._sidebar_method_lbl, win.method_combo),
                (win._sidebar_open_lbl, win.open_combo),
                (win._sidebar_mode_lbl, win.option_combo),
            ):
                self.assertLessEqual(cmb.y() - (lbl.y() + lbl.height()), 4)
            self.assertLessEqual(
                win._sidebar_actions_lbl.y()
                - (win._sidebar_crop_mgr_btn.y() + win._sidebar_crop_mgr_btn.height()),
                16,
            )
            self.assertEqual(win.sidebar.findChildren(QFrame, "CardDivider"), [])
            self.assertEqual(win.mini_sidebar.findChildren(QFrame, "CardDivider"), [])
            self.assertGreaterEqual(
                win._sidebar_roi_mgr_btn.y()
                - (win._sidebar_roi_split.y() + win._sidebar_roi_split.height()),
                8,
            )
            self.assertGreaterEqual(
                win.analysis_button.y()
                - (win._sidebar_crop_mgr_btn.y() + win._sidebar_crop_mgr_btn.height()),
                20,
            )
            self.assertGreaterEqual(
                win._sidebar_close_figs_btn.y()
                - (win.analysis_button.y() + win.analysis_button.height()),
                8,
            )
            # At compact desktop width (940x760), Options/About still fit without horizontal scrolling
            win.resize(940, 760)
            app.processEvents()
            for tab_name in ("Options", "Advanced", "About"):
                tab_idx = next(
                    i
                    for i in range(win.tabs.count())
                    if win.tabs.tabText(i) == tab_name
                )
                win.tabs.setCurrentIndex(tab_idx)
                app.processEvents()
                scroll_area = win.tabs.widget(tab_idx)
                self.assertIsInstance(scroll_area, QScrollArea)
                assert isinstance(scroll_area, QScrollArea)
                if tab_name in ("Options", "About"):
                    self.assertEqual(
                        scroll_area.horizontalScrollBar().maximum(),
                        0,
                        f"{tab_name} tab required horizontal scrolling at 940px width "
                        f"(max={scroll_area.horizontalScrollBar().maximum()})",
                    )
                if tab_name == "Options":
                    for spin in (
                        win.stick_x_spin,
                        win.stick_y_spin,
                        win.histo_nbins_spin,
                        win.scale_bar_length_spin,
                    ):
                        self.assertGreaterEqual(spin.width(), 116)
                        self.assertLessEqual(spin.width(), 124)
                        self.assertGreaterEqual(spin.lineEdit().width(), 44)
                    self.assertEqual(win.figure_grid.columnStretch(0), 0)
                    self.assertGreaterEqual(win.figure_grid.columnStretch(3), 1)
                    self.assertEqual(win.variable_grid.columnStretch(1), 0)
                    self.assertGreaterEqual(win.variable_grid.columnStretch(5), 1)
                    self.assertGreaterEqual(win.figure_ext_combo.minimumWidth(), 140)
                    self.assertLessEqual(win.figure_ext_combo.maximumWidth(), 160)
                    self.assertLessEqual(win.figure_ext_combo.width(), 160)
                    self.assertEqual(
                        win.link_figures_checkbox.text(),
                        "Synchronize zoom / pan across figures",
                    )
                    self.assertEqual(
                        win.dock_figures_checkbox.text(),
                        "Dock figures in Figures tab",
                    )
                    self.assertNotIn("output", win.dock_figures_checkbox.toolTip().lower())

                    # Variables card enforces physical min/max limits for psi (0..180), S2 (0..1), S4 & S (-1..1)
                    win.define_variable_table("1PF")
                    win.variable_bounds_switch.setChecked(True)
                    self.assertTrue(win.variable_min_edits[1].isEnabled())
                    self.assertEqual(win.variable_min_edits[1].validator().fixup("-20"), "0")
                    self.assertEqual(win.variable_max_edits[1].validator().fixup("250"), "180")
                    win.variable_min_edits[1].setText("-10")
                    win.variable_max_edits[1].setText("220")
                    self.assertEqual(win.get_variable(1)[1:], (0.0, 180.0))
                    self.assertEqual(win.variable_min_edits[1].text(), "0")
                    self.assertEqual(win.variable_max_edits[1].text(), "180")

                    win.define_variable_table("SHG")
                    win.variable_bounds_switch.setChecked(True)
                    # S2: [0, 1]
                    win.variable_min_edits[1].setText("-0.5")
                    win.variable_max_edits[1].setText("2.5")
                    self.assertEqual(win.get_variable(1)[1:], (0.0, 1.0))
                    # S4: [-1, 1]
                    win.variable_min_edits[2].setText("-3")
                    win.variable_max_edits[2].setText("3")
                    self.assertEqual(win.get_variable(2)[1:], (-1.0, 1.0))
                    # S: [-1, 1]
                    win.variable_min_edits[3].setText("-1.5")
                    win.variable_max_edits[3].setText("1.5")
                    self.assertEqual(win.get_variable(3)[1:], (-1.0, 1.0))
                    win.define_variable_table("1PF")
                if tab_name == "Advanced":
                    self.assertLessEqual(win.dark_input.maximumWidth(), 104)
                    self.assertLessEqual(win.dark_input.width(), 104)
                    for adv_spin in (
                        win.bin_w_spin,
                        win.bin_h_spin,
                        win.offset_angle_spin,
                        win.stick_rotation_spin,
                        win.figure_rotation_spin,
                        win.reference_angle_spin,
                        win.noise_w_spin,
                        win.noise_h_spin,
                        win.noise_factor_spin,
                    ):
                        self.assertGreaterEqual(adv_spin.width(), 116)
                        self.assertLessEqual(adv_spin.width(), 124)
                        self.assertGreaterEqual(adv_spin.lineEdit().width(), 44)
                grid_layout = scroll_area.widget().layout()
                assert grid_layout is not None
                self.assertGreaterEqual(grid_layout.horizontalSpacing(), 16)
                self.assertGreaterEqual(grid_layout.verticalSpacing(), 16)
            win.tabs.setCurrentIndex(0)
            app.processEvents()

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

            # System Information, Keyboard Shortcuts & Supported File Formats labels expand with window width
            about_idx = next(
                i for i in range(win.tabs.count()) if win.tabs.tabText(i) == "About"
            )
            win.tabs.setCurrentIndex(about_idx)
            win.resize(win.minimumWidth(), win.minimumHeight())
            app.processEvents()
            sys_narrow_w = win._about_sys_value_labels[0].width()
            short_narrow_w = win._about_shortcut_desc_labels[0].width()
            fmt_narrow_w = win._about_format_desc_labels[1].width()
            win.resize(1400, win.minimumHeight())
            app.processEvents()
            sys_wide_w = win._about_sys_value_labels[0].width()
            short_wide_w = win._about_shortcut_desc_labels[0].width()
            fmt_wide_w = win._about_format_desc_labels[1].width()
            self.assertGreater(sys_wide_w, sys_narrow_w + 100)
            self.assertGreater(short_wide_w, short_narrow_w + 100)
            self.assertGreater(fmt_wide_w, fmt_narrow_w + 100)
            for lbl in (
                *win._about_sys_value_labels,
                *win._about_shortcut_desc_labels,
                *win._about_format_desc_labels,
            ):
                self.assertGreaterEqual(lbl.maximumWidth(), 16777215)
            win.tabs.setCurrentIndex(0)
            app.processEvents()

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

            # Clicking anywhere on a horizontal or vertical slider jumps directly to that value
            from PySide6.QtCore import QEvent, QPointF
            from PySide6.QtGui import QMouseEvent
            from PySide6.QtWidgets import QSlider

            h_slider = QSlider(Qt.Orientation.Horizontal)
            h_slider.setRange(0, 1000)
            h_slider.setPageStep(10)
            h_slider.setValue(0)
            h_slider.resize(200, 24)
            h_slider.show()
            app.processEvents()
            try:
                click_pt = QPointF(150.0, 12.0)  # 75% across track
                ev_press = QMouseEvent(
                    QEvent.Type.MouseButtonPress,
                    click_pt,
                    click_pt,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                QApplication.sendEvent(h_slider, ev_press)
                self.assertGreater(h_slider.value(), 650)
                self.assertLess(h_slider.value(), 850)
            finally:
                h_slider.close()

            v_slider = QSlider(Qt.Orientation.Vertical)
            v_slider.setRange(0, 100)
            v_slider.setPageStep(5)
            v_slider.setValue(0)
            v_slider.resize(24, 160)
            v_slider.show()
            app.processEvents()
            try:
                # Near top (y=40 of 160 -> ~75% of vertical range since max is at top)
                click_pt_v = QPointF(12.0, 40.0)
                ev_press_v = QMouseEvent(
                    QEvent.Type.MouseButtonPress,
                    click_pt_v,
                    click_pt_v,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                QApplication.sendEvent(v_slider, ev_press_v)
                self.assertGreater(v_slider.value(), 60)
                self.assertLess(v_slider.value(), 90)
            finally:
                v_slider.close()

            # Thresholding/Mask ROIs render black on light background in light mode, white otherwise
            from pathlib import Path

            import numpy as np
            from matplotlib.colors import to_hex

            from pypolar.core.models import DataStack, Stack

            stack = Stack(Path("/tmp/roi_color_test.tif"))
            stack.nangle, stack.height, stack.width = 2, 16, 16
            stack.values = np.ones((2, 16, 16), dtype=float) * 100.0
            stack.intensity = stack.get_intensity(dark=0.0)
            win.stack = stack
            win.datastack = DataStack(stack)
            win.datastack.rois = [
                {
                    "indx": 1,
                    "vertices": np.array([[2.0, 10.0, 10.0, 2.0], [2.0, 2.0, 10.0, 10.0]]),
                    "label": [6.0, 6.0],
                    "select": True,
                }
            ]
            win.set_theme_mode("dark")
            win.no_background_button.setChecked(False)
            win.ontab_intensity(update=False)
            win.ontab_thrsh(update=False)
            self.assertEqual(to_hex(win.thrsh_axis.patches[-1].get_edgecolor()), "#ffffff")
            self.assertEqual(to_hex(win.thrsh_axis.texts[-1].get_color()), "#ffffff")

            # ROI labels are offset strictly outside the ROI boundary (never touching the ROI)
            for roi_ax in (win.intensity_axis, win.thrsh_axis):
                roi_lbl = roi_ax.texts[-1]
                self.assertEqual(roi_lbl.anncoords, "offset points")
                self.assertGreater(abs(roi_lbl.xyann[0]) + abs(roi_lbl.xyann[1]), 0.0)
                self.assertEqual(roi_lbl.xy[1], 2.0)  # topmost ROI vertex y=2.0
                self.assertGreater(roi_lbl.xyann[1], 0.0)  # offset strictly above ROI
                self.assertLessEqual(roi_lbl.xyann[1], 3.5)  # close without touching
                self.assertEqual(roi_lbl.get_va(), "bottom")

            # Focused spinner & entry box QSS uses unified input background and outlines ONLY the text box
            # (up/down arrow boxes never get orange borders)
            qss_dark = build_stylesheet(theme_mode="dark")
            qss_light = build_stylesheet(theme_mode="light")
            for qss_mode, pal in ((qss_dark, get_palette("dark")), (qss_light, get_palette("light"))):
                self.assertIn("QSpinBox QLineEdit, QDoubleSpinBox QLineEdit", qss_mode)
                self.assertIn("QSpinBox QLineEdit:focus, QDoubleSpinBox QLineEdit:focus", qss_mode)
                self.assertIn(f"border: 1px solid {pal.orange[0]};", qss_mode)
                self.assertIn("QComboBox QLineEdit", qss_mode)
                self.assertIn(f"background-color: {pal.bg_input};", qss_mode)
                self.assertNotIn("QSpinBox::down-button:focus", qss_mode)
                self.assertNotIn("QSpinBox::up-button:focus", qss_mode)
                self.assertNotIn("QSpinBox:focus::down-button", qss_mode)
                self.assertNotIn("QSpinBox:focus::up-button", qss_mode)
            self.assertTrue(win.stick_x_spin.lineEdit().hasFrame())
            self.assertTrue(win.bin_w_spin.lineEdit().hasFrame())
            self.assertFalse(win.pixel_size_spin.lineEdit().hasFrame())

            # Light mode uses a darkened light canvas background and keeps ROIs in white
            win.set_theme_mode("light")
            self.assertEqual(to_hex(win.thrsh_axis.patches[-1].get_edgecolor()), "#ffffff")
            self.assertEqual(to_hex(win.thrsh_axis.texts[-1].get_color()), "#ffffff")
            self.assertEqual(to_hex(win.thrsh_fig.get_facecolor()), LIGHT_PALETTE.plot_bg.lower())
            self.assertNotEqual(LIGHT_PALETTE.plot_bg.lower(), LIGHT_PALETTE.bg_window.lower())

            # Enabling/disabling black background in Light mode keeps ROIs in white
            win.no_background_button.click()
            self.assertTrue(win.no_background_button.isChecked())
            self.assertEqual(to_hex(win.thrsh_axis.patches[-1].get_edgecolor()), "#ffffff")
            self.assertEqual(to_hex(win.thrsh_axis.texts[-1].get_color()), "#ffffff")

            win.no_background_button.click()
            self.assertFalse(win.no_background_button.isChecked())
            self.assertEqual(to_hex(win.thrsh_axis.patches[-1].get_edgecolor()), "#ffffff")
            self.assertEqual(to_hex(win.thrsh_axis.texts[-1].get_color()), "#ffffff")

            # Synchronized rotation of Intensity & Thresholding/Mask when Figure angle changes
            asym_stack = Stack(Path("/tmp/rot_sync_test.tif"))
            asym_stack.nangle, asym_stack.height, asym_stack.width = 2, 16, 16
            vals = np.full((2, 16, 16), 10.0, dtype=float)
            # Bright asymmetric block in upper-left quadrant
            vals[:, 2:6, 2:8] = 200.0
            asym_stack.values = vals
            asym_stack.intensity = asym_stack.get_intensity(dark=0.0)
            win.stack = asym_stack
            win.datastack = DataStack(asym_stack)
            win.datastack.rois = [
                {
                    "indx": 1,
                    "vertices": np.array([[2.0, 8.0, 8.0, 2.0], [2.0, 2.0, 6.0, 6.0]]),
                    "label": [5.0, 4.0],
                    "select": True,
                }
            ]
            win.edge_contours = [np.array([[2.0, 2.0], [8.0, 2.0], [8.0, 6.0]])]
            win.ilow_input.setText("100")
            win.figure_rotation_spin.setValue(0.0)
            win.ontab_intensity(update=False)
            win.ontab_thrsh(update=False)
            app.processEvents()
            int_img_0 = np.asarray(win.intensity_im.get_array()).copy()
            thr_img_0 = np.asarray(win.thrsh_im.get_array()).copy()
            thr_alpha_0 = np.asarray(win.thrsh_im.get_alpha()).copy()
            roi_verts_0 = win.thrsh_axis.patches[-1].get_xy().copy()
            edge_x_0 = np.asarray(win.plot_edges[0][0].get_xdata()).copy()

            # Changing Figure angle to 90 deg rotates both tabs synchronously
            win.figure_rotation_spin.setValue(90.0)
            app.processEvents()
            int_img_90 = np.asarray(win.intensity_im.get_array())
            thr_img_90 = np.asarray(win.thrsh_im.get_array())
            thr_alpha_90 = np.asarray(win.thrsh_im.get_alpha())
            self.assertFalse(np.allclose(int_img_90, int_img_0))
            self.assertFalse(np.allclose(thr_img_90, thr_img_0))
            self.assertFalse(np.allclose(thr_alpha_90, thr_alpha_0))
            self.assertTrue(np.allclose(int_img_90, thr_img_90))
            # ROIs match across both Intensity and Thresholding/Mask tabs
            int_roi_90 = win.intensity_axis.patches[-1].get_xy()
            thr_roi_90 = win.thrsh_axis.patches[-1].get_xy()
            self.assertTrue(np.allclose(int_roi_90, thr_roi_90))
            self.assertFalse(np.allclose(thr_roi_90, roi_verts_0))
            # Edge contours also rotate on Thresholding/Mask tab
            edge_x_90 = np.asarray(win.plot_edges[0][0].get_xdata())
            self.assertFalse(np.allclose(edge_x_90, edge_x_0))
            # Coordinate helpers treat Thresholding/Mask as rotated symmetrically with Intensity
            self.assertEqual(win._canvas_fig_rotation(win.intensity_axis), 90.0)
            self.assertEqual(win._canvas_fig_rotation(win.thrsh_axis), 90.0)
            rx, ry = win._canvas_to_roi_xy(win.thrsh_axis, 4.0, 12.0)
            cx, cy = win._roi_to_canvas_xy(win.thrsh_axis, rx, ry)
            self.assertAlmostEqual(cx, 4.0, places=5)
            self.assertAlmostEqual(cy, 12.0, places=5)
            # Resetting Figure angle back to 0 restores original orientation on both tabs
            win.figure_rotation_spin.setValue(0.0)
            app.processEvents()
            self.assertTrue(np.allclose(np.asarray(win.intensity_im.get_array()), int_img_0))
            self.assertTrue(np.allclose(np.asarray(win.thrsh_im.get_array()), thr_img_0))
            self.assertTrue(np.allclose(np.asarray(win.thrsh_im.get_alpha()), thr_alpha_0))
            delattr(win, "edge_contours")

            # ROI Manager uses centered QCheckBox widgets in Select & Delete columns (and has no More button)
            from PySide6.QtWidgets import QCheckBox

            from pypolar.ui.roi_manager import ROIManager

            rois_sample = [
                {
                    "indx": 1,
                    "ILow": "10",
                    "label 1": "A",
                    "label 2": "",
                    "label 3": "",
                    "vertices": np.array([[1.0, 5.0, 5.0, 1.0], [1.0, 1.0, 5.0, 5.0]]),
                    "label": [3.0, 3.0],
                    "select": True,
                },
                {
                    "indx": 2,
                    "ILow": "20",
                    "label 1": "B",
                    "label 2": "",
                    "label 3": "",
                    "vertices": np.array([[6.0, 10.0, 10.0, 6.0], [6.0, 6.0, 10.0, 10.0]]),
                    "label": [8.0, 8.0],
                    "select": False,
                },
            ]
            roi_mgr = ROIManager(rois_sample, win.icons)
            try:
                self.assertFalse(hasattr(roi_mgr, "more_button"))
                sel0 = roi_mgr._cell_checkbox(0, ROIManager.COL_SELECT)
                sel1 = roi_mgr._cell_checkbox(1, ROIManager.COL_SELECT)
                del0 = roi_mgr._cell_checkbox(0, ROIManager.COL_DELETE)
                self.assertIsInstance(sel0, QCheckBox)
                self.assertIsInstance(sel1, QCheckBox)
                self.assertIsInstance(del0, QCheckBox)
                assert sel0 is not None and sel1 is not None and del0 is not None
                self.assertTrue(sel0.isChecked())
                self.assertFalse(sel1.isChecked())
                self.assertFalse(del0.isChecked())
                cell_w = roi_mgr.table.cellWidget(0, ROIManager.COL_SELECT)
                assert cell_w is not None and cell_w.layout() is not None
                self.assertEqual(cell_w.layout().alignment(), Qt.AlignmentFlag.AlignCenter)
                for col_idx in range(len(ROIManager.FIELD_KEYS)):
                    cell_item = roi_mgr.table.item(0, col_idx)
                    assert cell_item is not None
                    self.assertEqual(
                        int(cell_item.textAlignment()),
                        int(Qt.AlignmentFlag.AlignCenter),
                    )

                # Add ROI tooltip reminds users to threshold before drawing & specifies "rotate while drawing"
                self.assertIn(
                    "If thresholding, always threshold before adding an ROI",
                    win.add_roi_button.toolTip(),
                )
                self.assertIn("rotate while drawing", win.add_roi_button.toolTip())

                # ROI Manager deactivates the active cell when clicking outside it or outside the window
                roi_mgr.show()
                roi_mgr.activateWindow()
                roi_mgr.table.setCurrentCell(0, 2)
                app.processEvents()
                self.assertEqual(roi_mgr.table.currentRow(), 0)
                QApplication.sendEvent(roi_mgr, QEvent(QEvent.Type.WindowDeactivate))
                app.processEvents()
                self.assertEqual(roi_mgr.table.currentRow(), -1)
                self.assertEqual(len(roi_mgr.table.selectedItems()), 0)

                # Histogram mean ± std result text is horizontally centered with respect to the histogram axis
                # and normal histograms (Psi, S2, S4, S_SHG) keep the bottom xlabel fully inside the figure
                from matplotlib.backends.backend_agg import FigureCanvasAgg
                from matplotlib.figure import Figure as MplFigure

                from pypolar.core.models import Variable

                for htype, var_name in (
                    ("normal", "Psi"),
                    ("normal", "S2"),
                    ("normal", "S4"),
                    ("normal", "S_SHG"),
                    ("polar1", "Rho"),
                    ("polar2", "Eta"),
                    ("polar3", "Rho_contour"),
                ):
                    h_var = Variable(var_name, np.full((4, 4), 45.0 if htype != "normal" or var_name == "Psi" else 0.5))
                    h_fig = MplFigure(figsize=(5.5, 5.5))
                    FigureCanvasAgg(h_fig)
                    h_var.histo(
                        np.ones((4, 4), dtype=bool),
                        htype=htype,
                        vmin=0.0 if var_name not in ("S4", "S_SHG") else -1.0,
                        vmax=180.0 if var_name in ("Rho", "Rho_contour", "Psi") else (90.0 if var_name == "Eta" else 1.0),
                        fig=h_fig,
                    )
                    ann = h_fig.axes[0].texts[0]
                    self.assertEqual(ann.get_ha(), "center")
                    self.assertAlmostEqual(float(ann.xy[0]), 0.5, places=6)
                    if htype == "normal":
                        h_fig.canvas.draw()
                        renderer = h_fig.canvas.get_renderer()
                        lbl_bbox = h_fig.axes[0].xaxis.label.get_window_extent(renderer)
                        self.assertGreaterEqual(lbl_bbox.y0, 0.0)
                        self.assertGreater(h_fig.axes[0].get_position().y0, 0.12)

                # Dropping a mask or ROI resets Ilow to 0 before rendering Thresholding/Mask
                import tempfile

                from PIL import Image as PilImage

                from pypolar.io.writers import save_rois_pyroi

                with tempfile.TemporaryDirectory() as tmp_drop:
                    tmp_dir = Path(tmp_drop)
                    mask_png = tmp_dir / "drop_mask.png"
                    arr_mask = np.zeros((16, 16), dtype=np.uint8)
                    arr_mask[4:12, 4:12] = 255
                    PilImage.fromarray(arr_mask).save(mask_png)

                    win.tabs.setCurrentIndex(0)
                    win.ilow_slider.setValue(500)
                    win.ilow_input.setText("150")
                    win.handle_dropped_paths([mask_png])
                    self.assertEqual(win.ilow_input.text(), "0")
                    self.assertEqual(win.ilow_slider.value(), 0)
                    self.assertEqual(win.tabs.currentIndex(), 1)

                    roi_file = tmp_dir / "drop_rois.pyroi"
                    save_rois_pyroi(rois_sample, roi_file)
                    win.tabs.setCurrentIndex(0)
                    win.ilow_slider.setValue(500)
                    win.ilow_input.setText("150")
                    win.handle_dropped_paths([roi_file])
                    self.assertEqual(win.ilow_input.text(), "0")
                    self.assertEqual(win.ilow_slider.value(), 0)
                    self.assertEqual(win.option_combo.currentText(), "ROI")
                    self.assertEqual(win.tabs.currentIndex(), 1)
                    self.assertEqual(len(win.datastack.rois), 2)

                    # Dropping a mask erases ROIs, sets Analysis Mode to Mask, and resets Ilow to 0
                    win.ilow_slider.setValue(400)
                    win.ilow_input.setText("120")
                    win.handle_dropped_paths([mask_png])
                    self.assertEqual(win.ilow_input.text(), "0")
                    self.assertEqual(win.ilow_slider.value(), 0)
                    self.assertEqual(win.option_combo.currentText(), "Mask")
                    self.assertEqual(win.datastack.rois, [])

                    # Selecting Thresholding removes mask and ROIs and resets Ilow to 0
                    win.datastack.rois = list(rois_sample)
                    win.ilow_slider.setValue(500)
                    win.ilow_input.setText("150")
                    win.option_combo.setCurrentText("Thresholding")
                    win._on_option_activated(win.option_combo.currentIndex())
                    self.assertEqual(win.option_combo.currentText(), "Thresholding")
                    self.assertIsNone(win.maskfile)
                    self.assertIsNone(win.roifile)
                    self.assertEqual(win.datastack.rois, [])
                    self.assertTrue(np.all(win._seg_mask == 1))
                    self.assertEqual(win.ilow_input.text(), "0")
                    self.assertEqual(win.ilow_slider.value(), 0)
                from pypolar.ui.dialogs import CropManagerDialog

                crop_dlg = CropManagerDialog(win)
                try:
                    crop_dlg.show()
                    app.processEvents()
                    resize_btn = next(
                        b
                        for b in crop_dlg.findChildren(QPushButton)
                        if b.text() == "Resize"
                    )
                    self.assertIn(
                        "double-click a figure to define it as the active one",
                        resize_btn.toolTip(),
                    )
                    # Crop Manager uses 1-based minimums, compact 4-digit spinners, and tight xlim/ylim spacing
                    for sb in crop_dlg.spinboxes:
                        self.assertEqual(sb.minimum(), 1)
                        self.assertTrue(sb.lineEdit().hasFrame())
                        self.assertLessEqual(sb.width(), 124)
                        self.assertGreaterEqual(sb.lineEdit().width(), 44)
                    self.assertEqual(crop_dlg.current_limits(), (1, 16, 1, 16))
                    xlim_gap = crop_dlg.spinboxes[0].x() - (
                        crop_dlg._xlim_label.x() + crop_dlg._xlim_label.width()
                    )
                    self.assertLessEqual(xlim_gap, 12)
                    left_margin = crop_dlg._xlim_label.x()
                    right_margin = crop_dlg.width() - (
                        crop_dlg.spinboxes[1].x() + crop_dlg.spinboxes[1].width()
                    )
                    self.assertLessEqual(abs(left_margin - right_margin), 2)
                    self.assertLessEqual(crop_dlg.width(), 560)
                    # Cmd+W (macOS) / Ctrl+W (Windows & Linux) closes Crop Manager
                    from PySide6.QtGui import QKeyEvent as _CropKeyEv

                    self.assertTrue(hasattr(crop_dlg, "_pypolar_close_shortcut"))
                    QApplication.sendEvent(
                        crop_dlg,
                        _CropKeyEv(
                            QEvent.Type.KeyPress,
                            Qt.Key.Key_W,
                            Qt.KeyboardModifier.ControlModifier,
                            "w",
                        ),
                    )
                    app.processEvents()
                    self.assertFalse(crop_dlg.isVisible())
                finally:
                    crop_dlg.close()

                # Toggling Select syncs back to ROI dict; Delete Selected deletes marked rows
                sel1.setChecked(True)
                self.assertTrue(rois_sample[1]["select"])
                del0.setChecked(True)
                roi_mgr.delete_marked_rois()
                self.assertEqual(len(rois_sample), 1)
                self.assertEqual(rois_sample[0]["label 1"], "B")
                self.assertEqual(rois_sample[0]["indx"], 1)
                # Cmd+W (macOS) / Ctrl+W (Windows & Linux) closes ROI Manager
                from PySide6.QtGui import QKeyEvent as _RoiKeyEv

                self.assertTrue(hasattr(roi_mgr, "_pypolar_close_shortcut"))
                QApplication.sendEvent(
                    roi_mgr,
                    _RoiKeyEv(
                        QEvent.Type.KeyPress,
                        Qt.Key.Key_W,
                        Qt.KeyboardModifier.ControlModifier,
                        "w",
                    ),
                )
                app.processEvents()
                self.assertFalse(roi_mgr.isVisible())
            finally:
                roi_mgr.close()

            # Standalone Matplotlib QtAgg output figures place the cursor capsule in the bottom-right corner
            # and Histogram figures omit Pan and Zoom tools
            from matplotlib.backends.backend_qtagg import (
                FigureCanvasQTAgg,
                NavigationToolbar2QT,
            )
            from matplotlib.figure import Figure

            from pypolar.plotting.toolbar import (
                PyPOLARCanvasWidget,
                install_pypolar_matplotlib_toolbar,
                style_matplotlib_toolbar,
            )

            install_pypolar_matplotlib_toolbar()
            sb_fig = Figure()
            sb_canvas = FigureCanvasQTAgg(sb_fig)
            sb_canvas.resize(640, 420)
            sb_tb = NavigationToolbar2QT(sb_canvas, None)
            try:
                self.assertIsInstance(getattr(sb_tb, "cursor_hud", None), CursorOverlayHUD)
                self.assertIs(sb_tb.cursor_hud.parent(), sb_canvas)
                self.assertIn("pan", sb_tb._actions)
                self.assertIn("zoom", sb_tb._actions)
                self.assertTrue(sb_tb.cursor_hud.isHidden())
                if getattr(sb_tb, "locLabel", None) is not None:
                    self.assertTrue(sb_tb.locLabel.isHidden())
                sb_tb.set_message("(B2=0.12, A2=-0.34)\n \u03C1=45\u00B0")
                app.processEvents()
                self.assertFalse(sb_tb.cursor_hud.isHidden())
                self.assertGreater(sb_tb.cursor_hud.x(), sb_canvas.width() // 2)
                self.assertGreater(sb_tb.cursor_hud.y(), sb_canvas.height() // 2)
                self.assertEqual(
                    sb_tb.cursor_hud.raw_message, "(B2=0.12, A2=-0.34) \u03C1=45\u00B0"
                )
                sb_tb.set_message("")
                app.processEvents()
                self.assertTrue(sb_tb.cursor_hud.isHidden())

                # Marking a figure as Histogram removes Pan and Zoom tools
                sb_fig.type = "Histogram"  # type: ignore[attr-defined]
                style_matplotlib_toolbar(sb_tb)
                self.assertNotIn("pan", sb_tb._actions)
                self.assertNotIn("zoom", sb_tb._actions)
                self.assertIn("home", sb_tb._actions)
                self.assertIn("save_figure", sb_tb._actions)
            finally:
                sb_tb.deleteLater()
                sb_canvas.deleteLater()

            # Docked Histogram output figures also omit Pan & Zoom and place cursor capsule bottom-right
            hist_fig = Figure()
            hist_fig.type = "Histogram"  # type: ignore[attr-defined]
            docked_hist = PyPOLARCanvasWidget(
                hist_fig, tab_title="Rho Histogram", hud_position="bottom-right"
            )
            try:
                docked_hist.resize(640, 420)
                docked_hist.show()
                app.processEvents()
                self.assertNotIn("pan", docked_hist.toolbar._actions)
                self.assertNotIn("zoom", docked_hist.toolbar._actions)
                self.assertIs(docked_hist.cursor_hud.parent(), docked_hist.canvas)
                docked_hist.toolbar.set_message("\u03C1=45.2\u00B0   |   Count=128")
                app.processEvents()
                self.assertFalse(docked_hist.cursor_hud.isHidden())
                self.assertGreater(
                    docked_hist.cursor_hud.x(), docked_hist.canvas.width() // 2
                )
                self.assertGreater(
                    docked_hist.cursor_hud.y(), docked_hist.canvas.height() // 2
                )
            finally:
                docked_hist.close()

            # Scrolling over a docked figure canvas in the Figures tab scrolls the panel up and down
            from PySide6.QtCore import QPoint
            from PySide6.QtGui import QWheelEvent

            from pypolar.ui.results_panel import DockedFiguresWidget

            docked_panel = DockedFiguresWidget(win.icons)
            try:
                self.assertFalse(hasattr(docked_panel, "_count_label"))
                docked_panel.resize(640, 420)
                docked_panel._cols_combo.setCurrentText("1")
                first_cw = None
                for idx in range(3):
                    df = Figure()
                    df.add_subplot(111)
                    cw = docked_panel.add_figure(df, f"Docked Fig {idx + 1}")
                    if first_cw is None:
                        first_cw = cw
                docked_panel.show()
                app.processEvents()
                assert first_cw is not None
                vbar = docked_panel._scroll.verticalScrollBar()
                self.assertGreater(vbar.maximum(), 0)
                self.assertEqual(vbar.value(), 0)

                def _send_wheel(target: object, dy: int) -> None:
                    ev = QWheelEvent(
                        QPointF(60.0, 60.0),
                        QPointF(60.0, 60.0),
                        QPoint(0, 0),
                        QPoint(0, dy),
                        Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase,
                        False,
                    )
                    QApplication.sendEvent(target, ev)
                    app.processEvents()

                _send_wheel(first_cw.canvas, -120)
                self.assertGreater(vbar.value(), 0)
                _send_wheel(first_cw.canvas, 120)
                self.assertEqual(vbar.value(), 0)

                # Undocking a figure exposes a Redock button that returns the live canvas to Figures tab
                first_fig = docked_panel.figures[0]
                undocked_win = docked_panel.undock_figure(first_fig)
                self.assertIsNotNone(undocked_win)
                assert undocked_win is not None
                app.processEvents()
                self.assertNotIn(first_fig, docked_panel.figures)
                self.assertIsNotNone(undocked_win.redock_btn)
                assert undocked_win.redock_btn is not None
                self.assertEqual(undocked_win.redock_btn.text(), "")
                self.assertFalse(undocked_win.redock_btn.icon().isNull())
                self.assertEqual(
                    undocked_win.redock_btn.toolTip(),
                    "Redock this figure back into the Figures tab",
                )

                undocked_win.redock_btn.click()
                self.assertTrue(undocked_win.was_redocked)
                app.processEvents()
                self.assertIn(first_fig, docked_panel.figures)
                self.assertEqual(len(docked_panel.figures), 3)
                # Wheel scrolling over the redocked figure works again
                _send_wheel(first_cw.canvas, -120)
                self.assertGreater(vbar.value(), 0)

                # Drag-and-drop / rearranging docked figures reorders cards & figures cleanly
                from PySide6.QtCore import QByteArray, QMimeData, QPointF as _QPointF
                from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent

                from pypolar.ui.results_panel import _DOCKED_CARD_MIME

                f0, f1, f2 = docked_panel.figures
                self.assertTrue(docked_panel.move_figure(0, 2))
                self.assertEqual(docked_panel.figures, [f1, f2, f0])

                # Simulate drag-enter, drag-move, and drop of card 2 (f0) onto card 0's position
                app.processEvents()
                src_card = docked_panel._cards[2]
                dst_card = docked_panel._cards[0]
                dst_center = dst_card.geometry().center()
                dst_center_f = _QPointF(float(dst_center.x()), float(dst_center.y()))
                mime = QMimeData()
                mime.setData(
                    _DOCKED_CARD_MIME,
                    QByteArray(str(id(src_card)).encode("ascii")),
                )
                enter_ev = QDragEnterEvent(
                    dst_center_f,
                    Qt.DropAction.MoveAction,
                    mime,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                enter_ev.ignore()
                QApplication.sendEvent(docked_panel._container, enter_ev)
                self.assertTrue(enter_ev.isAccepted())

                move_ev = QDragMoveEvent(
                    dst_center_f,
                    Qt.DropAction.MoveAction,
                    mime,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                move_ev.ignore()
                QApplication.sendEvent(docked_panel._container, move_ev)
                self.assertTrue(move_ev.isAccepted())
                self.assertIs(docked_panel._drop_target_card, dst_card)

                drop_ev = QDropEvent(
                    dst_center_f,
                    Qt.DropAction.MoveAction,
                    mime,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                drop_ev.ignore()
                QApplication.sendEvent(docked_panel._container, drop_ev)
                self.assertTrue(drop_ev.isAccepted())
                app.processEvents()
                self.assertEqual(docked_panel.figures, [f0, f1, f2])
                # Order persists when changing grid column count
                docked_panel._cols_combo.setCurrentText("2")
                app.processEvents()
                self.assertEqual(docked_panel.figures, [f0, f1, f2])
            finally:
                docked_panel.close()

            # Thresholding/Mask bottom bar keeps only Ilow/Transparency (no histogram/filter drawer)
            # and matches the Intensity tab's bottom bar & canvas height identically
            self.assertFalse(hasattr(win, "hist_toggle_btn"))
            self.assertFalse(hasattr(win, "thrsh_hist_panel"))
            self.assertFalse(hasattr(win, "thrsh_histogram"))
            self.assertFalse(hasattr(win, "auto_thrsh_combo"))
            self.assertFalse(hasattr(win, "hist_log_check"))
            self.assertTrue(hasattr(win, "ilow_slider"))
            self.assertTrue(hasattr(win, "ilow_input"))
            self.assertTrue(hasattr(win, "transparency_slider"))
            win.tabs.setCurrentIndex(0)
            app.processEvents()
            int_bar_h = win._intensity_control_bar.height()
            int_canvas_sz = win.intensity_canvas_widget.canvas.size()
            win.tabs.setCurrentIndex(1)
            app.processEvents()
            thr_bar_h = win._thrsh_control_bar.height()
            thr_canvas_sz = win.thrsh_canvas_widget.canvas.size()
            self.assertEqual(int_bar_h, thr_bar_h)
            self.assertEqual(int_canvas_sz, thr_canvas_sz)

            # Thresholding/Mask bottom bar hides its horizontal scrollbar when narrowed,
            # while still supporting horizontal mouse wheel & drag scrolling
            prev_win_sz = win.size()
            try:
                win.resize(540, 460)
                win.tabs.setCurrentIndex(1)
                app.processEvents()
                thr_strip = win._thrsh_bar_strip
                thr_hbar = thr_strip.horizontalScrollBar()
                self.assertEqual(
                    thr_strip.horizontalScrollBarPolicy(),
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                )
                self.assertFalse(thr_hbar.isVisible())
                self.assertGreater(thr_hbar.maximum(), 0)
                thr_hbar.setValue(0)
                from PySide6.QtCore import QPoint as _QPoint, QPointF as _QPF
                from PySide6.QtGui import QMouseEvent as _QME, QWheelEvent as _QWE

                # Horizontal wheel over viewport scrolls right
                w_ev_h = _QWE(
                    _QPF(20.0, 12.0),
                    _QPF(20.0, 12.0),
                    _QPoint(0, 0),
                    _QPoint(-120, 0),
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                    Qt.ScrollPhase.NoScrollPhase,
                    False,
                )
                QApplication.sendEvent(thr_strip.viewport(), w_ev_h)
                after_h = thr_hbar.value()
                self.assertGreater(after_h, 0)

                # Vertical wheel also scrolls horizontally when strip overflows
                w_ev_v = _QWE(
                    _QPF(20.0, 12.0),
                    _QPF(20.0, 12.0),
                    _QPoint(0, 0),
                    _QPoint(0, -120),
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                    Qt.ScrollPhase.NoScrollPhase,
                    False,
                )
                QApplication.sendEvent(thr_strip, w_ev_v)
                self.assertGreater(thr_hbar.value(), after_h)

                # Dragging horizontally on the viewport also scrolls
                thr_hbar.setValue(0)
                QApplication.sendEvent(
                    thr_strip.viewport(),
                    _QME(
                        QEvent.Type.MouseButtonPress,
                        _QPF(80.0, 12.0),
                        _QPF(80.0, 12.0),
                        Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                QApplication.sendEvent(
                    thr_strip.viewport(),
                    _QME(
                        QEvent.Type.MouseMove,
                        _QPF(30.0, 12.0),
                        _QPF(30.0, 12.0),
                        Qt.MouseButton.NoButton,
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                QApplication.sendEvent(
                    thr_strip.viewport(),
                    _QME(
                        QEvent.Type.MouseButtonRelease,
                        _QPF(30.0, 12.0),
                        _QPF(30.0, 12.0),
                        Qt.MouseButton.LeftButton,
                        Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                self.assertGreaterEqual(thr_hbar.value(), 40)
                self.assertFalse(thr_hbar.isVisible())

                # Intensity & Thresholding/Mask bottom sliders scale smoothly with main window width
                # and Intensity tab also hides its horizontal scrollbar
                self.assertEqual(
                    win._intensity_bar_strip.horizontalScrollBarPolicy(),
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                )
                self.assertFalse(win._intensity_bar_strip.horizontalScrollBar().isVisible())
                narrow_stack_w = win.stack_slider.width()
                narrow_ilow_w = win.ilow_slider.width()
                narrow_trans_w = win.transparency_slider.width()
                win.resize(1120, 760)
                app.processEvents()
                med_stack_w = win.stack_slider.width()
                med_ilow_w = win.ilow_slider.width()
                med_trans_w = win.transparency_slider.width()
                win.resize(1480, 760)
                app.processEvents()
                wide_stack_w = win.stack_slider.width()
                wide_ilow_w = win.ilow_slider.width()
                wide_trans_w = win.transparency_slider.width()
                self.assertLess(narrow_stack_w, med_stack_w)
                self.assertLess(med_stack_w, wide_stack_w)
                self.assertLess(narrow_ilow_w, med_ilow_w)
                self.assertLess(med_ilow_w, wide_ilow_w)
                self.assertLess(narrow_trans_w, med_trans_w)
                self.assertLess(med_trans_w, wide_trans_w)
                # Collapsing left sidebar at medium width widens the sliders automatically
                win.resize(900, 700)
                app.processEvents()
                open_stack_w = win.stack_slider.width()
                open_ilow_w = win.ilow_slider.width()
                win.toggle_sidebar(False)
                app.processEvents()
                self.assertGreater(win.stack_slider.width(), open_stack_w)
                self.assertGreater(win.ilow_slider.width(), open_ilow_w)
                win.toggle_sidebar(True)
                app.processEvents()
            finally:
                win.resize(prev_win_sz)
                app.processEvents()

            # Angle tool, contrast, Ilow, Merge Data, Dark, Rotation, Subtraction & Edge Detection tooltips
            self.assertIn(
                "counter-clockwise from the horizontal axis",
                win.compute_angle_button.toolTip(),
            )
            self.assertIn(
                "chosen contrast will be the one used for the intensity images in figures",
                win.contrast_intensity_button.toolTip(),
            )
            self.assertIn("does not affect analysis", win.contrast_thrsh_button.toolTip().lower())
            self.assertIn("Use the slider or enter the value manually", win.ilow_slider.toolTip())
            self.assertIn("Use the slider or enter the value manually", win.ilow_input.toolTip())
            self.assertIn("To concatenate data, select the type of data", win.merge_data_btn.toolTip())
            self.assertEqual(win.dark_input.toolTip(), "For 1PF use a dark value greater than 480")
            self.assertIn("negative value for clockwise rotation", win.stick_rotation_spin.toolTip())
            self.assertIn("negative value for clockwise rotation", win.figure_rotation_spin.toolTip())
            self.assertIn("defined in the rotated figure", win.reference_angle_spin.toolTip())
            self.assertNotIn("sampled", win.noise_factor_spin.toolTip().lower())
            win._insert_edge_detection_tab()
            try:
                self.assertIn('QTabBar[accent="blue"]::tab:selected', build_stylesheet("Nunito", "dark"))
                self.assertIn('QTabBar[accent="blue"]::tab:selected', build_stylesheet("Nunito", "light"))
                edge_idx = win.tabs.indexOf(win._edge_tab_widget)
                self.assertGreaterEqual(edge_idx, 0)
                win.tabs.setCurrentIndex(edge_idx)
                app.processEvents()
                self.assertEqual(win.tabs.tabBar().property("accent"), "blue")
                self.assertLess(win.canny_high_spin.y(), win.canny_low_spin.y())
                win.tabs.setCurrentIndex(0)
                app.processEvents()
                self.assertEqual(win.tabs.tabBar().property("accent"), "orange")
                self.assertEqual(
                    win.canny_high_spin.toolTip(),
                    "Set the high threshold first to establish your anchors: adjust it until the main structures you care about appear without background noise cluttering the image.",
                )
                self.assertEqual(
                    win.canny_low_spin.toolTip(),
                    "Set the low threshold second to close the gaps: lower it to reconnect broken segments of those existing contours, stopping just before edges start bleeding into nearby noise.",
                )
                self.assertEqual(win.canny_len_spin.toolTip(), "Minimum length for a contour")
                self.assertEqual(
                    win.canny_smooth_spin.toolTip(),
                    "Number of neighboring contour pixels used for local smoothing",
                )
                # Bounds [0, 255] and strict invariant low < high
                self.assertEqual(win.canny_high_spin.maximum(), 255)
                self.assertEqual(win.canny_low_spin.minimum(), 0)
                win.canny_high_spin.setValue(100)
                win.canny_low_spin.setValue(200)
                self.assertEqual(win.canny_low_spin.value(), 99)
                self.assertLess(win.canny_low_spin.value(), win.canny_high_spin.value())
                win.canny_high_spin.setValue(40)
                self.assertEqual(win.canny_low_spin.value(), 39)
                self.assertLess(win.canny_low_spin.value(), win.canny_high_spin.value())
                win.canny_high_spin.setValue(255)
                self.assertEqual(win.canny_low_spin.maximum(), 254)
                win.canny_high_spin.setValue(0)
                self.assertEqual(win.canny_high_spin.value(), 1)
                self.assertEqual(win.canny_low_spin.value(), 0)
                win.canny_high_spin.setValue(100)
                win.canny_low_spin.setValue(60)
            finally:
                win._remove_edge_detection()

            # Holding x / y locks Pan and Zoom to that axis on PyPOLARCanvasWidget
            from matplotlib.backend_bases import MouseButton, MouseEvent
            from PySide6.QtGui import QKeyEvent

            nav_fig = Figure()
            nav_ax = nav_fig.add_subplot(111)
            nav_ax.plot([0, 100], [0, 100])
            nav_ax.set_xlim(0.0, 100.0)
            nav_ax.set_ylim(0.0, 100.0)
            nav_cw = PyPOLARCanvasWidget(nav_fig, tab_title="NavTest")
            try:
                nav_cw.resize(400, 400)
                nav_cw.show()
                app.processEvents()
                self.assertEqual(
                    nav_cw.canvas.focusPolicy(), Qt.FocusPolicy.StrongFocus
                )
                nav_cw.canvas.draw()
                p0 = nav_ax.transData.transform((20.0, 20.0))
                p1 = nav_ax.transData.transform((60.0, 70.0))

                def _make_mouse_ev(
                    ev_name: str, pt: object, btn: object, *, held: bool = False
                ) -> MouseEvent:
                    ev = MouseEvent(
                        ev_name,
                        nav_cw.canvas,
                        float(pt[0]),  # type: ignore[index]
                        float(pt[1]),  # type: ignore[index]
                        button=btn,
                    )
                    if held:
                        ev.buttons = frozenset({btn})  # type: ignore[attr-defined]
                    return ev

                # Pan with 'x' held -> xlim shifts, ylim stays fixed
                nav_cw.toolbar.pan()
                QApplication.sendEvent(
                    nav_cw.canvas,
                    QKeyEvent(
                        QEvent.Type.KeyPress,
                        Qt.Key.Key_X,
                        Qt.KeyboardModifier.NoModifier,
                        "x",
                    ),
                )
                nav_cw.toolbar.press_pan(
                    _make_mouse_ev("button_press_event", p0, MouseButton.LEFT)
                )
                nav_cw.toolbar.drag_pan(
                    _make_mouse_ev("motion_notify_event", p1, MouseButton.LEFT, held=True)
                )
                nav_cw.toolbar.release_pan(
                    _make_mouse_ev("button_release_event", p1, MouseButton.LEFT)
                )
                self.assertNotAlmostEqual(nav_ax.get_xlim()[0], 0.0, places=2)
                self.assertAlmostEqual(nav_ax.get_ylim()[0], 0.0, places=4)
                self.assertAlmostEqual(nav_ax.get_ylim()[1], 100.0, places=4)
                QApplication.sendEvent(
                    nav_cw.canvas,
                    QKeyEvent(
                        QEvent.Type.KeyRelease,
                        Qt.Key.Key_X,
                        Qt.KeyboardModifier.NoModifier,
                        "x",
                    ),
                )

                # Reset and Zoom with 'y' held -> ylim zooms, xlim stays fixed
                nav_ax.set_xlim(0.0, 100.0)
                nav_ax.set_ylim(0.0, 100.0)
                nav_cw.canvas.draw()
                nav_cw.toolbar.zoom()
                QApplication.sendEvent(
                    nav_cw.canvas,
                    QKeyEvent(
                        QEvent.Type.KeyPress,
                        Qt.Key.Key_Y,
                        Qt.KeyboardModifier.NoModifier,
                        "y",
                    ),
                )
                nav_cw.toolbar.press_zoom(
                    _make_mouse_ev("button_press_event", p0, MouseButton.LEFT)
                )
                nav_cw.toolbar.drag_zoom(
                    _make_mouse_ev("motion_notify_event", p1, MouseButton.LEFT, held=True)
                )
                nav_cw.toolbar.release_zoom(
                    _make_mouse_ev("button_release_event", p1, MouseButton.LEFT)
                )
                self.assertAlmostEqual(nav_ax.get_xlim()[0], 0.0, places=4)
                self.assertAlmostEqual(nav_ax.get_xlim()[1], 100.0, places=4)
                self.assertGreater(nav_ax.get_ylim()[0], 5.0)
                self.assertLess(nav_ax.get_ylim()[1], 95.0)
            finally:
                nav_cw.close()
        finally:
            win.close()

    def test_wheel_scroll_ignores_combos_and_spinners_and_scrolls_scrollbars(
        self,
    ) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import (
            QApplication,
            QComboBox,
            QDoubleSpinBox,
            QLineEdit,
            QScrollArea,
            QSpinBox,
            QVBoxLayout,
            QWidget,
        )

        from pypolar.theme import apply_theme

        app = QApplication.instance() or QApplication([])
        apply_theme(app)

        def _wheel_on(target: QWidget, dy: int = -120) -> None:
            ev = QWheelEvent(
                QPointF(6, 6),
                target.mapToGlobal(QPointF(6, 6)),
                QPoint(0, 0),
                QPoint(0, dy),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            QApplication.sendEvent(target, ev)
            app.processEvents()

        scroll = QScrollArea()
        scroll.resize(320, 140)
        inner = QWidget()
        lay = QVBoxLayout(inner)

        combo = QComboBox(inner)
        combo.addItems(["Alpha", "Beta", "Gamma"])
        combo_ed = QComboBox(inner)
        combo_ed.setEditable(True)
        combo_ed.addItems(["150", "300", "600"])
        spin = QSpinBox(inner)
        spin.setRange(0, 100)
        spin.setValue(40)
        dspin = QDoubleSpinBox(inner)
        dspin.setRange(0.0, 100.0)
        dspin.setValue(12.5)
        lay.addWidget(combo)
        lay.addWidget(combo_ed)
        lay.addWidget(spin)
        lay.addWidget(dspin)
        for _ in range(18):
            lay.addWidget(QLineEdit("spacer", inner))
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)

        standalone = QWidget()
        s_lay = QVBoxLayout(standalone)
        s_combo = QComboBox(standalone)
        s_combo.addItems(["One", "Two", "Three"])
        s_spin = QSpinBox(standalone)
        s_spin.setRange(0, 100)
        s_spin.setValue(7)
        s_lay.addWidget(s_combo)
        s_lay.addWidget(s_spin)

        try:
            scroll.show()
            standalone.show()
            app.processEvents()

            vbar = scroll.verticalScrollBar()
            self.assertGreater(vbar.maximum(), 0)

            for target in (
                combo,
                combo_ed,
                combo_ed.lineEdit(),
                spin,
                spin.lineEdit(),
                dspin,
                dspin.lineEdit(),
            ):
                assert target is not None
                vbar.setValue(0)
                target.setFocus()
                app.processEvents()
                _wheel_on(target, -120)
                self.assertGreater(vbar.value(), 0)
                self.assertEqual(combo.currentIndex(), 0)
                self.assertEqual(combo_ed.currentIndex(), 0)
                self.assertEqual(spin.value(), 40)
                self.assertAlmostEqual(dspin.value(), 12.5, places=4)

            # Scrolling inside an open dropdown popup still scrolls its scrollbar
            big_combo = QComboBox(inner)
            big_combo.addItems([f"Choice {i}" for i in range(40)])
            lay.insertWidget(0, big_combo)
            app.processEvents()
            big_combo.showPopup()
            app.processEvents()
            popup_view = big_combo.view()
            p_vbar = popup_view.verticalScrollBar()
            if p_vbar.maximum() > 0:
                p_vbar.setValue(0)
                _wheel_on(popup_view.viewport(), -120)
                self.assertGreater(p_vbar.value(), 0)
                self.assertEqual(big_combo.currentIndex(), 0)
            big_combo.hidePopup()

            # Standalone option menu / spinner (no scroll area) ignore wheel completely
            s_combo.setFocus()
            _wheel_on(s_combo, -120)
            s_spin.setFocus()
            _wheel_on(s_spin, 120)
            self.assertEqual(s_combo.currentIndex(), 0)
            self.assertEqual(s_spin.value(), 7)
        finally:
            scroll.close()
            standalone.close()

    def test_edge_detection_tab_undock_and_redock(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            win.show()
            app.processEvents()

            win._insert_edge_detection_tab()
            app.processEvents()
            self.assertIsNotNone(win._edge_tab_widget)
            self.assertIsNone(win._edge_undocked_window)
            edge_idx = win.tabs.indexOf(win._edge_tab_widget)
            self.assertGreaterEqual(edge_idx, 0)
            self.assertEqual(win.tabs.tabText(edge_idx), "Edge Detection")
            win.tabs.setCurrentIndex(edge_idx)
            app.processEvents()
            self.assertEqual(win.tabs.tabBar().property("accent"), "blue")
            assert win._edge_dock_btn is not None
            assert win._edge_close_btn is not None
            self.assertIn("Undock", win._edge_dock_btn.toolTip())
            # Dock/undock and close buttons sit outside CardFrames (tab/window-level bar)
            from pypolar.ui.widgets import CardFrame

            for btn in (win._edge_dock_btn, win._edge_close_btn):
                anc = btn.parentWidget()
                while anc is not None:
                    self.assertNotIsInstance(anc, CardFrame)
                    anc = anc.parentWidget()

            # Tooltips on Edge Detection controls (including undock/close buttons) use bg_sidebar
            from PySide6.QtCore import QPoint as _QPoint
            from PySide6.QtGui import QColor as _QColor
            from PySide6.QtWidgets import QToolTip

            exp_bg = _QColor(get_palette(win.theme_mode).bg_sidebar)
            for target_w in (
                win.canny_low_spin,
                win._edge_dock_btn,
                win._edge_close_btn,
            ):
                QToolTip.showText(_QPoint(40, 40), "Edge tooltip check", target_w)
                app.processEvents()
                tip = next(
                    (
                        tw
                        for tw in app.topLevelWidgets()
                        if tw.objectName() == "qtooltip_label" and tw.isVisible()
                    ),
                    None,
                )
                self.assertIsNotNone(tip)
                assert tip is not None
                img = tip.grab().toImage()
                px = img.pixelColor(img.width() // 2, img.height() - 3)
                self.assertEqual(
                    (px.red(), px.green(), px.blue()),
                    (exp_bg.red(), exp_bg.green(), exp_bg.blue()),
                )
                QToolTip.hideText()

            # Tooltip width never exceeds half the main window width (wraps cleanly)
            for win_w in (1000, 640):
                win.resize(win_w, 600)
                app.processEvents()
                max_tip_w = win.width() // 2
                for target_w, tip_text in (
                    (win.canny_high_spin, win.canny_high_spin.toolTip()),
                    (win.add_roi_button, win.add_roi_button.toolTip()),
                ):
                    QToolTip.showText(_QPoint(40, 40), tip_text, target_w)
                    app.processEvents()
                    tip = next(
                        (
                            tw
                            for tw in app.topLevelWidgets()
                            if tw.objectName() == "qtooltip_label" and tw.isVisible()
                        ),
                        None,
                    )
                    self.assertIsNotNone(tip)
                    assert tip is not None
                    self.assertLessEqual(tip.width(), max_tip_w)
                    QToolTip.hideText()

            # Modify a parameter before undocking to verify live state persists
            win.canny_low_spin.setValue(77)

            # Undock Edge Detection tab into a standalone window
            win._edge_dock_btn.click()
            app.processEvents()
            self.assertEqual(win.tabs.indexOf(win._edge_tab_widget), -1)
            self.assertIsNotNone(win._edge_undocked_window)
            assert win._edge_undocked_window is not None
            self.assertTrue(win._edge_undocked_window.isVisible())
            self.assertEqual(
                win._edge_undocked_window.centralWidget(), win._edge_tab_widget
            )
            self.assertEqual(win.tabs.tabBar().property("accent"), "orange")
            self.assertIn("Redock", win._edge_dock_btn.toolTip())
            self.assertEqual(win.canny_low_spin.value(), 77)

            # Redock back into a tab
            win._edge_dock_btn.click()
            app.processEvents()
            self.assertIsNone(win._edge_undocked_window)
            redocked_idx = win.tabs.indexOf(win._edge_tab_widget)
            self.assertGreaterEqual(redocked_idx, 0)
            self.assertEqual(win.tabs.currentIndex(), redocked_idx)
            self.assertEqual(win.tabs.tabBar().property("accent"), "blue")
            self.assertIn("Undock", win._edge_dock_btn.toolTip())
            self.assertEqual(win.canny_low_spin.value(), 77)

            # Undock again and close via Cmd+W / Ctrl+W -> deactivates edge detection cleanly
            win.undock_edge_detection()
            app.processEvents()
            ewin = win._edge_undocked_window
            assert ewin is not None
            QApplication.sendEvent(
                ewin,
                QKeyEvent(
                    QEvent.Type.KeyPress,
                    Qt.Key.Key_W,
                    Qt.KeyboardModifier.ControlModifier,
                    "w",
                ),
            )
            app.processEvents()
            self.assertIsNone(win._edge_undocked_window)
            self.assertIsNone(win._edge_tab_widget)
            self.assertFalse(win.edge_button.isChecked())
        finally:
            win.close()

    def test_spinners_auto_update_figures_on_value_changed(self) -> None:
        import os
        from unittest.mock import patch

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import matplotlib.pyplot as plt
        import numpy as np
        from PySide6.QtWidgets import QApplication

        from pypolar.ui.app import Polarimetry
        from pypolar.ui.dialogs import CropManagerDialog

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            # 1. Rotation spinners update automatically on valueChanged (without Enter)
            with (
                patch.object(win, "ontab_intensity") as mock_int,
                patch.object(win, "ontab_thrsh") as mock_thr,
            ):
                win.stick_rotation_spin.setValue(15.0)
                win.reference_angle_spin.setValue(30.0)
                self.assertEqual(mock_int.call_count, 2)
                self.assertEqual(mock_thr.call_count, 2)

            # 2. Edge Detection spinners recompute edges automatically on valueChanged
            win._insert_edge_detection_tab()
            win.edge_method = "compute"
            with patch.object(win, "ontab_thrsh") as mock_thr_edge:
                class _DummyStack:
                    intensity = np.zeros((32, 32), dtype=float)
                    folder = "."

                win.stack = _DummyStack()  # type: ignore[assignment]
                win.canny_low_spin.setValue(50)
                win.canny_high_spin.setValue(120)
                win.canny_len_spin.setValue(20)
                win.canny_smooth_spin.setValue(10)
                self.assertEqual(mock_thr_edge.call_count, 4)

            # 3. Crop Manager spinners update open figure limits live on valueChanged
            fig, ax = plt.subplots()
            ax.imshow(np.zeros((100, 100), dtype=float))
            fig.type = "Intensity"  # type: ignore[attr-defined]
            fig.width = 100  # type: ignore[attr-defined]
            fig.height = 100  # type: ignore[attr-defined]
            win.open_mode = "Open figure"
            dlg = CropManagerDialog(win)
            try:
                dlg._set_spinbox_bounds_and_values(100, 100, (1, 100, 1, 100))
                with patch.object(win, "_all_output_figures", return_value=[fig]):
                    dlg.spinboxes[0].setValue(11)  # x min -> 10 (0-based)
                    dlg.spinboxes[1].setValue(60)  # x max -> 60
                    self.assertEqual(win.crop_limits, (10, 60, 0, 100))
                    xlim = ax.get_xlim()
                    self.assertAlmostEqual(xlim[0], 9.5, places=2)
                    self.assertAlmostEqual(xlim[1], 59.5, places=2)
            finally:
                dlg.close()
                plt.close(fig)
        finally:
            win.close()

    def test_audit_regressions_ui_edge_close_4polar_guard_colorbar_and_cli(self) -> None:
        import os
        from unittest.mock import patch

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import matplotlib.pyplot as plt
        from PySide6.QtWidgets import QApplication

        from pypolar import cli as pypolar_cli
        from pypolar.theme import DARK_PALETTE, LIGHT_PALETTE
        from pypolar.ui.app import Polarimetry
        from pypolar.ui.colorbar_dialog import _contrasting_preview_bg

        # 1. CLI validation rejects non-finite ilow, mutually exclusive roi/mask folders, and missing dirs
        import contextlib
        import io

        err_ilow = io.StringIO()
        with contextlib.redirect_stderr(err_ilow):
            self.assertEqual(
                pypolar_cli.run_cli(["--batch", "/tmp/missing.tif", "--ilow", "nan"]), 2
            )
        self.assertIn("Invalid --ilow value", err_ilow.getvalue())

        err_conflict = io.StringIO()
        with contextlib.redirect_stderr(err_conflict):
            self.assertEqual(
                pypolar_cli.run_cli(
                    [
                        "--batch",
                        "/tmp/missing.tif",
                        "--roi-folder",
                        "/tmp",
                        "--mask-folder",
                        "/tmp",
                    ]
                ),
                2,
            )
        self.assertIn("Cannot specify both --roi-folder and --mask-folder", err_conflict.getvalue())

        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        try:
            # 2. Closing an undocked Edge Detection window directly cleans up without crash
            win._insert_edge_detection_tab()
            win.edge_method = "compute"
            undocked = win.undock_edge_detection()
            self.assertIsNotNone(undocked)
            assert undocked is not None
            undocked.close()
            app.processEvents()
            self.assertIsNone(win._edge_undocked_window)
            self.assertIsNone(win._edge_tab_widget)
            self.assertFalse(hasattr(win, "canny_high_spin"))

            # 3. Variable table helpers guard out-of-range indices safely
            self.assertEqual(win._clamp_variable_bounds(99), (0.0, 1.0))
            self.assertEqual(win.get_variable(99), (False, 0.0, 1.0))

            # 4. _require_4polar_registration returns True if prompt populates registration
            win.method_combo.blockSignals(True)
            win.method_combo.setCurrentText("4POLAR 2D")
            win.method_combo.blockSignals(False)
            win.registration = {}
            with patch.object(win, "open_4polar_registration_prompt"):
                self.assertFalse(win._require_4polar_registration("need reg"))

            def _populate_reg(*_a, **_kw):
                win.registration = {"radius": 16}

            with patch.object(
                win, "open_4polar_registration_prompt", side_effect=_populate_reg
            ):
                self.assertTrue(win._require_4polar_registration("need reg"))

            # 5. _all_output_figures does not mutate plt.gcf()
            f1 = plt.figure()
            f2 = plt.figure()
            try:
                plt.figure(f1.number)
                self.assertIs(plt.gcf(), f1)
                _ = win._all_output_figures()
                self.assertIs(plt.gcf(), f1)
            finally:
                plt.close(f1)
                plt.close(f2)

            # 6. Colorbar preview background contrasts with axis color in both themes
            self.assertEqual(_contrasting_preview_bg("white"), DARK_PALETTE.figure_bg)
            self.assertEqual(_contrasting_preview_bg("black"), LIGHT_PALETTE.figure_bg)
        finally:
            win.close()

    def test_specify_roi_preview_checkbox_and_context_menu_entry(self) -> None:
        import os
        from pathlib import Path
        from unittest.mock import patch

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import numpy as np
        from PySide6.QtWidgets import QApplication, QDialog, QMenu

        from pypolar.core.math_utils import make_rectangle_vertices
        from pypolar.core.models import Stack
        from pypolar.ui.app import Polarimetry
        from pypolar.ui.roi_dialogs import SpecifyROIDialog

        app = QApplication.instance() or QApplication([])

        # 1. SpecifyROIDialog create mode has Preview checked, emits live geometry, and clears on uncheck/reject
        previews: list[object] = []
        dlg_create = SpecifyROIDialog(
            100, 80, on_preview=lambda g: previews.append(g)
        )
        try:
            self.assertTrue(hasattr(dlg_create, "preview_check"))
            self.assertEqual(dlg_create.preview_check.text(), "Preview")
            self.assertTrue(dlg_create.preview_check.isChecked())
            self.assertGreaterEqual(len(previews), 1)
            self.assertIsNotNone(previews[-1])

            dlg_create.width_spin.setValue(30.0)
            self.assertIsNotNone(previews[-1])

            dlg_create.preview_check.setChecked(False)
            self.assertIsNone(previews[-1])

            dlg_create.preview_check.setChecked(True)
            self.assertIsNotNone(previews[-1])
            dlg_create.reject()
            self.assertIsNone(previews[-1])
        finally:
            dlg_create.close()

        # 2. SpecifyROIDialog edit mode pre-populates from target_roi, live-previews, and restores on cancel
        orig_verts = make_rectangle_vertices((20.0, 30.0), (50.0, 50.0))
        target_roi = {
            "indx": 1,
            "label": (20.0, 30.0),
            "vertices": orig_verts.copy(),
            "shape": "Rectangle",
            "angle": 0.0,
            "ILow": "0",
            "select": True,
        }
        dlg_edit = SpecifyROIDialog(100, 80, target_roi=target_roi)
        try:
            self.assertAlmostEqual(dlg_edit.width_spin.value(), 30.0, places=1)
            self.assertAlmostEqual(dlg_edit.height_spin.value(), 20.0, places=1)
            self.assertAlmostEqual(dlg_edit.x_spin.value(), 35.0, places=1)
            self.assertAlmostEqual(dlg_edit.y_spin.value(), 40.0, places=1)
            self.assertFalse(dlg_edit.oval_check.isChecked())

            # Changing width updates target_roi live while Preview is checked
            dlg_edit.width_spin.setValue(44.0)
            self.assertAlmostEqual(
                float(np.ptp(target_roi["vertices"][0])), 44.0, places=1
            )

            # Unchecking Preview restores original vertices
            dlg_edit.preview_check.setChecked(False)
            np.testing.assert_allclose(target_roi["vertices"], orig_verts, atol=1e-6)

            # Re-enabling Preview applies edit again; Cancel restores original
            dlg_edit.preview_check.setChecked(True)
            self.assertAlmostEqual(
                float(np.ptp(target_roi["vertices"][0])), 44.0, places=1
            )
            dlg_edit.reject()
            np.testing.assert_allclose(target_roi["vertices"], orig_verts, atol=1e-6)
        finally:
            dlg_edit.close()

        # 3. Right-click "ROI # Options" menu contains "Specify..." and reshapes that ROI
        win = Polarimetry()
        try:
            stack = Stack(Path("/tmp/specify_roi_ctx_test.tif"))
            stack.nangle, stack.height, stack.width = 4, 80, 100
            stack.values = np.full((4, 80, 100), 100.0, dtype=float)
            stack.intensity = stack.get_intensity(dark=0.0)
            win.stack = stack
            win.datastack = win.define_datastack(stack)
            win.datastack.rois = [target_roi]

            captured_actions: list[tuple[str, object]] = []

            class _FakeMenu(QMenu):
                def exec(self, *_a, **_kw):  # type: ignore[override]
                    for act in self.actions():
                        if act.text():
                            captured_actions.append((act.text(), act))
                    return None

            with patch("pypolar.ui.app.QMenu", _FakeMenu):
                win._show_roi_context_menu(35.0, 40.0)

            action_texts = [t for t, _ in captured_actions]
            self.assertIn("ROI #1 Options", action_texts)
            self.assertIn("Specify", action_texts)

            # Triggering roi_specify_callback(roi) updates target_roi in place on accept
            def _accept_with_new_size(dlg_self):
                dlg_self.width_spin.setValue(40.0)
                dlg_self.oval_check.setChecked(True)
                dlg_self.accept()
                return QDialog.DialogCode.Accepted

            with patch.object(SpecifyROIDialog, "exec", _accept_with_new_size):
                win.roi_specify_callback(target_roi)
            self.assertEqual(target_roi["shape"], "Ellipse")
            self.assertAlmostEqual(
                float(np.ptp(target_roi["vertices"][0])), 40.0, places=1
            )
            self.assertEqual(len(win.datastack.rois), 1)
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
