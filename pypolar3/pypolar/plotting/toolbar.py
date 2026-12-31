"""PySide6 Matplotlib canvas and dark-themed navigation toolbar for PyPOLAR."""

from __future__ import annotations

import io
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib as mpl
import numpy as np
from matplotlib.backend_bases import MouseEvent, _Mode
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QFontDatabase, QIcon, QImage
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSizePolicy,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from pypolar.config import ICONS_DIR
from pypolar.theme import ORANGE, get_palette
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

EXTRA_TOOLBAR_ICON_MAP: Dict[str, str] = {
    "copy_figure": "copy_selected",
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
            _tint_pixmap(base_pm, get_palette().text_disabled, size, dpr=dpr),
            QIcon.Mode.Disabled,
            QIcon.State.Off,
        )
        active_pm = _tint_pixmap(base_pm, active_color, size, dpr=dpr)
        tinted.addPixmap(active_pm, QIcon.Mode.Normal, QIcon.State.On)
        tinted.addPixmap(active_pm, QIcon.Mode.Active, QIcon.State.On)
    return tinted


def remove_pan_zoom_from_toolbar(toolbar: Optional[NavigationToolbar2QT]) -> None:
    """Remove Pan and Zoom actions from ``toolbar`` (used for Histogram figures)."""
    if toolbar is None:
        return
    if hasattr(toolbar, "reset_mode"):
        try:
            toolbar.reset_mode()
        except Exception:
            pass
    elif getattr(toolbar, "mode", _Mode.NONE) in (_Mode.PAN, _Mode.ZOOM):
        try:
            if toolbar.mode == _Mode.PAN:
                toolbar.pan()
            elif toolbar.mode == _Mode.ZOOM:
                toolbar.zoom()
        except Exception:
            pass
    actions_map: Dict[str, Any] = getattr(toolbar, "_actions", {}) or {}
    for key in ("pan", "zoom"):
        act = actions_map.pop(key, None)
        if act is not None:
            toolbar.removeAction(act)
    toolbar.pan = lambda *_args, **_kwargs: None  # type: ignore[method-assign]
    toolbar.zoom = lambda *_args, **_kwargs: None  # type: ignore[method-assign]


def _position_hud_bottom_right(
    hud: "CursorOverlayHUD", canvas: QWidget, *, margin: int = 10
) -> None:
    """Pin ``hud`` cleanly to the bottom-right corner of ``canvas``."""
    hud.adjustSize()
    x = max(margin, canvas.width() - hud.width() - margin)
    y = max(margin, canvas.height() - hud.height() - margin)
    hud.move(x, y)
    hud.raise_()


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

    # Replace standard navigation icons (and PyPOLAR extras like Copy) with HiDPI orange icons
    for callback, icon_stem in (*TOOLBAR_ICON_MAP.items(), *EXTRA_TOOLBAR_ICON_MAP.items()):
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

    fig = getattr(getattr(toolbar, "canvas", None), "figure", None)
    if getattr(fig, "type", None) == "Histogram":
        remove_pan_zoom_from_toolbar(toolbar)

    _install_axis_lock_support(toolbar)

    if not isinstance(toolbar, PyPOLARToolbar) and not getattr(
        toolbar, "_pypolar_hud_installed", False
    ):
        _install_cursor_hud_on_toolbar(toolbar)


