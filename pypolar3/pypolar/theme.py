"""Modern dark/light palettes, typography settings, and Qt stylesheet (QSS) for PyPOLAR."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Tuple

from pypolar.config import ICONS_DIR


@dataclass(frozen=True)
class ThemePalette:
    """Complete semantic color palette for a PyPOLAR theme mode."""

    mode: str
    bg_window: str
    bg_sidebar: str
    bg_card: str
    bg_input: str
    bg_hover: str
    border_color: str
    text_primary: str
    text_secondary: str
    text_disabled: str
    text_on_accent: str
    orange: Tuple[str, str]
    green: Tuple[str, str]
    red: Tuple[str, str]
    blue: Tuple[str, str]
    danger_text: str
    spin_btn_hover: str
    table_row_hover: str
    plot_bg: str
    figure_bg: str


DARK_PALETTE = ThemePalette(
    mode="dark",
    bg_window="#1B1E23",
    bg_sidebar="#15181C",
    bg_card="#23272F",
    bg_input="#2C313C",
    bg_hover="#343A46",
    border_color="#363C49",
    text_primary="#ECEFF4",
    text_secondary="#9EA6B5",
    text_disabled="#5D6575",
    text_on_accent="#15181C",
    orange=("#FF7F4F", "#FF9870"),
    green=("#3E8E5A", "#4EA46D"),
    red=("#B54D42", "#CC5D52"),
    blue=("#2E6FD9", "#4A88E8"),
    danger_text="#E3786C",
    spin_btn_hover="#3E4554",
    table_row_hover="#2D333F",
    plot_bg="#1B1E23",
    figure_bg="#1B1E23",
)

LIGHT_PALETTE = ThemePalette(
    mode="light",
    bg_window="#F3F5F8",
    bg_sidebar="#E9EDF3",
    bg_card="#FFFFFF",
    bg_input="#EEF2F7",
    bg_hover="#E2E8F0",
    border_color="#D2D9E4",
    text_primary="#1B202A",
    text_secondary="#5A6475",
    text_disabled="#9DA6B6",
    text_on_accent="#FFFFFF",
    orange=("#FF7F4F", "#FF9870"),
    green=("#2F855A", "#389A69"),
    red=("#C0463B", "#D6564A"),
    blue=("#2563EB", "#3B82F6"),
    danger_text="#C0463B",
    spin_btn_hover="#DCE3EE",
    table_row_hover="#EEF3FA",
    plot_bg="#C6D0DC",
    figure_bg="#FFFFFF",
)

VALID_THEME_MODES: Tuple[str, ...] = ("dark", "light")

# Backward-compatible module-level dark charcoal constants
BG_WINDOW: str = DARK_PALETTE.bg_window
BG_SIDEBAR: str = DARK_PALETTE.bg_sidebar
BG_CARD: str = DARK_PALETTE.bg_card
BG_INPUT: str = DARK_PALETTE.bg_input
BG_HOVER: str = DARK_PALETTE.bg_hover
BORDER_COLOR: str = DARK_PALETTE.border_color

# Text hierarchy
TEXT_PRIMARY: str = DARK_PALETTE.text_primary
TEXT_SECONDARY: str = DARK_PALETTE.text_secondary
TEXT_DISABLED: str = DARK_PALETTE.text_disabled
TEXT_ON_ACCENT: str = DARK_PALETTE.text_on_accent

# Brand & semantic accents: (primary, hover)
ORANGE: Tuple[str, str] = DARK_PALETTE.orange
GREEN: Tuple[str, str] = DARK_PALETTE.green
RED: Tuple[str, str] = DARK_PALETTE.red
BLUE: Tuple[str, str] = DARK_PALETTE.blue
GRAY: Tuple[str, str] = (BG_CARD, BG_WINDOW)

# Typography
DEFAULT_FONTNAME: str = "Nunito"
HEADER_FONTSIZE: int = 16
DEFAULT_FONTSIZE: int = 13
TOOLTIP_FONTSIZE: int = 12

_ACTIVE_THEME_MODE: str = "dark"
_PALETTE_OVERRIDDEN: bool = False


def normalize_theme_mode(theme_mode: str) -> str:
    """Normalize a theme mode string to ``'dark'`` or ``'light'``."""
    mode = str(theme_mode or "dark").strip().lower()
    return mode if mode in VALID_THEME_MODES else "dark"


def detect_desktop_theme_mode(default: str = "dark") -> str:
    """Detect the operating system's active Light/Dark desktop theme.

    Checks Qt 6.5+'s native ``QGuiApplication.styleHints().colorScheme()``
    first, then falls back to platform-native desktop appearance queries
    (macOS ``AppleInterfaceStyle``, Windows ``AppsUseLightTheme``, Linux
    desktop/GTK theme) and finally the uncustomized Qt application palette.
    """
    fallback = normalize_theme_mode(default)

    # 1. Qt 6.5+ native platform color scheme (macOS, Windows, KDE/GNOME portal)
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        if QGuiApplication.instance() is not None:
            hints = QGuiApplication.styleHints()
            color_scheme_fn = getattr(hints, "colorScheme", None)
            color_scheme_enum = getattr(Qt, "ColorScheme", None)
            if callable(color_scheme_fn) and color_scheme_enum is not None:
                scheme = color_scheme_fn()
                if scheme == color_scheme_enum.Dark:
                    return "dark"
                if scheme == color_scheme_enum.Light:
                    return "light"
    except Exception:
        pass

    # 2. Platform-native desktop appearance fallbacks
    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if proc.returncode == 0 and "dark" in proc.stdout.strip().lower():
                return "dark"
            return "light"
        except Exception:
            pass
    elif sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if int(val) != 0 else "dark"
        except Exception:
            pass
    else:
        gtk_theme = os.environ.get("GTK_THEME", "").strip().lower()
        if gtk_theme:
            if "dark" in gtk_theme:
                return "dark"
            if "light" in gtk_theme:
                return "light"
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        if any(tag in desktop for tag in ("gnome", "unity", "cinnamon", "pantheon", "budgie")):
            try:
                proc = subprocess.run(
                    ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                if proc.returncode == 0:
                    out = proc.stdout.strip().lower()
                    if "dark" in out:
                        return "dark"
                    if "light" in out:
                        return "light"
                    # 'default' on older GNOME may still use a dark gtk-theme
                    if "default" in out:
                        proc_gtk = subprocess.run(
                            ["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
                            capture_output=True,
                            text=True,
                            timeout=1.5,
                            check=False,
                        )
                        if proc_gtk.returncode == 0 and "dark" in proc_gtk.stdout.strip().lower():
                            return "dark"
                        return "light"
            except Exception:
                pass

    # 3. Uncustomized Qt application palette fallback (before apply_theme() runs)
    if not _PALETTE_OVERRIDDEN:
        try:
            from PySide6.QtGui import QGuiApplication, QPalette

            app = QGuiApplication.instance()
            if app is not None:
                win_color = app.palette().color(QPalette.ColorRole.Window)
                return "dark" if win_color.lightness() < 128 else "light"
        except Exception:
            pass

    return fallback


def get_palette(theme_mode: str | None = None) -> ThemePalette:
    """Return the :class:`ThemePalette` for ``theme_mode`` (or the active mode)."""
    mode = _ACTIVE_THEME_MODE if theme_mode is None else normalize_theme_mode(theme_mode)
    return LIGHT_PALETTE if mode == "light" else DARK_PALETTE


def active_theme_mode() -> str:
    """Return the currently active theme mode (``'dark'`` or ``'light'``)."""
    return _ACTIVE_THEME_MODE


def _tinted_spin_icon_path(source_name: str, color_hex: str) -> str:
    """Return a cached PNG path of ``source_name`` tinted to ``color_hex``.

    Falls back to the untinted icon in :data:`ICONS_DIR` if Pillow or disk
    caching is unavailable.
    """
    src = ICONS_DIR / source_name
    if not src.exists():
        return src.as_posix()
    slug = color_hex.lstrip("#").lower()
    user_tag = str(getattr(os, "getuid", lambda: os.environ.get("USERNAME", "user"))())
    cache_dir = Path(tempfile.gettempdir()) / f"pypolar_theme_icons_{user_tag}"
    dest = cache_dir / f"{src.stem}_{slug}.png"
    try:
        if (
            dest.exists()
            and dest.stat().st_size > 0
            and dest.stat().st_mtime >= src.stat().st_mtime
        ):
            return dest.as_posix()
    except OSError:
        pass
    tmp: Path | None = None
    try:
        from PIL import Image

        r = int(slug[0:2], 16)
        g = int(slug[2:4], 16)
        b = int(slug[4:6], 16)
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache_dir / f".{dest.name}.{os.getpid()}.tmp"
        with Image.open(src) as im:
            rgba = im.convert("RGBA")
            alpha = rgba.getchannel("A")
            tinted = Image.new("RGBA", rgba.size, (r, g, b, 255))
            tinted.putalpha(alpha)
            tinted.save(tmp, format="PNG")
        tmp.replace(dest)
        return dest.as_posix()
    except Exception:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        return src.as_posix()


def build_stylesheet(
    font_family: str = DEFAULT_FONTNAME,
    theme_mode: str = "dark",
) -> str:
    """Return the complete Qt Style Sheet (QSS) for PyPOLAR's dark or light theme."""
    p = get_palette(theme_mode)
    is_light = p.mode == "light"

    # Orange spinbox arrows (matching all other UI icons) with theme-matched disabled states
    icon_spin_up = (ICONS_DIR / "spin_up_orange.png").as_posix()
    icon_spin_down = (ICONS_DIR / "spin_down_orange.png").as_posix()
    icon_spin_up_hover = (ICONS_DIR / "spin_up_orange_hover.png").as_posix()
    icon_spin_down_hover = (ICONS_DIR / "spin_down_orange_hover.png").as_posix()
    icon_spin_up_blue = _tinted_spin_icon_path("spin_up.png", p.blue[0])
    icon_spin_down_blue = _tinted_spin_icon_path("spin_down.png", p.blue[0])
    icon_spin_up_blue_hover = _tinted_spin_icon_path("spin_up.png", p.blue[1])
    icon_spin_down_blue_hover = _tinted_spin_icon_path("spin_down.png", p.blue[1])
    icon_spin_up_white = (ICONS_DIR / "spin_up.png").as_posix()
    icon_spin_down_white = (ICONS_DIR / "spin_down.png").as_posix()
    icon_spin_up_pressed = (
        (ICONS_DIR / "spin_up.png") if is_light else (ICONS_DIR / "spin_up_pressed.png")
    ).as_posix()
    icon_spin_down_pressed = (
        (ICONS_DIR / "spin_down.png")
        if is_light
        else (ICONS_DIR / "spin_down_pressed.png")
    ).as_posix()
    icon_spin_up_disabled = (
        (ICONS_DIR / "spin_up_light_disabled.png")
        if is_light
        else (ICONS_DIR / "spin_up_disabled.png")
    ).as_posix()
    icon_spin_down_disabled = (
        (ICONS_DIR / "spin_down_light_disabled.png")
        if is_light
        else (ICONS_DIR / "spin_down_disabled.png")
    ).as_posix()

    # Orange dropdown arrows for comboboxes / menu indicators (matching spinboxes & icons)
    icon_combo_down = icon_spin_down
    icon_check = (
        (ICONS_DIR / "check_light.png") if is_light else (ICONS_DIR / "check_dark.png")
    ).as_posix()

    return f"""
QWidget {{
    font-family: "{font_family}";
    font-size: {DEFAULT_FONTSIZE}px;
    color: {p.text_primary};
    background-color: {p.bg_window};
}}

QMainWindow, QDialog {{
    background-color: {p.bg_window};
}}

/* Menu Bar & Menus */
QMenuBar {{
    background-color: {p.bg_sidebar};
    color: {p.text_primary};
    border-bottom: 1px solid {p.border_color};
    padding: 2px 6px;
}}
QMenuBar::item {{
    background: transparent;
    padding: 5px 10px;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background-color: {p.bg_hover};
}}
QMenu {{
    background-color: {p.bg_card};
    border: 1px solid {p.border_color};
    border-radius: 6px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {p.orange[0]};
    color: {p.text_on_accent};
}}
QMenu::separator {{
    height: 1px;
    background-color: {p.border_color};
    margin: 4px 8px;
}}

/* Sidebar */
QFrame#Sidebar, QFrame#MiniSidebar {{
    background-color: {p.bg_sidebar};
    border-right: 1px solid {p.border_color};
}}
QFrame#Sidebar QLabel {{
    background: transparent;
}}
QLabel#BrandTitle {{
    font-size: 17px;
    font-weight: 700;
    color: {p.orange[0]};
    letter-spacing: 0.2px;
}}
QLabel#VersionBadge {{
    background-color: {p.bg_card};
    color: {p.orange[0]};
    border: 1px solid {p.border_color};
    border-radius: 9px;
    padding: 1px 5px;
    font-size: 11px;
    font-weight: 700;
}}
QLabel#SectionLabel {{
    color: {p.orange[0]};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    padding-top: 6px;
}}

/* Cards & Panels */
QFrame#Card {{
    background-color: {p.bg_card};
    border: 1px solid {p.border_color};
    border-radius: 10px;
}}
QFrame#Card[dropTarget="true"] {{
    border: 2px solid {p.orange[0]};
}}
QFrame#Card[dragging="true"] {{
    border: 1px dashed {p.orange[0]};
}}
QLabel#DragGripLabel {{
    color: {p.text_secondary};
    font-size: 13px;
    font-weight: 700;
    letter-spacing: -1px;
    background: transparent;
    border: none;
}}
QFrame#ColorbarPreviewFrame {{
    background-color: {p.bg_card};
    border: none;
}}
QFrame#Card QLabel {{
    background: transparent;
}}
QFrame#CardAccentBar {{
    background-color: {p.orange[0]};
    border: none;
    border-radius: 2px;
}}
QFrame#CardAccentBar[variant="blue"] {{
    background-color: {p.blue[0]};
}}
QFrame#CardDivider {{
    background-color: {p.border_color};
    border: none;
    max-height: 1px;
}}
QLabel#CardTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {p.text_primary};
}}
QLabel#MutedLabel {{
    color: {p.text_secondary};
    font-size: 12px;
    background: transparent;
}}
QLabel#EmptyStateTitle {{
    color: {p.text_primary};
    font-size: 15px;
    font-weight: 700;
    background: transparent;
}}
QLabel#EmptyStateHint {{
    color: {p.text_secondary};
    font-size: 13px;
    background: transparent;
}}
QFrame#EmptyStateBox {{
    background-color: {p.bg_card};
    border: 1px solid {p.border_color};
    border-radius: 10px;
}}
QFrame#ToolRail {{
    background-color: {p.bg_card};
    border-left: 1px solid {p.border_color};
}}
QFrame#RailDivider {{
    background-color: {p.border_color};
    border: none;
    max-height: 1px;
}}
QFrame#ControlBar {{
    background-color: {p.bg_card};
    border-top: 1px solid {p.border_color};
}}
QFrame#ToolRail QLabel, QFrame#ControlBar QLabel,
QFrame#ToolRail QSlider, QFrame#ControlBar QSlider,
QFrame#ControlBar QCheckBox {{
    background: transparent;
}}
QFrame#ToolbarContainer {{
    background-color: {p.bg_card};
    border-bottom: 1px solid {p.border_color};
}}

/* Tabs */
QTabWidget::pane {{
    border: none;
    background-color: {p.bg_window};
}}
QTabBar {{
    background-color: {p.bg_sidebar};
    qproperty-drawBase: 0;
}}
QTabBar::tab {{
    background-color: transparent;
    color: {p.text_secondary};
    font-size: 15px;
    font-weight: 600;
    padding: 9px 16px;
    border: none;
    border-bottom: 3px solid transparent;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-top: 2px;
    margin-right: 3px;
}}
QTabBar::tab:hover {{
    color: {p.text_primary};
    background-color: {p.bg_hover};
}}
QTabBar::tab:selected {{
    color: {p.orange[0]};
    border-bottom: 3px solid {p.orange[0]};
    background-color: {p.bg_window};
}}
QTabBar[accent="blue"]::tab:selected {{
    color: {p.blue[0]};
    border-bottom: 3px solid {p.blue[0]};
    background-color: {p.bg_window};
}}

/* Buttons (fixed vertical height — never stretch when window is resized) */
QPushButton {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    border-radius: 7px;
    padding: 5px 14px;
    min-height: 20px;
    max-height: 20px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}
QPushButton:pressed {{
    background-color: {p.bg_card};
}}
QPushButton:disabled {{
    background-color: {p.bg_card};
    color: {p.text_disabled};
    border-color: {p.bg_input};
}}
QPushButton[compact="true"] {{
    padding: 5px 10px;
}}

QPushButton[variant="accent"] {{
    background-color: {p.orange[0]};
    color: {p.text_on_accent};
    border: none;
    padding: 5px 14px;
    min-height: 22px;
    max-height: 22px;
}}
QPushButton[variant="accent"]:hover {{
    background-color: {p.orange[1]};
}}
QPushButton[variant="accent"]:disabled {{
    background-color: {p.bg_input};
    color: {p.text_disabled};
}}

QPushButton[variant="primary"] {{
    background-color: {p.green[0]};
    color: #FFFFFF;
    border: none;
    padding: 5px 12px;
    min-height: 22px;
    max-height: 22px;
    font-size: 14px;
    font-weight: 700;
}}
QPushButton[variant="primary"]:hover {{
    background-color: {p.green[1]};
}}
QPushButton[variant="primary"]:disabled {{
    background-color: {p.bg_card};
    color: {p.text_disabled};
}}
QPushButton[variant="primary-danger"] {{
    background-color: {p.red[0]};
    color: #FFFFFF;
    border: none;
    padding: 5px 12px;
    min-height: 22px;
    max-height: 22px;
    font-size: 14px;
    font-weight: 700;
}}
QPushButton[variant="primary-danger"]:hover {{
    background-color: {p.red[1]};
}}
QPushButton[variant="primary-danger"]:disabled {{
    background-color: {p.bg_card};
    color: {p.text_disabled};
}}
QPushButton[variant="primary-inline"] {{
    background-color: {p.green[0]};
    color: #FFFFFF;
    border: 1px solid {p.green[0]};
    padding: 5px 14px;
    font-weight: 700;
}}
QPushButton[variant="primary-inline"]:hover {{
    background-color: {p.green[1]};
    border-color: {p.green[1]};
}}
QPushButton[variant="primary-inline"]:disabled {{
    background-color: {p.bg_card};
    color: {p.text_disabled};
    border-color: {p.bg_input};
}}

QPushButton[variant="danger"] {{
    background-color: transparent;
    color: {p.danger_text};
    border: 1px solid {p.red[0]};
    padding: 5px 14px;
}}
QPushButton[variant="danger"]:hover {{
    background-color: {p.red[0]};
    color: #FFFFFF;
}}
QPushButton[variant="danger"]:pressed {{
    background-color: {p.red[1]};
    color: #FFFFFF;
}}
QPushButton[variant="danger"]:disabled {{
    background-color: transparent;
    color: {p.text_disabled};
    border-color: {p.bg_input};
}}

QPushButton[variant="sidebar"] {{
    background-color: {p.bg_card};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    text-align: left;
    padding: 5px 12px;
}}
QPushButton[variant="sidebar"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}
QPushButton[variant="sidebar"]:checked {{
    background-color: {p.orange[0]};
    color: {p.text_on_accent};
    border-color: {p.orange[0]};
}}
QPushButton[variant="sidebar"]:disabled {{
    background-color: {p.bg_card};
    color: {p.text_disabled};
    border-color: {p.bg_input};
}}

QFrame#SplitButtonGroup {{
    background-color: {p.bg_card};
    border: 1px solid {p.border_color};
    border-radius: 7px;
    min-height: 30px;
    max-height: 30px;
}}
QFrame#SplitButtonGroup:hover {{
    border-color: {p.orange[0]};
}}
QFrame#SplitDivider {{
    background-color: {p.border_color};
    border: none;
    max-width: 1px;
    min-width: 1px;
    margin: 5px 0px;
}}
QPushButton[variant="split-left"] {{
    background-color: transparent;
    color: {p.text_primary};
    border: none;
    border-top-left-radius: 6px;
    border-bottom-left-radius: 6px;
    border-top-right-radius: 0px;
    border-bottom-right-radius: 0px;
    text-align: left;
    padding: 5px 12px;
    min-height: 20px;
    max-height: 20px;
}}
QPushButton[variant="split-left"]:hover {{
    background-color: {p.bg_hover};
}}
QPushButton[variant="split-left"]:checked {{
    background-color: {p.orange[0]};
    color: {p.text_on_accent};
}}
QPushButton[variant="split-right"] {{
    background-color: transparent;
    color: {p.text_primary};
    border: none;
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    padding: 0px;
    min-height: 30px;
    max-height: 30px;
}}
QPushButton[variant="split-right"]:hover {{
    background-color: {p.bg_hover};
}}

QPushButton[variant="card-action"] {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    text-align: left;
    padding: 5px 14px;
}}
QPushButton[variant="card-action"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}
QPushButton[variant="card-action"]:checked {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
    color: {p.orange[0]};
}}
QPushButton[variant="card-action"]:disabled {{
    background-color: {p.bg_card};
    color: {p.text_disabled};
    border-color: {p.bg_input};
}}

QPushButton[variant="tool"], QPushButton[variant="tool-blue"] {{
    background-color: {p.bg_input};
    border: 1px solid {p.border_color};
    border-radius: 7px;
    padding: 4px;
    min-height: 0px;
    max-height: 1000px;
}}
QPushButton[variant="tool"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}
QPushButton[variant="tool"]:checked {{
    background-color: {p.orange[0]};
    border-color: {p.orange[0]};
}}
QPushButton[variant="tool"]:disabled, QPushButton[variant="tool-blue"]:disabled {{
    background-color: {p.bg_card};
    border-color: {p.bg_input};
}}
QPushButton[variant="tool-blue"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.blue[0]};
}}
QPushButton[variant="tool-blue"]:checked {{
    background-color: {p.blue[0]};
    border-color: {p.blue[1]};
}}
QPushButton[variant="tool-primary"] {{
    background-color: {p.green[0]};
    border: none;
    border-radius: 7px;
    padding: 0px;
    min-width: 42px;
    max-width: 42px;
    min-height: 32px;
    max-height: 32px;
}}
QPushButton[variant="tool-primary"]:hover {{
    background-color: {p.green[1]};
}}
QPushButton[variant="tool-primary"]:disabled {{
    background-color: {p.bg_card};
}}
QPushButton[variant="tool-danger-filled"] {{
    background-color: {p.red[0]};
    border: none;
    border-radius: 7px;
    padding: 0px;
    min-width: 42px;
    max-width: 42px;
    min-height: 32px;
    max-height: 32px;
}}
QPushButton[variant="tool-danger-filled"]:hover {{
    background-color: {p.red[1]};
}}
QPushButton[variant="tool-danger-filled"]:disabled {{
    background-color: {p.bg_card};
}}
QPushButton#MiniAnalysisButton {{
    border: none;
    border-radius: 7px;
    padding: 0px;
    min-width: 42px;
    max-width: 42px;
    min-height: 32px;
    max-height: 32px;
}}
QPushButton[variant="tool-danger"] {{
    background-color: transparent;
    border: 1px solid {p.red[0]};
    border-radius: 7px;
    padding: 0px;
    min-height: 0px;
    max-height: 1000px;
}}
QPushButton[variant="tool-danger"]:hover {{
    background-color: {p.red[0]};
}}
QPushButton[variant="tool-danger"]:pressed {{
    background-color: {p.red[1]};
}}
QPushButton[variant="tool-danger"]:disabled {{
    background-color: transparent;
    border-color: {p.bg_input};
}}

QPushButton[variant="ghost"] {{
    background-color: transparent;
    border: none;
    padding: 4px 8px;
    min-height: 0px;
    max-height: 1000px;
}}
QPushButton[variant="ghost"]:hover {{
    background-color: {p.bg_hover};
    border-radius: 6px;
}}

QPushButton[variant="ghost-icon"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 0px;
    min-height: 0px;
    max-height: 1000px;
}}
QPushButton[variant="ghost-icon"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}
QPushButton#ThemeToggleButton {{
    min-width: 26px;
    max-width: 26px;
    min-height: 26px;
    max-height: 26px;
}}
QPushButton#SidebarBrandButton {{
    padding: 0px 4px;
    min-height: 36px;
    max-height: 36px;
}}
QPushButton#SidebarToggleWedge {{
    background: transparent;
    border: none;
    padding: 0px;
    min-height: 56px;
    max-height: 56px;
}}

QPushButton::menu-indicator {{
    image: url("{icon_combo_down}");
    subcontrol-origin: border;
    subcontrol-position: right center;
    width: 14px;
    height: 14px;
    right: 10px;
}}
QPushButton::menu-indicator:disabled {{
    image: url("{icon_spin_down_disabled}");
}}

/* Inputs, Combos & SpinBoxes */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    border-radius: 6px;
    padding: 5px 8px;
    min-height: 20px;
}}
QLineEdit:focus, QComboBox:focus {{
    border-color: {p.orange[0]};
}}
QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {p.border_color};
}}
QSpinBox[nobuttons="true"]:focus, QDoubleSpinBox[nobuttons="true"]:focus {{
    border-color: {p.orange[0]};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    background-color: {p.bg_window};
    color: {p.text_disabled};
    border-color: {p.border_color};
}}
QSpinBox, QDoubleSpinBox {{
    min-height: 30px;
    max-height: 30px;
    max-width: 160px;
    padding: 0px;
    qproperty-alignment: AlignCenter;
}}
QSpinBox QLineEdit, QDoubleSpinBox QLineEdit {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid transparent;
    border-radius: 0px;
    padding: 0px 2px;
    min-height: 0px;
    selection-background-color: {p.orange[0]};
    selection-color: {p.text_on_accent};
}}
QSpinBox QLineEdit:focus, QDoubleSpinBox QLineEdit:focus {{
    border: 1px solid {p.orange[0]};
}}
QSpinBox[nobuttons="true"] QLineEdit,
QDoubleSpinBox[nobuttons="true"] QLineEdit,
QSpinBox[nobuttons="true"] QLineEdit:focus,
QDoubleSpinBox[nobuttons="true"] QLineEdit:focus {{
    border: none;
}}
QSpinBox QLineEdit:disabled, QDoubleSpinBox QLineEdit:disabled {{
    background-color: {p.bg_window};
    color: {p.text_disabled};
    border: 1px solid transparent;
}}
QComboBox QLineEdit {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: none;
    border-radius: 0px;
    padding: 0px;
    min-height: 0px;
    selection-background-color: {p.orange[0]};
    selection-color: {p.text_on_accent};
}}
QComboBox QLineEdit:disabled {{
    background-color: {p.bg_window};
    color: {p.text_disabled};
}}
QComboBox QLineEdit:focus {{
    border: none;
}}
QSpinBox[compact="true"], QDoubleSpinBox[compact="true"] {{
    min-width: 114px;
    max-width: 122px;
    padding: 0px;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: left center;
    width: 30px;
    height: 30px;
    background-color: {p.bg_hover};
    border: 1px solid {p.border_color};
    border-top-left-radius: 6px;
    border-bottom-left-radius: 6px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: right center;
    width: 30px;
    height: 30px;
    background-color: {p.bg_hover};
    border: 1px solid {p.border_color};
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}}
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover,
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {{
    background-color: {p.spin_btn_hover};
    border-color: {p.border_color};
}}
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed,
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed {{
    background-color: {p.spin_btn_hover};
    border-color: {p.border_color};
}}
QSpinBox::down-button:disabled, QDoubleSpinBox::down-button:disabled,
QSpinBox::up-button:disabled, QDoubleSpinBox::up-button:disabled,
QSpinBox::down-button:off, QDoubleSpinBox::down-button:off,
QSpinBox::up-button:off, QDoubleSpinBox::up-button:off,
QSpinBox::down-button:disabled:hover, QDoubleSpinBox::down-button:disabled:hover,
QSpinBox::up-button:disabled:hover, QDoubleSpinBox::up-button:disabled:hover,
QSpinBox::down-button:off:hover, QDoubleSpinBox::down-button:off:hover,
QSpinBox::up-button:off:hover, QDoubleSpinBox::up-button:off:hover {{
    background-color: {p.bg_card};
    border-color: {p.border_color};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{icon_spin_up}");
    width: 14px;
    height: 14px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{icon_spin_down}");
    width: 14px;
    height: 14px;
}}
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover,
QSpinBox::up-arrow:pressed, QDoubleSpinBox::up-arrow:pressed {{
    image: url("{icon_spin_up_hover}");
}}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover,
QSpinBox::down-arrow:pressed, QDoubleSpinBox::down-arrow:pressed {{
    image: url("{icon_spin_down_hover}");
}}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled,
QSpinBox::up-arrow:off, QDoubleSpinBox::up-arrow:off {{
    image: url("{icon_spin_up_disabled}");
}}
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled,
QSpinBox::down-arrow:off, QDoubleSpinBox::down-arrow:off {{
    image: url("{icon_spin_down_disabled}");
}}

/* Blue accent overrides for Edge Detection tab */
QScrollArea#EdgeDetectionTab QLabel {{
    background: transparent;
}}
QScrollArea#EdgeDetectionTab QSpinBox:focus,
QScrollArea#EdgeDetectionTab QDoubleSpinBox:focus {{
    border-color: {p.border_color};
}}
QScrollArea#EdgeDetectionTab QSpinBox QLineEdit:focus,
QScrollArea#EdgeDetectionTab QDoubleSpinBox QLineEdit:focus {{
    border: 1px solid {p.blue[0]};
}}
QScrollArea#EdgeDetectionTab QSpinBox::up-arrow,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::up-arrow {{
    image: url("{icon_spin_up_blue}");
}}
QScrollArea#EdgeDetectionTab QSpinBox::down-arrow,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::down-arrow {{
    image: url("{icon_spin_down_blue}");
}}
QScrollArea#EdgeDetectionTab QSpinBox::up-arrow:hover,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::up-arrow:hover,
QScrollArea#EdgeDetectionTab QSpinBox::up-arrow:pressed,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::up-arrow:pressed {{
    image: url("{icon_spin_up_blue_hover}");
}}
QScrollArea#EdgeDetectionTab QSpinBox::down-arrow:hover,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::down-arrow:hover,
QScrollArea#EdgeDetectionTab QSpinBox::down-arrow:pressed,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::down-arrow:pressed {{
    image: url("{icon_spin_down_blue_hover}");
}}
QScrollArea#EdgeDetectionTab QSpinBox::up-arrow:disabled,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::up-arrow:disabled,
QScrollArea#EdgeDetectionTab QSpinBox::up-arrow:off,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::up-arrow:off {{
    image: url("{icon_spin_up_disabled}");
}}
QScrollArea#EdgeDetectionTab QSpinBox::down-arrow:disabled,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::down-arrow:disabled,
QScrollArea#EdgeDetectionTab QSpinBox::down-arrow:off,
QScrollArea#EdgeDetectionTab QDoubleSpinBox::down-arrow:off {{
    image: url("{icon_spin_down_disabled}");
}}
QScrollArea#EdgeDetectionTab QPushButton[variant="ghost-icon"]:hover {{
    border-color: {p.blue[0]};
}}
QComboBox {{
    padding: 5px 8px 5px 12px;
    min-height: 20px;
    max-height: 20px;
}}
QComboBox::drop-down {{
    border: none;
    width: 28px;
}}
QComboBox::down-arrow {{
    image: url("{icon_combo_down}");
    width: 14px;
    height: 14px;
}}
QComboBox::down-arrow:disabled {{
    image: url("{icon_spin_down_disabled}");
}}
QComboBox QAbstractItemView {{
    background-color: {p.bg_card};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    selection-background-color: {p.orange[0]};
    selection-color: {p.text_on_accent};
    outline: 0;
}}

/* CheckBoxes */
QCheckBox {{
    spacing: 8px;
    background: transparent;
}}
QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1.5px solid {p.border_color};
    background-color: {p.bg_input};
}}
QCheckBox::indicator:hover {{
    border-color: {p.orange[0]};
}}
QCheckBox::indicator:checked {{
    background-color: {p.orange[0]};
    border-color: {p.orange[0]};
    image: url("{icon_check}");
}}
QCheckBox::indicator:disabled {{
    background-color: {p.bg_window};
    border-color: {p.border_color};
}}

/* Sliders */
QSlider {{
    background: transparent;
}}
QSlider:horizontal {{
    max-width: 220px;
    max-height: 24px;
}}
QSlider[responsive="true"]:horizontal {{
    max-width: 400px;
}}
QSlider:vertical {{
    max-width: 24px;
    max-height: 160px;
}}
QSlider::groove:horizontal {{
    height: 5px;
    background: {p.border_color};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {p.orange[0]};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {p.orange[0]};
    border: 2px solid {p.bg_card};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{
    background: {p.orange[1]};
}}

QSlider::groove:vertical {{
    width: 5px;
    background: {p.border_color};
    border-radius: 2px;
}}
QSlider::add-page:vertical {{
    background: {p.orange[0]};
    border-radius: 2px;
}}
QSlider::handle:vertical {{
    background: {p.orange[0]};
    border: 2px solid {p.bg_card};
    width: 14px;
    height: 14px;
    margin: 0 -5px;
    border-radius: 7px;
}}
QSlider::handle:vertical:hover {{
    background: {p.orange[1]};
}}

/* Tables (Results & ROI Manager) */
QTableWidget {{
    background-color: {p.bg_card};
    alternate-background-color: {p.bg_window};
    gridline-color: {p.border_color};
    border: 1px solid {p.border_color};
    border-radius: 8px;
    selection-background-color: {p.bg_hover};
    selection-color: {p.text_primary};
}}
QTableWidget::item {{
    padding: 4px 8px;
}}
QTableWidget::item:hover {{
    background-color: {p.table_row_hover};
}}
QHeaderView::section {{
    background-color: {p.bg_sidebar};
    color: {p.text_primary};
    font-weight: 700;
    padding: 7px 10px;
    border: none;
    border-right: 1px solid {p.border_color};
    border-bottom: 2px solid {p.border_color};
}}

/* Text Boxes & Scroll Areas */
QPlainTextEdit, QTextEdit {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    border-radius: 6px;
    padding: 6px;
}}
QScrollArea {{
    border: none;
    background-color: transparent;
}}
QFrame#Sidebar QScrollArea,
QFrame#Sidebar QWidget#SidebarScrollContent,
QFrame#MiniSidebar QScrollArea,
QFrame#MiniSidebar QWidget#MiniSidebarScrollContent,
QFrame#ToolRail QScrollArea,
QFrame#ToolRail QWidget#ToolRailScrollContent,
QFrame#ControlBar QScrollArea,
QFrame#ControlBar QWidget#ControlBarScrollContent {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p.border_color};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.text_secondary};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p.border_color};
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p.text_secondary};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

/* Status Bar, HUD Pills & Progress Bar */
QStatusBar {{
    background-color: {p.bg_sidebar};
    color: {p.text_secondary};
    border-top: 1px solid {p.border_color};
    font-size: 12px;
    padding: 0px 6px;
}}
QStatusBar::item {{
    border: none;
}}
QStatusBar QLabel, QStatusBar QSizeGrip {{
    background: transparent;
}}
QStatusBar QLabel#StatusPill, QStatusBar QLabel#StatusPillAccent {{
    background-color: {p.bg_card};
    color: {p.orange[0]};
    border: 1px solid {p.border_color};
    border-radius: 9px;
    padding: 1px 9px;
    font-size: 11px;
    font-weight: 700;
    margin: 2px 2px;
}}
QProgressBar {{
    background-color: {p.bg_input};
    border: 1px solid {p.border_color};
    border-radius: 4px;
    text-align: center;
    color: {p.text_primary};
    font-size: 11px;
    max-height: 16px;
}}
QProgressBar::chunk {{
    background-color: {p.orange[0]};
    border-radius: 3px;
}}

/* Canvas Toolbar (Matplotlib QtAgg) */
QToolBar#PyPOLARToolbar {{
    background-color: {p.bg_card};
    border: none;
    spacing: 4px;
    padding: 4px 8px;
}}
QToolBar#PyPOLARToolbar QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px;
}}
QToolBar#PyPOLARToolbar QToolButton:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}
QToolBar#PyPOLARToolbar QToolButton:checked {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}

/* Right-aligned Toolbar Cursor Readout Capsule */
QFrame#CursorHudOverlay {{
    background-color: {p.bg_input};
    border: 1px solid {p.border_color};
    border-radius: 9px;
}}
QFrame#CursorHudOverlay QLabel {{
    background: transparent;
    border: none;
}}
QLabel#CursorHudKey {{
    color: {p.text_secondary};
    font-size: 11px;
    font-weight: 700;
}}
QLabel#CursorHudVal {{
    color: {p.text_primary};
    font-size: 12px;
    font-weight: 700;
}}
QLabel#CursorHudValAccent {{
    color: {p.orange[0]};
    font-size: 12px;
    font-weight: 700;
}}
QFrame#CursorHudSep {{
    background-color: {p.border_color};
    border: none;
}}

/* Tooltips */
QToolTip {{
    background-color: {p.bg_sidebar};
    color: {p.text_primary};
    border: 1px solid {p.orange[0]};
    border-radius: 5px;
    padding: 5px 8px;
    font-size: {TOOLTIP_FONTSIZE}px;
}}
"""


