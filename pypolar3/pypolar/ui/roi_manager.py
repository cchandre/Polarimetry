"""Native PySide6 ``QTableWidget`` ROI Manager dialog."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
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

from pypolar.core.math_utils import (
    convex_hull_roi,
    duplicate_roi,
    fit_ellipse_roi,
    fit_rectangle_roi,
    rotate_roi,
)
from pypolar.io.readers import load_rois_from_file
from pypolar.io.writers import save_rois_imagej, save_rois_pyroi
from pypolar.theme import ORANGE
from pypolar.ui.roi_dialogs import (
    EnlargeROIDialog,
    RotateROIDialog,
    ScaleROIDialog,
    SpecifyROIDialog,
    TranslateROIDialog,
)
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
        self.save_button.clicked.connect(self.save_rois)

        self.export_imagej_button = QPushButton("Export ImageJ", self)
        self.export_imagej_button.setIcon(icons.get("open_in_new", size=18))
        self.export_imagej_button.setToolTip(
            "Export ROIs as an ImageJ / Fiji ROI Set (.zip) or single .roi file"
        )
        self.export_imagej_button.clicked.connect(self.export_imagej_rois)

        self.load_button = QPushButton("Load ROIs", self)
        self.load_button.setIcon(icons.get("download", size=18))
        self.load_button.setToolTip(
            "Load ROIs from a .pyroi file or from an ImageJ ROI file (.zip or .roi)"
        )
        self.load_button.clicked.connect(self.load_rois)

        self.delete_button = QPushButton("Delete Selected", self)
        self.delete_button.setIcon(icons.get("delete", color=ORANGE[0], size=18))
        self.delete_button.setProperty("variant", "danger")
        self.delete_button.setToolTip(
            "Permanently delete ROIs marked in the Delete column"
        )
        self.delete_button.clicked.connect(self.delete_marked_rois)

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
    ) -> None:
        """Bind the manager to a new ROI list and file context."""
        if default_save_file is not None:
            self._default_save_file = default_save_file
        if initial_dir is not None:
            self._initial_dir = initial_dir
        if image_size is not None:
            self._image_size = image_size
        self.set_rois(rois)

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

    def append_roi(self, roi: Dict[str, Any]) -> None:
        """Append a single newly drawn ROI row to the table."""
        self._syncing = True
        try:
            self._append_row(roi)
        finally:
            self._syncing = False

    def clear_rois(self) -> None:
        """Remove all rows from the table."""
        self._syncing = True
        try:
            self.table.setRowCount(0)
        finally:
            self._syncing = False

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

    def _target_rois(self) -> List[Dict[str, Any]]:
        """Return highlighted row(s), or all ``Select``-checked ROIs if none highlighted."""
        if not self._rois:
            return []
        self.sync_to_rois()
        selected_rows = sorted(
            {idx.row() for idx in self.table.selectionModel().selectedRows()}
        )
        if selected_rows:
            return [self._rois[r] for r in selected_rows if 0 <= r < len(self._rois)]
        return [roi for roi in self._rois if roi.get("select", True)]

    def _action_specify(self) -> None:
        indx = self._rois[-1]["indx"] + 1 if self._rois else 1
        ilow_val = (
            self._default_ilow_provider()
            if self._default_ilow_provider is not None
            else "0"
        )
        preview_roi: Dict[str, Any] = {
            "indx": indx,
            "label": (0.0, 0.0),
            "vertices": np.zeros((2, 4), dtype=float),
            "angle": 0.0,
            "shape": "Rectangle",
            "ILow": ilow_val,
            "label 1": "",
            "label 2": "",
            "label 3": "",
            "select": True,
        }

        def _on_preview(
            geom: Optional[Tuple[np.ndarray, Tuple[float, float], float, str]]
        ) -> None:
            if geom is None:
                if preview_roi in self._rois:
                    self._rois.remove(preview_roi)
            else:
                verts, label_pos, angle, shape = geom
                preview_roi["vertices"] = verts
                preview_roi["label"] = label_pos
                preview_roi["angle"] = angle
                preview_roi["shape"] = shape
                if preview_roi not in self._rois:
                    self._rois.append(preview_roi)
            self.rois_changed.emit()

        dlg = SpecifyROIDialog(
            self._image_size[0],
            self._image_size[1],
            on_preview=_on_preview,
            parent=self,
        )
        res = dlg.exec()
        if preview_roi in self._rois:
            self._rois.remove(preview_roi)
        if res != QDialog.DialogCode.Accepted:
            self.rois_changed.emit()
            return
        self._record_undo()
        verts, label_pos, angle = dlg.build_roi_geometry()
        new_roi = {
            "indx": indx,
            "label": label_pos,
            "vertices": verts,
            "angle": angle,
            "shape": "Ellipse" if dlg.oval_check.isChecked() else "Rectangle",
            "ILow": ilow_val,
            "label 1": "",
            "label 2": "",
            "label 3": "",
            "select": True,
        }
        self._rois.append(new_roi)
        self.append_roi(new_roi)
        self.rois_changed.emit()

    def _action_rotate(self) -> None:
        targets = self._target_rois()
        if not targets:
            return
        snap = self._capture_snapshot()
        dlg = RotateROIDialog(
            targets,
            image_size=self._image_size,
            on_preview=self.rois_changed.emit,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._record_undo(snap)

    def _action_translate(self) -> None:
        targets = self._target_rois()
        if not targets:
            return
        snap = self._capture_snapshot()
        dlg = TranslateROIDialog(
            targets, on_preview=self.rois_changed.emit, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._record_undo(snap)

    def _action_scale(self) -> None:
        targets = self._target_rois()
        if not targets:
            return
        snap = self._capture_snapshot()
        dlg = ScaleROIDialog(
            targets, on_preview=self.rois_changed.emit, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._record_undo(snap)

    def _action_enlarge(self) -> None:
        targets = self._target_rois()
        if not targets:
            return
        snap = self._capture_snapshot()
        dlg = EnlargeROIDialog(
            targets, on_preview=self.rois_changed.emit, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._record_undo(snap)

    def _apply_geometry(self, fn: Callable[[Dict[str, Any]], Any]) -> None:
        targets = self._target_rois()
        if not targets:
            return
        self._record_undo()
        for roi in targets:
            fn(roi)
        self.rois_changed.emit()

    def _action_duplicate(self) -> None:
        targets = self._target_rois()
        if not targets:
            return
        self._record_undo()
        next_idx = self._rois[-1]["indx"] + 1 if self._rois else 1
        for roi in targets:
            cloned = duplicate_roi(roi, next_idx)
            self._rois.append(cloned)
            self.append_roi(cloned)
            next_idx += 1
        self.rois_changed.emit()

    def rotate_target_rois(self, delta_deg: float) -> None:
        """Rotate highlighted row(s), or all ``Select``-checked ROIs if none highlighted."""
        if delta_deg == 0.0:
            return
        targets = self._target_rois()
        if not targets:
            return
        self._record_undo()
        for roi in targets:
            rotate_roi(roi, delta_deg)
        self.rois_changed.emit()

    def save_rois(self, file_path: Optional[Path] = None) -> Optional[Path]:
        if not self._rois:
            return None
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