def _install_axis_lock_support(toolbar: NavigationToolbar2QT) -> None:
    """Ensure holding ``x`` or ``y`` reliably locks Pan and Zoom to that axis."""
    canvas = getattr(toolbar, "canvas", None)
    if isinstance(canvas, QWidget):
        canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    for act in toolbar.actions():
        btn = toolbar.widgetForAction(act)
        if isinstance(btn, QWidget):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    if getattr(toolbar, "_pypolar_axis_lock_installed", False):
        return
    toolbar._axis_lock_key = None  # type: ignore[attr-defined]

    actions_map: Dict[str, Any] = getattr(toolbar, "_actions", {}) or {}
    for key in ("pan", "zoom"):
        act = actions_map.get(key)
        if act is not None and hasattr(act, "toggled"):
            def _focus_canvas_on_toggle(checked: bool, target_canvas: Any = canvas) -> None:
                if checked and isinstance(target_canvas, QWidget):
                    target_canvas.setFocus(Qt.FocusReason.OtherFocusReason)
                else:
                    toolbar._axis_lock_key = None  # type: ignore[attr-defined]

            act.toggled.connect(_focus_canvas_on_toggle)

    def _inject_axis_key(event: Any) -> None:
        if event is None:
            return
        cur_key = getattr(event, "key", None)
        if isinstance(cur_key, str) and cur_key in ("X", "Y"):
            event.key = cur_key.lower()
            return
        lock_key = getattr(toolbar, "_axis_lock_key", None)
        if lock_key in ("x", "y") and cur_key in (None, ""):
            event.key = lock_key

    for method_name in ("press_pan", "drag_pan", "press_zoom", "drag_zoom", "release_zoom"):
        orig = getattr(toolbar, method_name, None)
        if callable(orig):
            def _make_wrapper(fn: Any):
                def _wrapped(event: Any, *args: Any, **kwargs: Any) -> Any:
                    _inject_axis_key(event)
                    return fn(event, *args, **kwargs)

                return _wrapped

            setattr(toolbar, method_name, _make_wrapper(orig))

    toolbar._pypolar_axis_lock_installed = True  # type: ignore[attr-defined]


