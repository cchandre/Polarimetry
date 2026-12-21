"""PySide6 Matplotlib canvas and dark-themed navigation toolbar for PyPOLAR."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, Optional

import matplotlib as mpl
import numpy as np
from matplotlib.backend_bases import MouseEvent, _Mode
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pypolar.config import ICONS_DIR
from pypolar.theme import ORANGE, TEXT_DISABLED
from pypolar.ui.widgets import (
    ICON_DPR_SCALES,
    _tint_pixmap,
    load_tinted_icon,
    load_vector_icon,
)


TOOLBAR_ICON_MAP: Dict[str, str] = {
    "home": "home",
    "back": "backward",
    "forward": "forward",
    "pan": "pan",
    "zoom": "zoom",
    "save_figure": "save",
}

TOOLBAR_VECTOR_ICON_MAP: Dict[str, str] = {
    "configure_subplots": "subplots",
    "edit_parameters": "edit_parameters",
}


def _tint_existing_icon(
    icon: QIcon,
    color: str,
    *,
    active_color: str,
    size: int = 22,
) -> QIcon:
    """Re-tint an existing ``QIcon`` into PyPOLAR's orange normal/active/disabled states."""
    base_pm = icon.pixmap(QSize(size * 2, size * 2))
    if base_pm.isNull():
        return icon
    tinted = QIcon()
    for dpr in ICON_DPR_SCALES:
        tinted.addPixmap(
            _tint_pixmap(base_pm, color, size, dpr=dpr),
            QIcon.Mode.Normal,
            QIcon.State.Off,
        )
        tinted.addPixmap(
            _tint_pixmap(base_pm, TEXT_DISABLED, size, dpr=dpr),
            QIcon.Mode.Disabled,
            QIcon.State.Off,
        )
        active_pm = _tint_pixmap(base_pm, active_color, size, dpr=dpr)
        tinted.addPixmap(active_pm, QIcon.Mode.Normal, QIcon.State.On)
        tinted.addPixmap(active_pm, QIcon.Mode.Active, QIcon.State.On)
    return tinted


def style_matplotlib_toolbar(
    toolbar: NavigationToolbar2QT,
    *,
    color: Optional[str] = None,
    active_color: Optional[str] = None,
) -> None:
    """Apply PyPOLAR's orange toolbar icons and styling to any QtAgg navigation toolbar.

    Replaces the standard navigation actions (Home, Back, Forward, Pan, Zoom,
    Save) with the same PyPOLAR orange icons used in the Intensity and
    Thresholding/Mask tabs, and tints any remaining Matplotlib toolbar icons
    (such as Subplots / Customize) to match in orange.
    """
    orange_normal = color or ORANGE[0]
    orange_active = active_color or ORANGE[1]

    toolbar.setObjectName("PyPOLARToolbar")
    toolbar.setIconSize(QSize(20, 20))
    toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

    actions_map: Dict[str, Any] = getattr(toolbar, "_actions", {}) or {}
    handled_actions = set()

    # Replace standard navigation icons with PyPOLAR's HiDPI orange icons
    for callback, icon_stem in TOOLBAR_ICON_MAP.items():
        action = actions_map.get(callback)
        if action is None and callback == "save_figure":
            action = actions_map.get("save") or actions_map.get("Save")
        icon_path = ICONS_DIR / f"{icon_stem}.png"
        if action is not None and icon_path.exists():
            action.setIcon(
                load_tinted_icon(
                    icon_path,
                    color=orange_normal,
                    size=22,
                    active_color=orange_active,
                )
            )
            handled_actions.add(id(action))

    # Replace standard Matplotlib extra actions with full-size PyPOLAR vector icons
    for callback, vector_stem in TOOLBAR_VECTOR_ICON_MAP.items():
        action = actions_map.get(callback)
        if action is not None:
            action.setIcon(
                load_vector_icon(
                    vector_stem,
                    color=orange_normal,
                    size=22,
                    active_color=orange_active,
                )
            )
            handled_actions.add(id(action))

    # Tint any other remaining Matplotlib actions in orange
    for action in actions_map.values():
        if action is None or id(action) in handled_actions:
            continue
        existing = action.icon()
        if not existing.isNull():
            action.setIcon(
                _tint_existing_icon(
                    existing,
                    orange_normal,
                    active_color=orange_active,
                    size=22,
                )
            )

    loc_label = getattr(toolbar, "locLabel", None)
    if loc_label is not None:
        loc_label.setObjectName("MutedLabel")


def install_pypolar_matplotlib_toolbar() -> None:
    """Ensure every standalone QtAgg Matplotlib figure window uses PyPOLAR's orange toolbar icons."""
    if getattr(NavigationToolbar2QT, "_pypolar_icons_installed", False):
        return
    orig_init = NavigationToolbar2QT.__init__

    def _patched_init(self: NavigationToolbar2QT, *args: Any, **kwargs: Any) -> None:
        orig_init(self, *args, **kwargs)
        if not isinstance(self, PyPOLARToolbar):
            try:
                style_matplotlib_toolbar(self)
            except Exception:
                pass

    NavigationToolbar2QT.__init__ = _patched_init  # type: ignore[method-assign]
    NavigationToolbar2QT._pypolar_icons_installed = True  # type: ignore[attr-defined]


