"""PySide6 Matplotlib canvas and dark-themed navigation toolbar for PyPOLAR."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib as mpl
import numpy as np
from matplotlib.backend_bases import MouseEvent, _Mode
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QFontDatabase, QIcon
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

    if not isinstance(toolbar, PyPOLARToolbar) and not getattr(
        toolbar, "_pypolar_hud_installed", False
    ):
        _install_cursor_hud_on_toolbar(toolbar)


def _install_cursor_hud_on_toolbar(toolbar: NavigationToolbar2QT) -> None:
    """Replace Matplotlib's plain ``locLabel`` with PyPOLAR's styled cursor readout capsule."""
    loc_label = getattr(toolbar, "locLabel", None)
    if loc_label is not None:
        for act in toolbar.actions():
            if toolbar.widgetForAction(act) is loc_label:
                act.setVisible(False)
                break
        loc_label.hide()

    spacer = QWidget(toolbar)
    spacer.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
    )
    spacer.setStyleSheet("background: transparent;")
    toolbar.addWidget(spacer)

    hud = CursorOverlayHUD(toolbar)
    hud_action = toolbar.addWidget(hud)
    hud_action.setVisible(False)

    right_pad = QWidget(toolbar)
    right_pad.setFixedWidth(4)
    right_pad.setStyleSheet("background: transparent;")
    toolbar.addWidget(right_pad)

    def _on_message(msg: str) -> None:
        hud.set_readout(msg)
        has_content = bool(hud.raw_message)
        hud_action.setVisible(has_content)
        hud.setVisible(has_content)

    orig_set_message = toolbar.set_message

    def _wrapped_set_message(s: str) -> None:
        orig_set_message(s)
        _on_message(s)

    toolbar.set_message = _wrapped_set_message  # type: ignore[method-assign]

    canvas = getattr(toolbar, "canvas", None)
    if canvas is not None and hasattr(canvas, "installEventFilter"):
        leave_filter = _CanvasLeaveFilter(toolbar, parent=toolbar)
        canvas.installEventFilter(leave_filter)
        toolbar._canvas_leave_filter = leave_filter  # type: ignore[attr-defined]

    toolbar.cursor_hud = hud  # type: ignore[attr-defined]
    toolbar._hud_action = hud_action  # type: ignore[attr-defined]
    toolbar._pypolar_hud_installed = True  # type: ignore[attr-defined]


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


_COORD_PAIR_RE = re.compile(
    r"([^\s=,|()]+)\s*=\s*([^\s,|()]+)"
)
_NEUTRAL_COORD_KEYS = frozenset({"x", "y", "b2", "a2", "count"})


def parse_cursor_readout(message: str) -> List[Tuple[str, str, bool]]:
    """Parse cursor readout text into ``(key, value, accent)`` tokens for the readout capsule.

    Supports default ``(x=128, y=256) | I=12450`` messages as well as custom
    ``format_coord`` outputs from Composite, Sticks, Histogram, and 1PF Disk
    Cone figures (e.g. ``(x=128, y=256)  ρ=45.2° | I=12450``,
    ``ρ=45.2° | Count=128``, ``(B2=0.12, A2=-0.34)  ρ=45°``).
    """
    clean = " ".join(message.strip().split())
    if not clean:
        return []
    matches = _COORD_PAIR_RE.findall(clean)
    if not matches:
        return [("", clean, False)]

    tokens: List[Tuple[str, str, bool]] = []
    has_primary_var = any(
        k.lower() not in _NEUTRAL_COORD_KEYS and k.lower() != "i"
        for k, _ in matches
    )
    for key, val in matches:
        k_lower = key.lower()
        is_accent = (
            (k_lower == "i" and not has_primary_var)
            or (k_lower not in _NEUTRAL_COORD_KEYS and k_lower != "i")
        )
        tokens.append((key, val, is_accent))
    return tokens


class CursorOverlayHUD(QFrame):
    """Sleek rounded pill readout displaying tabular ``x``, ``y``, and ``I`` values."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tokens_sig: Tuple[Tuple[str, bool], ...] = ()
        self._val_labels: List[QLabel] = []
        self._raw_message: str = ""

        self.setObjectName("CursorHudOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(26)

        self._mono_font = QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont
        )
        self._mono_font.setPointSize(11)
        self._mono_font.setBold(True)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(8, 2, 8, 2)
        self._layout.setSpacing(6)
        self.hide()

    @property
    def raw_message(self) -> str:
        """Most recent cursor text rendered in the readout capsule."""
        return self._raw_message

    def _clear_layout(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._val_labels.clear()

    def _rebuild_slots(self, tokens: List[Tuple[str, str, bool]]) -> None:
        self._clear_layout()
        for idx, (key, val, is_accent) in enumerate(tokens):
            if idx > 0:
                sep = QFrame(self)
                sep.setObjectName("CursorHudSep")
                sep.setFixedSize(1, 13)
                self._layout.addWidget(sep)

            if key:
                pair = QWidget(self)
                pair.setStyleSheet("background: transparent;")
                pair_layout = QHBoxLayout(pair)
                pair_layout.setContentsMargins(0, 0, 0, 0)
                pair_layout.setSpacing(3)

                k_lbl = QLabel(key, pair)
                k_lbl.setObjectName("CursorHudKey")
                pair_layout.addWidget(k_lbl)

                v_lbl = QLabel(val, pair)
                v_lbl.setObjectName(
                    "CursorHudValAccent" if is_accent else "CursorHudVal"
                )
                v_lbl.setFont(self._mono_font)
                v_lbl.setAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                k_lower = key.lower()
                if k_lower in ("x", "y"):
                    v_lbl.setMinimumWidth(28)
                elif k_lower in ("i", "count", "b2", "a2"):
                    v_lbl.setMinimumWidth(40)
                else:
                    v_lbl.setMinimumWidth(38)
                pair_layout.addWidget(v_lbl)

                self._layout.addWidget(pair)
                self._val_labels.append(v_lbl)
            else:
                v_lbl = QLabel(val, self)
                v_lbl.setObjectName("CursorHudVal")
                v_lbl.setFont(self._mono_font)
                self._layout.addWidget(v_lbl)
                self._val_labels.append(v_lbl)

        self._tokens_sig = tuple((k, acc) for k, _, acc in tokens)

    def set_readout(self, message: str) -> None:
        """Update the readout capsule (hides cleanly when empty)."""
        clean = " ".join(message.strip().split())
        self._raw_message = clean
        tokens = parse_cursor_readout(clean)
        if not tokens:
            self.hide()
            return

        sig = tuple((k, acc) for k, _, acc in tokens)
        if sig != self._tokens_sig or len(self._val_labels) != len(tokens):
            self._rebuild_slots(tokens)
        else:
            for lbl, (_, val, _) in zip(self._val_labels, tokens):
                lbl.setText(val)

        self.adjustSize()
        self.updateGeometry()
        if not self.isVisible():
            self.show()


class _CanvasLeaveFilter(QObject):
    """Clear the toolbar cursor readout immediately when the pointer leaves the canvas."""

    def __init__(
        self, toolbar: NavigationToolbar2QT, parent: Optional[QObject] = None
    ) -> None:
        super().__init__(parent)
        self._toolbar = toolbar

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Leave:
            self._toolbar.set_message("")
        return False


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
        *,
        show_toolbar_coords: bool = False,
    ) -> None:
        self._tab_title = tab_title
        self._show_toolbar_coords = bool(show_toolbar_coords)
        super().__init__(canvas, parent, coordinates=False)
        self.setMovable(False)
        self.setFloatable(False)
        style_matplotlib_toolbar(self)

        # Push styled cursor readout capsule to the right end of the toolbar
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
        self._coord_action = self.addWidget(self._coord_label)
        self._coord_action.setVisible(self._show_toolbar_coords)

        self.cursor_hud = CursorOverlayHUD(self)
        self._hud_action = self.addWidget(self.cursor_hud)
        self._hud_action.setVisible(False)
        right_pad = QWidget(self)
        right_pad.setFixedWidth(4)
        right_pad.setStyleSheet("background: transparent;")
        self.addWidget(right_pad)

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
        if not self._show_toolbar_coords:
            self.cursor_hud.set_readout(s)
            has_content = bool(self.cursor_hud.raw_message)
            self._hud_action.setVisible(has_content)
            self.cursor_hud.setVisible(has_content)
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
            self.canvas,
            parent=toolbar_container,
            tab_title=tab_title,
            show_toolbar_coords=False,
        )
        tb_layout.addWidget(self.toolbar)

        # Expose the right-aligned toolbar cursor readout capsule and clear on canvas leave
        self.cursor_hud = self.toolbar.cursor_hud
        self._canvas_leave_filter = _CanvasLeaveFilter(self.toolbar, parent=self)
        self.canvas.installEventFilter(self._canvas_leave_filter)

        layout.addWidget(toolbar_container)
        layout.addWidget(self.canvas, stretch=1)
        self.canvas.draw()