def _install_cursor_hud_on_toolbar(toolbar: NavigationToolbar2QT) -> None:
    """Replace Matplotlib's plain ``locLabel`` with PyPOLAR's bottom-right canvas cursor capsule."""
    loc_label = getattr(toolbar, "locLabel", None)
    if loc_label is not None:
        for act in toolbar.actions():
            if toolbar.widgetForAction(act) is loc_label:
                act.setVisible(False)
                break
        loc_label.hide()

    canvas = getattr(toolbar, "canvas", None)
    hud_parent = canvas if isinstance(canvas, QWidget) else toolbar
    hud = CursorOverlayHUD(hud_parent)

    def _on_message(msg: str) -> None:
        hud.set_readout(msg)
        has_content = bool(hud.raw_message)
        if has_content and isinstance(canvas, QWidget):
            _position_hud_bottom_right(hud, canvas)
        hud.setVisible(has_content)

    orig_set_message = toolbar.set_message

    def _wrapped_set_message(s: str) -> None:
        orig_set_message(s)
        _on_message(s)

    toolbar.set_message = _wrapped_set_message  # type: ignore[method-assign]

    if canvas is not None and hasattr(canvas, "installEventFilter"):
        hud_filter = _CanvasLeaveFilter(
            toolbar, hud=hud, bottom_right=True, parent=toolbar
        )
        canvas.installEventFilter(hud_filter)
        toolbar._canvas_leave_filter = hud_filter  # type: ignore[attr-defined]

    toolbar.cursor_hud = hud  # type: ignore[attr-defined]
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
    """Clear the cursor readout on canvas leave and keep bottom-right HUDs aligned on resize."""

    def __init__(
        self,
        toolbar: NavigationToolbar2QT,
        *,
        hud: Optional[CursorOverlayHUD] = None,
        bottom_right: bool = False,
        margin: int = 10,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._toolbar = toolbar
        self._hud = hud
        self._bottom_right = bool(bottom_right)
        self._margin = int(margin)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        ev_type = event.type()
        if ev_type == QEvent.Type.Leave:
            self._toolbar.set_message("")
        elif ev_type == QEvent.Type.Enter:
            if (
                self._toolbar.mode in (_Mode.PAN, _Mode.ZOOM)
                and isinstance(obj, QWidget)
                and not isinstance(
                    QApplication.focusWidget(),
                    (QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit),
                )
            ):
                obj.setFocus(Qt.FocusReason.MouseFocusReason)
        elif ev_type == QEvent.Type.MouseButtonPress:
            if self._toolbar.mode in (_Mode.PAN, _Mode.ZOOM) and isinstance(
                obj, QWidget
            ):
                obj.setFocus(Qt.FocusReason.MouseFocusReason)
        elif ev_type == QEvent.Type.KeyPress:
            key = getattr(event, "key", lambda: None)()
            if key == Qt.Key.Key_X:
                self._toolbar._axis_lock_key = "x"  # type: ignore[attr-defined]
            elif key == Qt.Key.Key_Y:
                self._toolbar._axis_lock_key = "y"  # type: ignore[attr-defined]
        elif ev_type == QEvent.Type.KeyRelease:
            is_auto = getattr(event, "isAutoRepeat", lambda: False)()
            if not is_auto:
                key = getattr(event, "key", lambda: None)()
                cur = getattr(self._toolbar, "_axis_lock_key", None)
                if (key == Qt.Key.Key_X and cur == "x") or (
                    key == Qt.Key.Key_Y and cur == "y"
                ):
                    self._toolbar._axis_lock_key = None  # type: ignore[attr-defined]
        elif ev_type == QEvent.Type.FocusOut:
            self._toolbar._axis_lock_key = None  # type: ignore[attr-defined]
        elif (
            ev_type == QEvent.Type.Resize
            and self._bottom_right
            and self._hud is not None
            and isinstance(obj, QWidget)
            and not self._hud.isHidden()
        ):
            _position_hud_bottom_right(self._hud, obj, margin=self._margin)
        return False


def save_canvas_figure(
    canvas: FigureCanvasQTAgg,
    parent: Optional[QWidget] = None,
    *,
    title: str = "Save image",
    default_filename: Optional[str] = None,
    savefig_kwargs: Optional[Dict[str, Any]] = None,
) -> Optional[Path]:
    """Prompt for a destination path and save ``canvas.figure`` as an image/PDF or ``.pyfig``."""
    filetypes = canvas.get_supported_filetypes_grouped()
    default_ext = canvas.get_default_filetype()
    filters = []
    selected_filter = ""
    for name, exts in sorted(filetypes.items()):
        patterns = " ".join(f"*.{ext}" for ext in exts)
        entry = f"{name} ({patterns})"
        filters.append(entry)
        if default_ext in exts:
            selected_filter = entry

    pyfig_filter = "PyPOLAR Interactive Figure (*.pyfig)"
    has_pyfig_spec = getattr(canvas.figure, "_pypolar_spec", None) is not None
    if has_pyfig_spec:
        filters.append(pyfig_filter)

    start_dir = Path(mpl.rcParams["savefig.directory"]).expanduser()
    filename = default_filename or canvas.get_default_filename()
    start_path = str(start_dir / filename)
    fname, chosen_filter = QFileDialog.getSaveFileName(
        parent,
        title,
        start_path,
        ";;".join(filters),
        selected_filter,
    )
    if not fname:
        return None
    out_path = Path(fname)
    if chosen_filter == pyfig_filter and out_path.suffix.lower() != ".pyfig":
        out_path = out_path.with_suffix(".pyfig")
    if str(start_dir) != "":
        mpl.rcParams["savefig.directory"] = str(out_path.parent)
    try:
        if out_path.suffix.lower() == ".pyfig":
            from pypolar.io.writers import save_figure

            save_figure(canvas.figure, out_path, ".pyfig")
        else:
            canvas.figure.savefig(str(out_path), **(savefig_kwargs or {}))
    except Exception as exc:
        QMessageBox.critical(parent, "Error Saving File", str(exc))
        return None
    return out_path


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
        embed_cursor_hud: bool = True,
    ) -> None:
        self._tab_title = tab_title
        self._show_toolbar_coords = bool(show_toolbar_coords)
        self._embed_cursor_hud = bool(embed_cursor_hud)
        self._external_hud: Optional[CursorOverlayHUD] = None
        self._external_hud_canvas: Optional[QWidget] = None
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

    def set_external_cursor_hud(
        self, hud: CursorOverlayHUD, canvas: QWidget
    ) -> None:
        """Route cursor readouts to a bottom-right floating ``hud`` overlaid on ``canvas``."""
        self._external_hud = hud
        self._external_hud_canvas = canvas
        self._embed_cursor_hud = False
        self._hud_action.setVisible(False)
        self.cursor_hud.hide()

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
            if self._external_hud is not None:
                self._external_hud.set_readout(s)
                has_content = bool(self._external_hud.raw_message)
                if has_content and self._external_hud_canvas is not None:
                    _position_hud_bottom_right(
                        self._external_hud, self._external_hud_canvas
                    )
                self._external_hud.setVisible(has_content)
            elif self._embed_cursor_hud:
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

    def copy_figure(self, *args: Any) -> bool:
        """Render ``self.canvas.figure`` as a crisp 200 DPI PNG onto the OS clipboard."""
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return False
        buf = io.BytesIO()
        try:
            self.canvas.figure.savefig(
                buf,
                format="png",
                dpi=200,
                facecolor=self.canvas.figure.get_facecolor(),
                bbox_inches="tight",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Copy Figure", f"Could not copy figure:\n{exc}")
            return False
        img = QImage.fromData(buf.getvalue(), "PNG")
        if img.isNull():
            return False
        clipboard.setImage(img)
        return True

    def save_figure(self, *args: Any) -> None:
        title = (
            f"Save image from '{self._tab_title}' tab"
            if self._tab_title
            else "Save image"
        )
        save_canvas_figure(self.canvas, self, title=title)


class PyPOLAROutputToolbar(PyPOLARToolbar):
    """Output-figure toolbar adding Subplots, Customize, and Copy-to-Clipboard."""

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
        ("Subplots", "Configure subplots", "subplots", "configure_subplots"),
        (
            "Customize",
            "Edit axis, curve and image parameters",
            "qt4_editor_options",
            "edit_parameters",
        ),
        ("Copy", "Copy figure to clipboard (200 DPI PNG)", "copy_selected", "copy_figure"),
        ("Save", "Save figure (image, PDF, or .pyfig)", "save", "save_figure"),
    )