def _build_pypolar_style() -> Any:
    """Return a Fusion-based ``QProxyStyle`` that jumps every ``QSlider`` directly to click position."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QProxyStyle, QStyle

    left_btn = int(
        getattr(Qt.MouseButton.LeftButton, "value", Qt.MouseButton.LeftButton)
    )
    no_btn = int(getattr(Qt.MouseButton.NoButton, "value", Qt.MouseButton.NoButton))

    class _PyPOLARStyle(QProxyStyle):
        def styleHint(
            self,
            hint: QStyle.StyleHint,
            option: Any = None,
            widget: Any = None,
            returnData: Any = None,
        ) -> int:
            if hint == QStyle.StyleHint.SH_Slider_AbsoluteSetButtons:
                return left_btn
            if hint == QStyle.StyleHint.SH_Slider_PageSetButtons:
                return no_btn
            return super().styleHint(hint, option, widget, returnData)

    style = _PyPOLARStyle("Fusion")
    style.setObjectName("PyPOLARFusionStyle")
    return style


def _ensure_spinbox_lineedit_frame(widget: Any) -> None:
    """Enable the frame on a spinbox's internal ``QLineEdit`` so QSS borders paint around only the text box."""
    from PySide6.QtWidgets import QAbstractSpinBox

    if not isinstance(widget, QAbstractSpinBox):
        return
    le = widget.lineEdit()
    if le is None:
        return
    is_nobuttons = (
        widget.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.NoButtons
        or bool(widget.property("nobuttons"))
    )
    desired = not is_nobuttons
    if le.hasFrame() != desired:
        le.setFrame(desired)