class PyPOLARToolbar(NavigationToolbar2QT):
    """Dark-themed Qt navigation toolbar with custom Material icons and cursor readout."""

    cursor_message_changed = Signal(str)

    toolitems = (
        ("Home", "Reset original view", "home", "home"),
        ("Back", "Back to previous view", "backward", "back"),
        ("Forward", "Forward to next view", "forward", "forward"),
        (
            "Pan",
            "Left button pans, right button zooms; x/y fixes axis, CTRL fixes aspect",
            "pan",
            "pan",
        ),
        ("Zoom", "Zoom to rectangle; x/y fixes axis", "zoom", "zoom"),
        ("Save", "Save image from tab", "save", "save_figure"),
    )

    def __init__(
        self,
        canvas: FigureCanvasQTAgg,
        parent: Optional[QWidget] = None,
        tab_title: str = "",
    ) -> None:
        self._tab_title = tab_title
        super().__init__(canvas, parent, coordinates=False)
        self.setMovable(False)
        self.setFloatable(False)
        style_matplotlib_toolbar(self)

        # Push coordinate readout to the right end of the toolbar
        spacer = QWidget(self)
        spacer.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        spacer.setStyleSheet("background: transparent;")
        self.addWidget(spacer)

        self._coord_label = QLabel("", self)
        self._coord_label.setObjectName("MutedLabel")
        self._coord_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._coord_label.setContentsMargins(0, 0, 6, 0)
        self.addWidget(self._coord_label)

    def reset_mode(self) -> None:
        """Deactivate active Zoom/Pan mode, releasing Matplotlib's mouse callbacks & widgetlock."""
        if self.mode == _Mode.ZOOM:
            self.zoom()
        elif self.mode == _Mode.PAN:
            self.pan()
        elif self.mode != _Mode.NONE:
            self.mode = _Mode.NONE
            self._update_buttons_checked()

    def home(self, *args: Any) -> None:
        super().home(*args)
        self.reset_mode()

    def set_message(self, s: str) -> None:
        clean = s.replace("\n", "   ")
        self._coord_label.setText(clean)
        self.cursor_message_changed.emit(clean)

    def _mouse_event_to_message(self, event: MouseEvent) -> str:
        if event.inaxes and event.inaxes.get_navigate():
            if event.xdata is None or event.ydata is None:
                return ""
            # Respect custom format_coord callbacks attached by Composite / Sticks / Histogram plots
            if "format_coord" in event.inaxes.__dict__:
                try:
                    return str(event.inaxes.format_coord(event.xdata, event.ydata))
                except Exception:
                    pass
            try:
                ix = int(math.floor(float(event.xdata) + 0.5))
                iy = int(math.floor(float(event.ydata) + 0.5))
                msg = f"(x={ix}, y={iy})"
            except (ValueError, OverflowError, TypeError):
                return ""
            artists = [
                a
                for a in getattr(event.inaxes, "_mouseover_set", ())
                if a.contains(event)[0] and a.get_visible()
            ]
            if artists:
                top_artist = max(artists, key=lambda a: a.get_zorder())
                if top_artist is not event.inaxes.patch:
                    data = top_artist.get_cursor_data(event)
                    if data is not None and not np.ma.is_masked(data):
                        val = float(np.sum(data))
                        if np.isfinite(val):
                            msg += f"   |   I={int(round(val))}"
            return msg
        return ""

    def save_figure(self, *args: Any) -> None:
        filetypes = self.canvas.get_supported_filetypes_grouped()
        default_ext = self.canvas.get_default_filetype()
        filters = []
        selected_filter = ""
        for name, exts in sorted(filetypes.items()):
            patterns = " ".join(f"*.{ext}" for ext in exts)
            entry = f"{name} ({patterns})"
            filters.append(entry)
            if default_ext in exts:
                selected_filter = entry

        start_dir = Path(mpl.rcParams["savefig.directory"]).expanduser()
        start_path = str(start_dir / self.canvas.get_default_filename())
        title = (
            f"Save image from '{self._tab_title}' tab"
            if self._tab_title
            else "Save image"
        )
        fname, _ = QFileDialog.getSaveFileName(
            self,
            title,
            start_path,
            ";;".join(filters),
            selected_filter,
        )
        if not fname:
            return
        if str(start_dir) != "":
            mpl.rcParams["savefig.directory"] = str(Path(fname).parent)
        try:
            self.canvas.figure.savefig(fname)
        except Exception as exc:
            QMessageBox.critical(self, "Error Saving File", str(exc))


class PyPOLARCanvasWidget(QWidget):
    """Composite Qt widget containing a top :class:`PyPOLARToolbar` and :class:`FigureCanvasQTAgg`."""

    def __init__(
        self,
        fig: Any,
        parent: Optional[QWidget] = None,
        tab_title: str = "",
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.canvas = FigureCanvasQTAgg(fig)
        self.canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        toolbar_container = QFrame(self)
        toolbar_container.setObjectName("ToolbarContainer")
        tb_layout = QHBoxLayout(toolbar_container)
        tb_layout.setContentsMargins(0, 0, 0, 0)
        self.toolbar = PyPOLARToolbar(
            self.canvas, parent=toolbar_container, tab_title=tab_title
        )
        tb_layout.addWidget(self.toolbar)

        layout.addWidget(toolbar_container)
        layout.addWidget(self.canvas, stretch=1)
        self.canvas.draw()
