"""Modern dark/light palettes, typography settings, and Qt stylesheet (QSS) for PyPOLAR."""

from __future__ import annotations

from dataclasses import dataclass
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
)

LIGHT_PALETTE = ThemePalette(
    mode="light",
    bg_window="#F3F5F8",
    bg_sidebar="#E9EDF3",
    bg_card="#FFFFFF",
    bg_input="#F7F9FC",
    bg_hover="#E5EBF3",
    border_color="#D2D9E4",
    text_primary="#1B202A",
    text_secondary="#5A6475",
    text_disabled="#9DA6B6",
    text_on_accent="#FFFFFF",
    orange=("#E8662E", "#F47D48"),
    green=("#2F855A", "#389A69"),
    red=("#C0463B", "#D6564A"),
    blue=("#2563EB", "#3B82F6"),
    danger_text="#C0463B",
    spin_btn_hover="#DCE3EE",
    table_row_hover="#EEF3FA",
    plot_bg="#F3F5F8",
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


def normalize_theme_mode(theme_mode: str) -> str:
    """Normalize a theme mode string to ``'dark'`` or ``'light'``."""
    mode = str(theme_mode or "dark").strip().lower()
    return mode if mode in VALID_THEME_MODES else "dark"


def get_palette(theme_mode: str | None = None) -> ThemePalette:
    """Return the :class:`ThemePalette` for ``theme_mode`` (or the active mode)."""
    mode = _ACTIVE_THEME_MODE if theme_mode is None else normalize_theme_mode(theme_mode)
    return LIGHT_PALETTE if mode == "light" else DARK_PALETTE


def active_theme_mode() -> str:
    """Return the currently active theme mode (``'dark'`` or ``'light'``)."""
    return _ACTIVE_THEME_MODE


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
QFrame#Sidebar {{
    background-color: {p.bg_sidebar};
    border-right: 1px solid {p.border_color};
}}
QFrame#Sidebar QLabel {{
    background: transparent;
}}
QLabel#BrandTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {p.orange[0]};
    letter-spacing: 0.5px;
}}
QLabel#VersionBadge {{
    background-color: {p.bg_card};
    color: {p.orange[0]};
    border: 1px solid {p.border_color};
    border-radius: 9px;
    padding: 1px 8px;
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
QFrame#Card QLabel {{
    background: transparent;
}}
QFrame#CardAccentBar {{
    background-color: {p.orange[0]};
    border: none;
    border-radius: 2px;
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
QPushButton#HistogramToggle {{
    background-color: {p.bg_input};
    border: 1px solid {p.border_color};
    border-radius: 7px;
    padding: 0px;
    min-height: 16px;
    max-height: 16px;
    min-width: 56px;
    max-width: 56px;
}}
QPushButton#HistogramToggle:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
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
    font-weight: 600;
    padding: 9px 18px;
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

/* Buttons */
QPushButton {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    border-radius: 7px;
    padding: 7px 14px;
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

QPushButton[variant="accent"] {{
    background-color: {p.orange[0]};
    color: {p.text_on_accent};
    border: none;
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
    padding: 10px 16px;
    font-size: 14px;
    font-weight: 700;
}}
QPushButton[variant="primary"]:hover {{
    background-color: {p.green[1]};
}}

QPushButton[variant="danger"] {{
    background-color: transparent;
    color: {p.danger_text};
    border: 1px solid {p.red[0]};
    padding: 8px 14px;
}}
QPushButton[variant="danger"]:hover {{
    background-color: {p.red[0]};
    color: #FFFFFF;
}}

QPushButton[variant="sidebar"] {{
    background-color: {p.bg_card};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    text-align: left;
    padding: 8px 12px;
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

QFrame#SplitButtonGroup {{
    background-color: {p.bg_card};
    border: 1px solid {p.border_color};
    border-radius: 7px;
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
    padding: 8px 12px;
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
}}
QPushButton[variant="split-right"]:hover {{
    background-color: {p.bg_hover};
}}

QPushButton[variant="card-action"] {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_color};
    text-align: left;
    padding: 7px 14px;
}}
QPushButton[variant="card-action"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}

QPushButton[variant="tool"] {{
    background-color: {p.bg_input};
    border: 1px solid {p.border_color};
    border-radius: 7px;
    padding: 4px;
}}
QPushButton[variant="tool"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
}}
QPushButton[variant="tool"]:checked {{
    background-color: {p.orange[0]};
    border-color: {p.orange[0]};
}}
QPushButton[variant="tool"]:disabled {{
    background-color: {p.bg_card};
    border-color: {p.bg_input};
}}
QPushButton[variant="tool-blue"]:checked {{
    background-color: {p.blue[0]};
    border-color: {p.blue[1]};
}}

QPushButton[variant="ghost"] {{
    background-color: transparent;
    border: none;
    padding: 4px 8px;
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
}}
QPushButton[variant="ghost-icon"]:hover {{
    background-color: {p.bg_hover};
    border-color: {p.orange[0]};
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
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {p.orange[0]};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    background-color: {p.bg_window};
    color: {p.text_disabled};
    border-color: {p.border_color};
}}
QSpinBox, QDoubleSpinBox {{
    min-height: 32px;
    max-width: 160px;
    padding: 0px 6px;
    qproperty-alignment: AlignCenter;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: left center;
    width: 32px;
    height: 32px;
    background-color: {p.bg_hover};
    border: 1px solid {p.border_color};
    border-top-left-radius: 6px;
    border-bottom-left-radius: 6px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: right center;
    width: 32px;
    height: 32px;
    background-color: {p.bg_hover};
    border: 1px solid {p.border_color};
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}}
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover,
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {{
    background-color: {p.spin_btn_hover};
    border-color: {p.orange[0]};
}}
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed,
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed {{
    background-color: {p.orange[0]};
    border-color: {p.orange[0]};
}}
QSpinBox::down-button:disabled, QDoubleSpinBox::down-button:disabled,
QSpinBox::up-button:disabled, QDoubleSpinBox::up-button:disabled {{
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
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {{
    image: url("{icon_spin_up_hover}");
}}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {{
    image: url("{icon_spin_down_hover}");
}}
QSpinBox::up-arrow:pressed, QDoubleSpinBox::up-arrow:pressed {{
    image: url("{icon_spin_up_pressed}");
}}
QSpinBox::down-arrow:pressed, QDoubleSpinBox::down-arrow:pressed {{
    image: url("{icon_spin_down_pressed}");
}}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled,
QSpinBox::up-arrow:off, QDoubleSpinBox::up-arrow:off {{
    image: url("{icon_spin_up_disabled}");
}}
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled,
QSpinBox::down-arrow:off, QDoubleSpinBox::down-arrow:off {{
    image: url("{icon_spin_down_disabled}");
}}
QComboBox {{
    padding: 5px 8px 5px 12px;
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


def apply_theme(
    app: Any,
    font_family: str = DEFAULT_FONTNAME,
    theme_mode: str = "dark",
) -> None:
    """Apply the Fusion palette and PyPOLAR QSS stylesheet (dark or light) to ``app``."""
    global _ACTIVE_THEME_MODE
    from PySide6.QtGui import QColor, QFont, QPalette

    mode = normalize_theme_mode(theme_mode)
    _ACTIVE_THEME_MODE = mode
    p = get_palette(mode)

    app.setStyle("Fusion")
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
