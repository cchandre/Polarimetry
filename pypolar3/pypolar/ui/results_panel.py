"""In-app Summary Statistics table and optional Docked Figures tab widgets."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pypolar.core.analysis import format_summary_tsv
from pypolar.plotting.toolbar import PyPOLARCanvasWidget
from pypolar.ui.platform_integration import format_shortcut
from pypolar.ui.widgets import IconRegistry, IconToolButton, prompt_action


def _is_numeric_cell(val: Any) -> bool:
    if isinstance(val, bool) or val is None:
        return False
    if isinstance(val, (int, float)):
        return True
    text = str(val).strip()
    if not text:
        return False
    try:
        float(text)
        return True
    except ValueError:
        return False


class SummaryTableWidget(QWidget):
    """Live per-ROI / per-stack summary statistics table with one-click clipboard copy."""

    status_message = Signal(str)
    row_selected = Signal(str, str)

    def __init__(
        self,
        icons: IconRegistry,
        *,
        initial_dir_provider: Optional[Callable[[], Path]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._icons = icons
        self._initial_dir_provider = initial_dir_provider
        self._headers: List[str] = []
        self._rows: List[List[Any]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        self._summary_label = QLabel(
            "Run Analysis to populate per-ROI / per-stack statistics.", self
        )
        self._summary_label.setObjectName("MutedLabel")
        top.addWidget(self._summary_label, stretch=1)

        self.copy_all_btn = QPushButton("Copy Table", self)
        self.copy_all_btn.setIcon(icons.get("copy_table", size=18))
        self.copy_all_btn.setToolTip(
            "Copy all summary rows as tab-separated text (paste directly into Excel / Sheets)"
        )
        self.copy_all_btn.clicked.connect(self.copy_all_to_clipboard)
        top.addWidget(self.copy_all_btn)

        self.copy_sel_btn = QPushButton("Copy Selected", self)
        self.copy_sel_btn.setIcon(icons.get("copy_selected", size=18))
        self.copy_sel_btn.setToolTip("Copy only highlighted table rows to clipboard")
        self.copy_sel_btn.clicked.connect(self.copy_selected_to_clipboard)
        top.addWidget(self.copy_sel_btn)

        self.export_csv_btn = QPushButton("Export CSV...", self)
        self.export_csv_btn.setIcon(icons.get("save", size=18))
        self.export_csv_btn.setToolTip("Save the displayed summary statistics table to a .csv file")
        self.export_csv_btn.clicked.connect(self.export_csv)
        top.addWidget(self.export_csv_btn)

        self.clear_btn = QPushButton("Clear", self)
        self.clear_btn.setIcon(icons.get("delete", size=18))
        self.clear_btn.setToolTip("Clear all summary rows")
        self.clear_btn.clicked.connect(self.clear_results)
        top.addWidget(self.clear_btn)
        layout.addLayout(top)

        self.table = QTableWidget(0, 0, self)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.itemSelectionChanged.connect(self._on_selection_changed)

        # Welcoming empty state shown until analysis produces summary rows
        self._empty_state = QFrame(self)
        self._empty_state.setObjectName("EmptyStateBox")
        empty_layout = QVBoxLayout(self._empty_state)
        empty_layout.setContentsMargins(32, 32, 32, 32)
        empty_layout.setSpacing(8)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_icon = QLabel(self._empty_state)
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon.setPixmap(icons.pixmap("query_stats", size=44))
        empty_icon.setStyleSheet("background: transparent;")
        empty_layout.addWidget(empty_icon)

        empty_title = QLabel("No analysis results yet", self._empty_state)
        empty_title.setObjectName("EmptyStateTitle")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_title)

        shortcut = format_shortcut("Ctrl+R")
        empty_hint = QLabel(
            f"Load a TIFF file or folder and press Run Analysis ({shortcut}) "
            "to inspect per-ROI statistics.",
            self._empty_state,
        )
        empty_hint.setObjectName("EmptyStateHint")
        empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_hint.setWordWrap(True)
        empty_layout.addWidget(empty_hint)

        self._content_stack = QStackedWidget(self)
        self._content_stack.addWidget(self._empty_state)
        self._content_stack.addWidget(self.table)
        self._content_stack.setCurrentWidget(self._empty_state)
        layout.addWidget(self._content_stack, stretch=1)

    def clear_results(self) -> None:
        self._headers = []
        self._rows = []
        self.table.clear()
        self.table.setRowCount(0)
        self.table.setColumnCount(0)
        self._content_stack.setCurrentWidget(self._empty_state)
        self._summary_label.setText(
            "Run Analysis to populate per-ROI / per-stack statistics."
        )
        self.row_selected.emit("", "")

    def _on_selection_changed(self) -> None:
        sel_rows = sorted(
            {idx.row() for idx in self.table.selectionModel().selectedRows()}
        )
        if not sel_rows or not self._headers:
            self.row_selected.emit("", "")
            return
        row = sel_rows[0]
        name_col = next(
            (i for i, h in enumerate(self._headers) if h.strip().lower() in ("name", "file")),
            0,
        )
        roi_col = next(
            (i for i, h in enumerate(self._headers) if h.strip().lower() == "roi"),
            1 if len(self._headers) > 1 else -1,
        )
        name_item = self.table.item(row, name_col) if 0 <= name_col < self.table.columnCount() else None
        roi_item = self.table.item(row, roi_col) if 0 <= roi_col < self.table.columnCount() else None
        self.row_selected.emit(
            name_item.text().strip() if name_item is not None else "",
            roi_item.text().strip() if roi_item is not None else "",
        )

    def append_results(
        self, headers: Sequence[str], rows: Sequence[Sequence[Any]]
    ) -> None:
        """Append ``rows`` (resetting columns if the method/header schema changed)."""
        hdr_list = list(headers)
        if self._headers != hdr_list:
            self._headers = hdr_list
            self._rows = []
            self.table.clear()
            self.table.setRowCount(0)
            self.table.setColumnCount(len(hdr_list))
            self.table.setHorizontalHeaderLabels(hdr_list)

        for row in rows:
            row_vals = list(row)
            self._rows.append(row_vals)
            r_idx = self.table.rowCount()
            self.table.insertRow(r_idx)
            for c_idx, val in enumerate(row_vals):
                text = "" if val is None else str(val)
                item = QTableWidgetItem(text)
                align = (
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    if _is_numeric_cell(val)
                    else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
                item.setTextAlignment(align)
                self.table.setItem(r_idx, c_idx, item)

        self.table.resizeColumnsToContents()
        if self._rows:
            self._content_stack.setCurrentWidget(self.table)
        self._summary_label.setText(
            f"{len(self._rows)} result row(s) across {len(self._headers)} columns"
        )

    def copy_all_to_clipboard(self) -> None:
        if not self._rows:
            return
        text = format_summary_tsv(self._headers, self._rows)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)
            self.status_message.emit(
                f"Copied {len(self._rows)} summary row(s) to clipboard"
            )

    def copy_selected_to_clipboard(self) -> None:
        if not self._rows:
            return
        sel_rows = sorted(
            {idx.row() for idx in self.table.selectionModel().selectedRows()}
        )
        if not sel_rows:
            self.copy_all_to_clipboard()
            return
        subset = []
        for r in sel_rows:
            row_vals = []
            for c in range(self.table.columnCount()):
                item = self.table.item(r, c)
                row_vals.append(item.text() if item is not None else "")
            subset.append(row_vals)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(format_summary_tsv(self._headers, subset))
            self.status_message.emit(
                f"Copied {len(subset)} selected summary row(s) to clipboard"
            )

    def export_csv(self) -> None:
        if not self._rows:
            return
        start_dir = (
            str(self._initial_dir_provider())
            if self._initial_dir_provider is not None
            else str(Path.home())
        )
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Summary Statistics CSV",
            str(Path(start_dir) / "PyPOLAR_Summary.csv"),
            "CSV files (*.csv)",
        )
        if not selected:
            return
        out = Path(selected)
        if out.suffix.lower() != ".csv":
            out = out.with_suffix(".csv")
        try:
            with out.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow(self._headers)
                writer.writerows(self._rows)
            self.status_message.emit(f"Exported summary table to {out.name}")
        except OSError as exc:
            prompt_action(
                self,
                f"Could not save summary statistics to {out}:\n{exc}",
                ("OK",),
                title="Export CSV Failed",
                pixmap=self._icons.pixmap("blur_circular", size=32),
            )


class _DockedWheelScrollFilter(QObject):
    """Forward wheel/trackpad scroll events from docked figure canvases to the Figures scroll area."""

    def __init__(
        self, scroll_area: QScrollArea, parent: Optional[QObject] = None
    ) -> None:
        super().__init__(parent)
        self._scroll = scroll_area

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:
            pdelta = event.pixelDelta()  # type: ignore[attr-defined]
            adelta = event.angleDelta()  # type: ignore[attr-defined]
            if pdelta.y() != 0 or adelta.y() != 0:
                QApplication.sendEvent(self._scroll.verticalScrollBar(), event)
            if pdelta.x() != 0 or adelta.x() != 0:
                QApplication.sendEvent(self._scroll.horizontalScrollBar(), event)
            return True
        return False


class UndockedFigureWindow(QMainWindow):
    """Standalone window hosting a Matplotlib figure undocked from :class:`DockedFiguresWidget`."""

    closed = Signal(object)
    redock_requested = Signal(object)

    def __init__(
        self,
        fig: Any,
        canvas_widget: PyPOLARCanvasWidget,
        title: str,
        *,
        icons: Optional[IconRegistry] = None,
        on_redock: Optional[Callable[["UndockedFigureWindow"], Any]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.figure = fig
        self.canvas_widget = canvas_widget
        self.title = title
        self._on_redock = on_redock
        self._redocking: bool = False
        self.was_redocked: bool = False
        self._redock_action: Any = None
        self.redock_btn: Optional[QPushButton] = None

        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        canvas_widget.setParent(self)
        self.setCentralWidget(canvas_widget)

        toolbar = getattr(canvas_widget, "toolbar", None)
        if toolbar is not None:
            btn = QPushButton("Redock", toolbar)
            btn.setObjectName("UndockedRedockButton")
            if icons is not None:
                btn.setIcon(icons.get("dock_in", size=16))
                btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip("Redock this figure back into the Figures tab")
            btn.setStyleSheet(
                "QPushButton#UndockedRedockButton {"
                " padding: 3px 10px; min-height: 20px; max-height: 20px;"
                " font-size: 12px; }"
            )
            btn.clicked.connect(self.redock)
            self.redock_btn = btn
            self._redock_action = toolbar.addWidget(btn)

        self.resize(720, 620)
        fig._undocked_window = self  # type: ignore[attr-defined]
        canvas_widget.canvas.draw_idle()

    def _cleanup_redock_button(self) -> None:
        toolbar = getattr(self.canvas_widget, "toolbar", None)
        if toolbar is not None and self._redock_action is not None:
            try:
                toolbar.removeAction(self._redock_action)
            except RuntimeError:
                pass
            self._redock_action = None
        if self.redock_btn is not None:
            try:
                self.redock_btn.setParent(None)
                self.redock_btn.deleteLater()
            except RuntimeError:
                pass
            self.redock_btn = None

    def redock(self) -> None:
        """Return this figure and its live canvas widget back to the Figures tab."""
        if self._redocking:
            return
        self._redocking = True
        self.was_redocked = True
        self._cleanup_redock_button()
        detached = self.takeCentralWidget()
        if detached is not None:
            detached.setParent(None)
        try:
            self.figure._undocked_window = None  # type: ignore[attr-defined]
        except Exception:
            pass
        if self._on_redock is not None:
            self._on_redock(self)
        self.redock_requested.emit(self)
        self.close()

    def closeEvent(self, event: Any) -> None:
        self._cleanup_redock_button()
        try:
            self.figure._undocked_window = None  # type: ignore[attr-defined]
        except Exception:
            pass
        self.closed.emit(self)
        super().closeEvent(event)


class DockedFiguresWidget(QWidget):
    """Scrollable multi-column container hosting docked Matplotlib output figures."""

    def __init__(
        self,
        icons: IconRegistry,
        *,
        on_figure_removed: Optional[Callable[[Any], None]] = None,
        on_figure_undocked: Optional[
            Callable[[Any, PyPOLARCanvasWidget, str], Any]
        ] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._icons = icons
        self._on_figure_removed = on_figure_removed
        self._on_figure_undocked = on_figure_undocked
        self._cards: List[QFrame] = []
        self._figures: List[Any] = []
        self._card_canvases: Dict[int, PyPOLARCanvasWidget] = {}
        self._card_titles: Dict[int, str] = {}
        self._standalone_windows: List[UndockedFigureWindow] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._count_label = QLabel(
            "Enable 'Dock figures in Figures tab' (Options) and run analysis to view figures here.",
            self,
        )
        self._count_label.setObjectName("MutedLabel")
        bar.addWidget(self._count_label, stretch=1)

        bar.addWidget(QLabel("Columns:", self))
        self._cols_combo = QComboBox(self)
        self._cols_combo.addItems(["1", "2", "3"])
        self._cols_combo.setCurrentText("2")
        self._cols_combo.setFixedWidth(60)
        self._cols_combo.currentTextChanged.connect(lambda _t: self._relayout())
        bar.addWidget(self._cols_combo)

        clear_btn = QPushButton("Clear Figures", self)
        clear_btn.setIcon(icons.get("close", size=18))
        clear_btn.clicked.connect(self.clear_figures)
        bar.addWidget(clear_btn)
        outer.addLayout(bar)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._wheel_scroll_filter = _DockedWheelScrollFilter(self._scroll, parent=self)
        self._container = QWidget(self._scroll)
        self._grid = QGridLayout(self._container)
        self._grid.setContentsMargins(4, 4, 4, 4)
        self._grid.setSpacing(12)
        self._scroll.setWidget(self._container)
        outer.addWidget(self._scroll, stretch=1)

    @property
    def figures(self) -> List[Any]:
        return list(self._figures)

    def add_figure(
        self,
        fig: Any,
        title: str,
        *,
        canvas_widget: Optional[PyPOLARCanvasWidget] = None,
    ) -> PyPOLARCanvasWidget:
        """Embed a Matplotlib ``Figure`` (or reuse an existing live canvas widget) in a card."""
        card = QFrame(self._container)
        card.setObjectName("Card")
        card.setMinimumHeight(360)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(6, 6, 6, 6)
        card_layout.setSpacing(4)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(6, 2, 2, 2)
        hdr.setSpacing(4)
        lbl = QLabel(title, card)
        lbl.setStyleSheet("font-weight: 700; border: none; background: transparent;")
        hdr.addWidget(lbl, stretch=1)

        undock_btn = IconToolButton(
            self._icons.get("open_in_new", size=16),
            tooltip="Undock figure into a separate window",
            parent=card,
            variant="ghost-icon",
            size=26,
        )
        undock_btn.setObjectName("DockedUndockButton")
        undock_btn.setIconSize(QSize(15, 15))
        undock_btn.clicked.connect(
            lambda _c=False, c=card, f=fig: self._undock_card(c, f)
        )
        hdr.addWidget(undock_btn)

        close_btn = IconToolButton(
            self._icons.get("close", size=16),
            tooltip="Close this docked figure",
            parent=card,
            variant="ghost-icon",
            size=26,
        )
        close_btn.setObjectName("DockedCloseButton")
        close_btn.setIconSize(QSize(14, 14))
        close_btn.clicked.connect(
            lambda _c=False, c=card, f=fig: self._remove_card(c, f)
        )
        hdr.addWidget(close_btn)
        card_layout.addLayout(hdr)

        if canvas_widget is None:
            canvas_widget = PyPOLARCanvasWidget(
                fig, parent=card, tab_title=title, hud_position="bottom-right"
            )
        else:
            canvas_widget.setParent(card)
            canvas_widget.show()
            canvas_widget.canvas.draw_idle()
        canvas_widget.canvas.installEventFilter(self._wheel_scroll_filter)
        card_layout.addWidget(canvas_widget, stretch=1)

        fig.docked_title = title  # type: ignore[attr-defined]
        self._cards.append(card)
        self._figures.append(fig)
        self._card_canvases[id(card)] = canvas_widget
        self._card_titles[id(card)] = title
        self._relayout()
        return canvas_widget

    def undock_figure(self, fig: Any) -> Optional[Any]:
        """Pop the docked figure ``fig`` out into a standalone window."""
        if fig in self._figures:
            idx = self._figures.index(fig)
            if 0 <= idx < len(self._cards):
                return self._undock_card(self._cards[idx], fig)
        return None

    def _undock_card(self, card: QFrame, fig: Any) -> Optional[Any]:
        canvas_widget = self._card_canvases.pop(id(card), None)
        title = self._card_titles.pop(id(card), getattr(fig, "docked_title", "Figure"))
        if card in self._cards:
            self._cards.remove(card)
        if fig in self._figures:
            self._figures.remove(fig)

        if canvas_widget is not None:
            canvas_widget.canvas.removeEventFilter(self._wheel_scroll_filter)
            layout = card.layout()
            if layout is not None:
                layout.removeWidget(canvas_widget)
            canvas_widget.setParent(None)

        card.setParent(None)
        card.deleteLater()
        self._relayout()

        if canvas_widget is None:
            return None
        if self._on_figure_undocked is not None:
            return self._on_figure_undocked(fig, canvas_widget, title)

        win = UndockedFigureWindow(
            fig,
            canvas_widget,
            title,
            icons=self._icons,
            on_redock=self._on_standalone_redock,
        )
        win.closed.connect(
            lambda w: self._standalone_windows.remove(w)
            if w in self._standalone_windows
            else None
        )
        self._standalone_windows.append(win)
        win.show()
        win.raise_()
        win.activateWindow()
        return win

    def _on_standalone_redock(self, win: UndockedFigureWindow) -> None:
        if win in self._standalone_windows:
            self._standalone_windows.remove(win)
        self.add_figure(win.figure, win.title, canvas_widget=win.canvas_widget)

    def remove_figure(self, fig: Any) -> None:
        """Remove a docked figure card matching ``fig`` if present."""
        if fig in self._figures:
            idx = self._figures.index(fig)
            if 0 <= idx < len(self._cards):
                self._remove_card(self._cards[idx], fig)

    def _remove_card(self, card: QFrame, fig: Any) -> None:
        self._card_canvases.pop(id(card), None)
        self._card_titles.pop(id(card), None)
        if card in self._cards:
            self._cards.remove(card)
        if fig in self._figures:
            self._figures.remove(fig)
        if self._on_figure_removed is not None:
            self._on_figure_removed(fig)
        card.setParent(None)
        card.deleteLater()
        self._relayout()

    def clear_figures(self) -> None:
        for fig in list(self._figures):
            if self._on_figure_removed is not None:
                self._on_figure_removed(fig)
        for win in list(self._standalone_windows):
            try:
                if self._on_figure_removed is not None:
                    self._on_figure_removed(win.figure)
                win.close()
            except RuntimeError:
                pass
        self._standalone_windows.clear()
        for card in list(self._cards):
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()
        self._figures.clear()
        self._card_canvases.clear()
        self._card_titles.clear()
        self._relayout()

    def _relayout(self) -> None:
        while self._grid.count():
            self._grid.takeAt(0)
        ncols = max(1, int(self._cols_combo.currentText()))
        for idx, card in enumerate(self._cards):
            r, c = divmod(idx, ncols)
            self._grid.addWidget(card, r, c)
        for c in range(ncols):
            self._grid.setColumnStretch(c, 1)
        for c in range(ncols, max(self._grid.columnCount(), 3)):
            self._grid.setColumnStretch(c, 0)
        if self._cards:
            self._count_label.setText(f"{len(self._cards)} docked figure(s)")
        else:
            self._count_label.setText(
                "No docked figures — enable 'Dock figures in Figures tab' (Options) and run analysis."
            )
