"""Native PySide6 ``QTableWidget`` ROI Manager dialog."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QEvent, QModelIndex, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pypolar.io.readers import load_rois_from_file
from pypolar.io.writers import save_rois_imagej, save_rois_pyroi
from pypolar.theme import ORANGE
from pypolar.ui.widgets import (
    IconRegistry,
    apply_uniform_icon_spacing,
    install_close_shortcut,
    prompt_action,
)


class ROIManager(QDialog):
    """Tabular ROI inspector supporting inline editing, bulk toggles, save/load, and delete."""

    rois_changed = Signal()
    rois_loaded = Signal(object)

    FIELD_KEYS: Tuple[str, ...] = ("indx", "ILow", "label 1", "label 2", "label 3")
    HEADERS: Tuple[str, ...] = (
        "ROI",
        "ILow",
        "Label 1",
        "Label 2",
        "Label 3",
        "Select",
        "Delete",
    )
    COL_SELECT = 5
    COL_DELETE = 6

    def __init__(
        self,
        rois: List[Dict[str, Any]],
        icons: IconRegistry,
        *,
        default_save_file: Optional[Path] = None,
        initial_dir: Optional[Path] = None,
        image_size: Tuple[int, int] = (256, 256),
        default_ilow_provider: Optional[Callable[[], str]] = None,
        snapshot_provider: Optional[Callable[[], Any]] = None,
        push_undo: Optional[Callable[[Any], None]] = None,
        has_stack: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("PyPOLAR ROI Manager")
        self.resize(740, 380)
        install_close_shortcut(self)

        self._rois: List[Dict[str, Any]] = rois
        self._icons = icons
        self._default_save_file = default_save_file or (Path.home() / "ROIs")
        self._initial_dir = initial_dir or Path.home()
        self._image_size: Tuple[int, int] = image_size
        self._default_ilow_provider = default_ilow_provider
        self._snapshot_provider = snapshot_provider
        self._push_undo = push_undo
        self._has_stack: bool = bool(has_stack)
        self._syncing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Quick bulk-toggle bar
        top_bar = QHBoxLayout()
        self._btn_toggle_select = QPushButton("Toggle Select All", self)
        self._btn_toggle_select.setIcon(icons.get("check_circle", size=18))
        self._btn_toggle_select.setToolTip(
            "Select or unselect all ROIs in the Select column"
        )
        self._btn_toggle_select.clicked.connect(self._toggle_select_all)
        self._btn_mark_delete = QPushButton("Toggle Delete All", self)
        self._btn_mark_delete.setIcon(icons.get("delete_forever", size=18))
        self._btn_mark_delete.setToolTip(
            "Mark or unmark all ROIs in the Delete column"
        )
        self._btn_mark_delete.clicked.connect(self._toggle_delete_all)

        top_bar.addWidget(self._btn_toggle_select)
        top_bar.addStretch(1)
        top_bar.addWidget(self._btn_mark_delete)
        layout.addLayout(top_bar)

        # Native QTableWidget
        self.table = QTableWidget(0, len(self.HEADERS), self)
        self.table.setHorizontalHeaderLabels(list(self.HEADERS))
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for col in range(1, 5):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_SELECT, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_DELETE, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(self.COL_SELECT, 68)
        self.table.setColumnWidth(self.COL_DELETE, 68)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.viewport().installEventFilter(self)
        header.installEventFilter(self)
        layout.addWidget(self.table, stretch=1)

        # Bottom action buttons
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(10)

        self.save_button = QPushButton("Save (.pyroi)", self)
        self.save_button.setIcon(icons.get("save", size=18))
        self.save_button.setToolTip("Save information on ROIs as a .pyroi file")
        self.save_button.clicked.connect(lambda _checked=False: self.save_rois())

        self.export_imagej_button = QPushButton("Export ImageJ", self)
        self.export_imagej_button.setIcon(icons.get("open_in_new", size=18))
        self.export_imagej_button.setToolTip(
            "Export ROIs as an ImageJ / Fiji ROI Set (.zip) or single .roi file"
        )
        self.export_imagej_button.clicked.connect(
            lambda _checked=False: self.export_imagej_rois()
        )

        self.load_button = QPushButton("Load ROIs", self)
        self.load_button.setIcon(icons.get("download", size=18))
        self.load_button.setToolTip(
            "Load ROIs from a .pyroi file or from an ImageJ ROI file (.zip or .roi)"
        )
        self.load_button.clicked.connect(lambda _checked=False: self.load_rois())

        self.delete_button = QPushButton("Delete Selected", self)
        self.delete_button.setIcon(icons.get("delete", color=ORANGE[0], size=18))
        self.delete_button.setProperty("variant", "danger")
        self.delete_button.setToolTip(
            "Permanently delete ROIs marked in the Delete column"
        )
        self.delete_button.clicked.connect(
            lambda _checked=False: self.delete_marked_rois()
        )

        bottom_bar.addWidget(self.save_button)
        bottom_bar.addWidget(self.export_imagej_button)
        bottom_bar.addWidget(self.load_button)
        bottom_bar.addStretch(1)
        bottom_bar.addWidget(self.delete_button)
        layout.addLayout(bottom_bar)
        apply_uniform_icon_spacing(self)

        self.set_rois(rois)

    def _deactivate_active_cell(self) -> None:
        """Commit any open cell editor and clear the active cell selection/focus."""
        fw = QApplication.focusWidget()
        if fw is not None and fw is not self.table and self.table.isAncestorOf(fw):
            fw.clearFocus()
        if self.table.state() == QAbstractItemView.State.EditingState:
            cur_item = self.table.currentItem()
            if cur_item is not None:
                self.table.closePersistentEditor(cur_item)
        self.table.clearSelection()
        self.table.setCurrentIndex(QModelIndex())
        if self.table.hasFocus():
            self.table.clearFocus()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowDeactivate:
            self._deactivate_active_cell()
        return super().event(event)

    def changeEvent(self, event: QEvent) -> None:
        if (
            event.type() == QEvent.Type.ActivationChange
            and not self.isActiveWindow()
        ):
            self._deactivate_active_cell()
        super().changeEvent(event)

    def mousePressEvent(self, event: Any) -> None:
        self._deactivate_active_cell()
        super().mousePressEvent(event)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress:
            if obj is self.table.viewport():
                pos = (
                    event.position().toPoint()
                    if hasattr(event, "position")
                    else event.pos()
                )
                if not self.table.indexAt(pos).isValid():
                    self._deactivate_active_cell()
            elif obj is self.table.horizontalHeader():
                self._deactivate_active_cell()
        return super().eventFilter(obj, event)

    def set_context(
        self,
        rois: List[Dict[str, Any]],
        default_save_file: Optional[Path] = None,
        initial_dir: Optional[Path] = None,
        image_size: Optional[Tuple[int, int]] = None,
        has_stack: Optional[bool] = None,
    ) -> None:
        """Bind the manager to a new ROI list and file context."""
        if default_save_file is not None:
            self._default_save_file = default_save_file
        if initial_dir is not None:
            self._initial_dir = initial_dir
        if image_size is not None:
            self._image_size = image_size
        if has_stack is not None:
            self._has_stack = bool(has_stack)
        self.set_rois(rois)

    def _update_action_buttons(self) -> None:
        """Keep bulk, export, load, and delete buttons synced with table & stack state."""
        has_rois = len(self._rois) > 0 and self.table.rowCount() > 0
        has_delete_marked = any(
            (cb := self._cell_checkbox(r, self.COL_DELETE)) is not None
            and cb.isChecked()
            for r in range(self.table.rowCount())
        )
        self.save_button.setEnabled(has_rois)
        self.export_imagej_button.setEnabled(has_rois)
        self._btn_toggle_select.setEnabled(has_rois)
        self._btn_mark_delete.setEnabled(has_rois)
        self.delete_button.setEnabled(has_delete_marked)
        self.load_button.setEnabled(self._has_stack)
        if self._has_stack:
            self.load_button.setToolTip(
                "Load ROIs from a .pyroi file or from an ImageJ ROI file (.zip or .roi)"
            )
        else:
            self.load_button.setToolTip(
                "Load a TIFF stack first before loading an ROI file"
            )

    def set_rois(self, rois: List[Dict[str, Any]]) -> None:
        """Populate the table from ``rois``."""
        self._rois = rois
        self._syncing = True
        try:
            self.table.setRowCount(0)
            for roi in rois:
                self._append_row(roi)
        finally:
            self._syncing = False
        self._update_action_buttons()

    def append_roi(self, roi: Dict[str, Any]) -> None:
        """Append a single newly drawn ROI row to the table."""
        self._syncing = True
        try:
            self._append_row(roi)
        finally:
            self._syncing = False
        self._update_action_buttons()

    def clear_rois(self) -> None:
        """Remove all rows from the table."""
        self._syncing = True
        try:
            self.table.setRowCount(0)
        finally:
            self._syncing = False
        self._update_action_buttons()

    def _make_checkbox_cell(self, checked: bool, col: int) -> QWidget:
        """Build a centered, app-styled ``QCheckBox`` cell widget for Select / Delete columns."""
        container = QWidget(self.table)
        container.setObjectName("ROISelectCell")
        container.setStyleSheet("QWidget#ROISelectCell { background: transparent; }")
        box_layout = QHBoxLayout(container)
        box_layout.setContentsMargins(0, 0, 0, 0)
        box_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        cb = QCheckBox(container)
        cb.setStyleSheet("QCheckBox { spacing: 0px; background: transparent; }")
        cb.setCursor(Qt.CursorShape.PointingHandCursor)
        cb.setChecked(bool(checked))
        if col == self.COL_SELECT:
            cb.toggled.connect(self._on_select_checkbox_toggled)
        elif col == self.COL_DELETE:
            cb.toggled.connect(self._on_delete_checkbox_toggled)
        box_layout.addWidget(cb)
        container._checkbox = cb  # type: ignore[attr-defined]
        return container

    def _cell_checkbox(self, row: int, col: int) -> Optional[QCheckBox]:
        """Return the ``QCheckBox`` embedded in ``(row, col)``, if present."""
        cell_w = self.table.cellWidget(row, col)
        if cell_w is None:
            return None
        cb = getattr(cell_w, "_checkbox", None)
        return cb if isinstance(cb, QCheckBox) else cell_w.findChild(QCheckBox)

    def _on_select_checkbox_toggled(self, _checked: bool) -> None:
        if self._syncing:
            return
        self.sync_to_rois()
        self.rois_changed.emit()

    def _on_delete_checkbox_toggled(self, _checked: bool) -> None:
        if self._syncing:
            return
        self._update_action_buttons()

    def _append_row(self, roi: Dict[str, Any]) -> None:
        row_idx = self.table.rowCount()
        self.table.insertRow(row_idx)
        for col_idx, key in enumerate(self.FIELD_KEYS):
            item = QTableWidgetItem(str(roi.get(key, "")))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if col_idx == 0:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row_idx, col_idx, item)

        for col, is_checked in (
            (self.COL_SELECT, bool(roi.get("select", True))),
            (self.COL_DELETE, False),
        ):
            placeholder = QTableWidgetItem()
            placeholder.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            )
            self.table.setItem(row_idx, col, placeholder)
            self.table.setCellWidget(
                row_idx, col, self._make_checkbox_cell(is_checked, col)
            )

    def sync_to_rois(self) -> List[Dict[str, Any]]:
        """Write current table cell values back into the underlying ROI dicts."""
        for row_idx, roi in enumerate(self._rois):
            if row_idx >= self.table.rowCount():
                break
            idx_item = self.table.item(row_idx, 0)
            if idx_item is not None:
                try:
                    roi["indx"] = int(idx_item.text())
                except ValueError:
                    pass
            ilow_item = self.table.item(row_idx, 1)
            if ilow_item is not None:
                roi["ILow"] = ilow_item.text()
            for col, key in ((2, "label 1"), (3, "label 2"), (4, "label 3")):
                cell = self.table.item(row_idx, col)
                if cell is not None:
                    roi[key] = cell.text()
            sel_cb = self._cell_checkbox(row_idx, self.COL_SELECT)
            if sel_cb is not None:
                roi["select"] = sel_cb.isChecked()
        return self._rois

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing:
            return
        if item.column() not in (self.COL_SELECT, self.COL_DELETE):
            self.sync_to_rois()
            self.rois_changed.emit()

    def _set_column_checked(self, col: int, checked: bool) -> None:
        if col == self.COL_SELECT and self._rois:
            self._record_undo()
        self._syncing = True
        try:
            for row_idx in range(self.table.rowCount()):
                cb = self._cell_checkbox(row_idx, col)
                if cb is not None:
                    cb.setChecked(checked)
        finally:
            self._syncing = False
        if col == self.COL_SELECT:
            self.sync_to_rois()
            self.rois_changed.emit()
        self._update_action_buttons()

    def _toggle_column_checked(self, col: int) -> None:
        all_checked = (
            self.table.rowCount() > 0
            and all(
                (cb := self._cell_checkbox(r, col)) is not None and cb.isChecked()
                for r in range(self.table.rowCount())
            )
        )
        self._set_column_checked(col, not all_checked)

    def _toggle_select_all(self) -> None:
        self._toggle_column_checked(self.COL_SELECT)

    def _toggle_delete_all(self) -> None:
        self._toggle_column_checked(self.COL_DELETE)

    def _capture_snapshot(self) -> Any:
        if self._snapshot_provider is not None:
            return self._snapshot_provider()
        return None

    def _record_undo(self, snapshot: Any = None) -> None:
        if self._push_undo is not None:
            self._push_undo(snapshot)

    def delete_marked_rois(self) -> None:
        """Delete all ROIs whose Delete checkbox is checked and re-index remaining rows."""
        self.sync_to_rois()
        marked = [
            r
            for r in range(self.table.rowCount())
            if (cb := self._cell_checkbox(r, self.COL_DELETE)) is not None
            and cb.isChecked()
        ]
        if not marked:
            return
        self._record_undo()
        for row_idx in reversed(marked):
            del self._rois[row_idx]
        for new_idx, roi in enumerate(self._rois, start=1):
            roi["indx"] = new_idx
        self.set_rois(self._rois)
        self.rois_changed.emit()

    def save_rois(self, file_path: Optional[Path] = None) -> Optional[Path]:
        if not self._rois:
            return None
        if not isinstance(file_path, (str, Path)):
            file_path = None
        self.sync_to_rois()
        if file_path is None:
            default_path = str(self._default_save_file.with_suffix(".pyroi"))
            selected, _ = QFileDialog.getSaveFileName(
                self,
                "Save PyPOLAR ROIs",
                default_path,
                "PyPOLAR ROI Set (*.pyroi)",
            )
            if not selected:
                return None
            target = Path(selected)
        else:
            target = Path(file_path)
        try:
            save_rois_pyroi(self._rois, target)
        except Exception as exc:
            prompt_action(
                self,
                f"Could not save ROIs to '{target.name}':\n{exc}",
                ("OK",),
                title="Save ROIs Failed",
            )
            return None
        return target.with_suffix(".pyroi")

    def export_imagej_rois(self) -> Optional[Path]:
        if not self._rois:
            return None
        self.sync_to_rois()
        default_suffix = ".roi" if len(self._rois) == 1 else ".zip"
        default_path = str(self._default_save_file.with_suffix(default_suffix))
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export ROIs for ImageJ / Fiji",
            default_path,
            "ImageJ ROI Set (*.zip);;ImageJ Single ROI (*.roi)",
        )
        if not selected:
            return None
        try:
            return save_rois_imagej(self._rois, Path(selected))
        except Exception as exc:
            prompt_action(
                self,
                f"Could not export ImageJ ROIs:\n{exc}",
                ("OK",),
                title="Export ImageJ ROIs Failed",
            )
            return None

    def load_rois(self) -> None:
        if not self._has_stack:
            prompt_action(
                self,
                "Load a TIFF stack first before loading an ROI file.",
                ("OK",),
                title="No Stack Opened",
                pixmap=self._icons.pixmap("roi", color=ORANGE[0], size=32),
            )
            return
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select a PyROI file or an ImageJ ROI file",
            str(self._initial_dir),
            "ROI files (*.pyroi *.zip *.roi);;PyROI files (*.pyroi);;ImageJ ROI files (*.zip *.roi)",
        )
        if not selected:
            return
        try:
            loaded = load_rois_from_file(Path(selected))
        except Exception as exc:
            prompt_action(
                self,
                f"Could not load ROI file:\n{exc}",
                ("OK",),
                title="Load ROIs Failed",
            )
            return
        self._record_undo()
        self._rois.clear()
        self._rois.extend(loaded)
        self.set_rois(self._rois)
        self.rois_loaded.emit(Path(selected))
        self.rois_changed.emit()
