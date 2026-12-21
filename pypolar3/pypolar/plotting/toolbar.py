"""PySide6 Matplotlib canvas and dark-themed navigation toolbar for PyPOLAR."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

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
from pypolar.theme import ORANGE
from pypolar.ui.widgets import load_tinted_icon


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
        self.setObjectName("PyPOLARToolbar")
        self.setIconSize(QSize(20, 20))
        self.setMovable(False)
        self.setFloatable(False)

        # Replace default icons with PyPOLAR orange HiDPI icons where available
        for text, _tip, icon_stem, _cb in self.toolitems:
            action = self._actions.get(text.lower()) or self._actions.get(text)
            icon_path = ICONS_DIR / f"{icon_stem}.png"
            if action is not None and icon_path.exists():
                icon: QIcon = load_tinted_icon(
                    icon_path,
                    color=ORANGE[0],
                    size=22,
                    active_color=ORANGE[1],
                )
                action.setIcon(icon)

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
        """Deactivate active Zoom/Pan mode and sync toolbar button states."""
        if self.mode != _Mode.NONE:
            self.mode = _Mode.NONE
            self._update_buttons_checked()

    def home(self, *args: Any) -> None:
        super().home(*args)
        self.mode = _Mode.NONE
        self._update_buttons_checked()

    def set_message(self, s: str) -> None:
        clean = s.replace("\n", "   ")
        self._coord_label.setText(clean)
        self.cursor_message_changed.emit(clean)

    def _mouse_event_to_message(self, event: MouseEvent) -> str:
        if event.inaxes and event.inaxes.get_navigate():
            try:
                msg = f"(x={int(event.xdata)}, y={int(event.ydata)})"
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