class PyPOLARCanvasWidget(QWidget):
    """Composite Qt widget containing a top :class:`PyPOLARToolbar` and :class:`FigureCanvasQTAgg`."""

    def __init__(
        self,
        fig: Any,
        parent: Optional[QWidget] = None,
        tab_title: str = "",
        *,
        hud_position: str = "toolbar",
        include_layout_tools: bool = False,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.canvas = FigureCanvasQTAgg(fig)
        self.canvas.setMinimumSize(0, 0)
        self.canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        toolbar_container = QFrame(self)
        toolbar_container.setObjectName("ToolbarContainer")
        tb_layout = QHBoxLayout(toolbar_container)
        tb_layout.setContentsMargins(0, 0, 0, 0)
        use_bottom_right = hud_position == "bottom-right"
        tb_cls = PyPOLAROutputToolbar if include_layout_tools else PyPOLARToolbar
        self.toolbar = tb_cls(
            self.canvas,
            parent=toolbar_container,
            tab_title=tab_title,
            show_toolbar_coords=False,
            embed_cursor_hud=not use_bottom_right,
        )
        self.toolbar.setMinimumWidth(0)
        tb_layout.addWidget(self.toolbar)

        if use_bottom_right:
            self.cursor_hud = CursorOverlayHUD(self.canvas)
            self.toolbar.set_external_cursor_hud(self.cursor_hud, self.canvas)
            self._canvas_leave_filter = _CanvasLeaveFilter(
                self.toolbar, hud=self.cursor_hud, bottom_right=True, parent=self
            )
        else:
            # Expose the right-aligned toolbar cursor readout capsule and clear on canvas leave
            self.cursor_hud = self.toolbar.cursor_hud
            self._canvas_leave_filter = _CanvasLeaveFilter(self.toolbar, parent=self)
        self.canvas.installEventFilter(self._canvas_leave_filter)

        layout.addWidget(toolbar_container)
        layout.addWidget(self.canvas, stretch=1)
        self.canvas.draw()