def _install_spinbox_frame_filter(app: Any) -> None:
    """Ensure every ``QSpinBox`` / ``QDoubleSpinBox`` in ``app`` paints its focus outline on its entry box only."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QAbstractSpinBox

    if hasattr(app, "allWidgets"):
        for widget in app.allWidgets():
            if isinstance(widget, QAbstractSpinBox):
                _ensure_spinbox_lineedit_frame(widget)

    if getattr(app, "_pypolar_spinbox_frame_filter", None) is not None:
        return

    class _SpinBoxFrameFilter(QObject):
        def eventFilter(self, obj: QObject, event: QEvent) -> bool:
            et = event.type()
            if et in (
                QEvent.Type.Polish,
                QEvent.Type.Show,
                QEvent.Type.FocusIn,
                QEvent.Type.DynamicPropertyChange,
            ) and isinstance(obj, QAbstractSpinBox):
                _ensure_spinbox_lineedit_frame(obj)
            return False

    flt = _SpinBoxFrameFilter(app)
    app.installEventFilter(flt)
    app._pypolar_spinbox_frame_filter = flt


def _install_wheel_guard_filter(app: Any) -> None:
    """Prevent mouse-wheel/trackpad scrolling from modifying ``QComboBox`` and spinbox values.

    Instead, wheel events over closed option menus or spinners are forwarded to
    the nearest enclosing scrollable ``QAbstractScrollArea`` so scrolling only
    moves scroll bars (including open dropdown popup scroll bars).
    """
    if getattr(app, "_pypolar_wheel_guard_filter", None) is not None:
        return

    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import (
        QAbstractScrollArea,
        QAbstractSpinBox,
        QApplication,
        QComboBox,
        QLineEdit,
        QWidget,
    )

    def _forward_to_scroll_area(widget: QWidget, event: QWheelEvent) -> bool:
        parent = widget.parentWidget()
        while parent is not None:
            if isinstance(parent, QAbstractScrollArea):
                vbar = parent.verticalScrollBar()
                hbar = parent.horizontalScrollBar()
                can_v = vbar is not None and vbar.maximum() > vbar.minimum()
                can_h = hbar is not None and hbar.maximum() > hbar.minimum()
                vp = parent.viewport()
                if vp is not None and (can_v or can_h):
                    ev_copy = QWheelEvent(
                        vp.mapFromGlobal(event.globalPosition()),
                        event.globalPosition(),
                        event.pixelDelta(),
                        event.angleDelta(),
                        event.buttons(),
                        event.modifiers(),
                        event.phase(),
                        event.inverted(),
                    )
                    QApplication.sendEvent(vp, ev_copy)
                    if ev_copy.isAccepted():
                        event.accept()
                        return True
            parent = parent.parentWidget()
        return False

    class _WheelGuardFilter(QObject):
        def eventFilter(self, obj: QObject, event: QEvent) -> bool:
            if event.type() == QEvent.Type.Wheel and isinstance(event, QWheelEvent):
                target: Optional[QWidget] = None
                if isinstance(obj, (QComboBox, QAbstractSpinBox)):
                    target = obj
                elif isinstance(obj, QLineEdit) and isinstance(
                    obj.parent(), (QComboBox, QAbstractSpinBox)
                ):
                    target = obj.parent()  # type: ignore[assignment]
                if target is not None:
                    event.ignore()
                    _forward_to_scroll_area(target, event)
                    return True
            return False

    flt = _WheelGuardFilter(app)
    app.installEventFilter(flt)
    app._pypolar_wheel_guard_filter = flt


def _install_tooltip_max_width_filter(app: Any) -> None:
    """Cap tooltip width to at most half of the main window's width with clean word wrapping."""
    if getattr(app, "_pypolar_tooltip_width_filter", None) is not None:
        return

    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QLabel, QMainWindow

    def _main_window_width() -> int:
        if hasattr(app, "topLevelWidgets"):
            for w in app.topLevelWidgets():
                if type(w).__name__ == "Polarimetry" and w.isVisible() and w.width() > 0:
                    return int(w.width())
            for w in app.topLevelWidgets():
                if isinstance(w, QMainWindow) and w.isVisible() and w.width() > 0:
                    return int(w.width())
        active = app.activeWindow() if hasattr(app, "activeWindow") else None
        if active is not None and active.width() > 0:
            return int(active.width())
        return 1000

    class _TooltipMaxWidthFilter(QObject):
        def _constrain(self, tip: QLabel) -> None:
            if getattr(tip, "_pypolar_constraining", False):
                return
            max_w = max(180, _main_window_width() // 2)
            sig = (tip.text(), max_w)
            if (
                getattr(tip, "_pypolar_tip_sig", None) == sig
                and tip.width() <= max_w
            ):
                return
            tip._pypolar_constraining = True  # type: ignore[attr-defined]
            try:
                tip._pypolar_tip_sig = sig  # type: ignore[attr-defined]
                tip.setMaximumWidth(16777215)
                tip.setWordWrap(False)
                unwrapped = tip.sizeHint()
                if unwrapped.width() > max_w:
                    tip.setWordWrap(True)
                    tip.setMaximumWidth(max_w)
                    h = tip.heightForWidth(max_w)
                    if h <= 0:
                        h = tip.sizeHint().height()
                    tip.resize(max_w, h)
                else:
                    tip.setMaximumWidth(max_w)
                    if tip.size() != unwrapped:
                        tip.resize(unwrapped)
            finally:
                tip._pypolar_constraining = False  # type: ignore[attr-defined]

        def eventFilter(self, obj: QObject, event: QEvent) -> bool:
            if isinstance(obj, QLabel) and obj.objectName() == "qtooltip_label":
                et = event.type()
                if et in (QEvent.Type.Show, QEvent.Type.Resize):
                    self._constrain(obj)
            return False

    flt = _TooltipMaxWidthFilter(app)
    app.installEventFilter(flt)
    app._pypolar_tooltip_width_filter = flt


def apply_theme(
    app: Any,
    font_family: str = DEFAULT_FONTNAME,
    theme_mode: str = "dark",
) -> None:
    """Apply the Fusion palette and PyPOLAR QSS stylesheet (dark or light) to ``app``."""
    global _ACTIVE_THEME_MODE, _PALETTE_OVERRIDDEN
    from PySide6.QtGui import QColor, QFont, QPalette

    mode = normalize_theme_mode(theme_mode)
    _ACTIVE_THEME_MODE = mode
    _PALETTE_OVERRIDDEN = True
    p = get_palette(mode)

    cur_style = app.style() if hasattr(app, "style") else None
    base_style = (
        cur_style.baseStyle()
        if cur_style is not None and hasattr(cur_style, "baseStyle")
        else None
    )
    already_installed = (
        getattr(cur_style, "objectName", lambda: "")() == "PyPOLARFusionStyle"
        or getattr(base_style, "objectName", lambda: "")() == "PyPOLARFusionStyle"
    )
    if not already_installed:
        app.setStyle(_build_pypolar_style())
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(p.bg_window))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.Base, QColor(p.bg_input))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(p.bg_card))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(p.bg_sidebar))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.Text, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.Button, QColor(p.bg_input))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(p.orange[0]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(p.text_on_accent))
    app.setPalette(palette)
    app.setFont(QFont(font_family, DEFAULT_FONTSIZE))
    app.setStyleSheet(build_stylesheet(font_family, theme_mode=mode))
    _install_spinbox_frame_filter(app)
    _install_wheel_guard_filter(app)
    _install_tooltip_max_width_filter(app)
