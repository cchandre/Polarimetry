"""Edge Detection tab, undocking, and contour computation mixin for :class:`Polarimetry`."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSpinBox,
    QWidget,
)

from pypolar.core.analysis import smooth_contours
from pypolar.theme import ORANGE, get_palette
from pypolar.ui.widgets import (
    CardFrame,
    IconToolButton,
    install_close_shortcut,
    prompt_action,
)


class EdgeDetectionMixin:
    """Mixin managing Canny/mask edge detection controls and undocked window state."""

    def edge_button_callback(self) -> None:
        if not hasattr(self, "stack"):
            self.edge_button.setChecked(False)
            return
        if hasattr(self, "edge_contours"):
            self._remove_edge_detection()
            return

        blue_accent = get_palette(self.theme_mode).blue[0]
        choice = prompt_action(
            self,  # type: ignore[arg-type]
            message="Select the source image for edge detection:",
            button_labels=("Download Mask", "Compute from Threshold", "Cancel"),
            title="Edge Detection",
            pixmap=self.icons.pixmap("multiline_chart", color=blue_accent, size=34),
            primary_label="",
            button_icons={
                "Download Mask": self.icons.get("mask", color=blue_accent, size=18),
                "Compute from Threshold": self.icons.get(
                    "threshold", color=blue_accent, size=18
                ),
                "Cancel": self.icons.get("close", color=blue_accent, size=18),
            },
        )
        if choice == "Download Mask":
            selected, _ = QFileDialog.getOpenFileName(
                self,  # type: ignore[arg-type]
                "Select a Mask File",
                str(self.initial_dir()),
                "PNG files (*.png)",
            )
            if not selected:
                self.edge_button.setChecked(False)
                return
            try:
                raw_bytes = np.fromfile(selected, dtype=np.uint8)
                mask_img = (
                    cv2.imdecode(raw_bytes, cv2.IMREAD_GRAYSCALE)
                    if raw_bytes.size > 0
                    else None
                )
            except OSError:
                mask_img = None
            if mask_img is None:
                self.edge_button.setChecked(False)
                prompt_action(
                    self,  # type: ignore[arg-type]
                    f"Could not read mask image '{Path(selected).name}'.",
                    ("OK",),
                    title="Invalid Mask File",
                    pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
                )
                return
            self.edge_method = "download"
            self.edge_mask = mask_img
            self._insert_edge_detection_tab()
            self.compute_edges()
            self.edge_button.setChecked(True)
        elif choice == "Compute from Threshold":
            self.edge_method = "compute"
            self._insert_edge_detection_tab()
            self.compute_edges()
            self.edge_button.setChecked(True)
        else:
            self.edge_button.setChecked(False)

    def _update_tab_bar_accent(self, index: Optional[int] = None) -> None:
        """Render the Edge Detection tab in blue when selected and other tabs in orange."""
        if not hasattr(self, "tabs"):
            return
        idx = self.tabs.currentIndex() if index is None else index
        is_edge = (
            self._edge_tab_widget is not None
            and 0 <= idx < self.tabs.count()
            and self.tabs.widget(idx) is self._edge_tab_widget
        )
        tab_bar = self.tabs.tabBar()
        target = "blue" if is_edge else "orange"
        if tab_bar.property("accent") != target:
            tab_bar.setProperty("accent", target)
            tab_bar.style().unpolish(tab_bar)
            tab_bar.style().polish(tab_bar)
            tab_bar.update()

    def _remove_edge_detection(self, *, from_window_close: bool = False) -> None:
        spin_attrs = (
            "canny_low_spin",
            "canny_high_spin",
            "canny_len_spin",
            "canny_smooth_spin",
            "layer_dist_spin",
            "layer_width_spin",
        )
        for attr in spin_attrs:
            sp = getattr(self, attr, None)
            if sp is not None:
                try:
                    sp.blockSignals(True)
                except RuntimeError:
                    pass

        edge_widget = self._edge_tab_widget
        self._edge_tab_widget = None
        if self._edge_undocked_window is not None:
            win = self._edge_undocked_window
            self._edge_undocked_window = None
            win._redocking = True  # type: ignore[attr-defined]
            win.takeCentralWidget()
            if not from_window_close:
                win.close()
            win.deleteLater()
        if edge_widget is not None:
            idx = self.tabs.indexOf(edge_widget)
            if idx >= 0:
                self.tabs.removeTab(idx)
            edge_widget.setParent(None)
            edge_widget.deleteLater()

        for attr in (
            "edge_contours",
            "edge_method",
            "edge_mask",
            *spin_attrs,
        ):
            if hasattr(self, attr):
                delattr(self, attr)
        self._edge_dock_btn = None
        self._edge_close_btn = None
        self.edge_button.setChecked(False)
        self._update_tab_bar_accent()
        self.ontab_thrsh()

    def _update_edge_dock_button(self) -> None:
        """Refresh the Edge Detection undock/redock icon and tooltip for current dock state & theme."""
        if self._edge_dock_btn is None:
            return
        blue_accent = get_palette(self.theme_mode).blue[0]
        if self._edge_undocked_window is not None:
            self._edge_dock_btn.setIcon(
                self.icons.get("dock_in", color=blue_accent, size=16)
            )
            self._edge_dock_btn.setToolTip("Redock Edge Detection into a tab")
        else:
            self._edge_dock_btn.setIcon(
                self.icons.get("open_in_new", color=blue_accent, size=16)
            )
            self._edge_dock_btn.setToolTip(
                "Undock Edge Detection into a separate window"
            )

    def toggle_edge_detection_dock(self) -> None:
        """Undock Edge Detection into a window when docked, or redock it as a tab."""
        if self._edge_undocked_window is not None:
            self.redock_edge_detection()
        else:
            self.undock_edge_detection()

    def undock_edge_detection(self) -> Optional[QMainWindow]:
        """Detach the Edge Detection tab into a standalone floating window."""
        if self._edge_tab_widget is None:
            return None
        if self._edge_undocked_window is not None:
            self._edge_undocked_window.raise_()
            self._edge_undocked_window.activateWindow()
            return self._edge_undocked_window

        was_current = self.tabs.currentWidget() is self._edge_tab_widget
        idx = self.tabs.indexOf(self._edge_tab_widget)
        if idx >= 0:
            self.tabs.removeTab(idx)
        if was_current and self.tabs.count() > 1:
            self.tabs.setCurrentIndex(1)

        owner = self

        class _UndockedEdgeDetectionWindow(QMainWindow):
            def __init__(
                self, widget: QWidget, parent: Optional[QWidget] = None
            ) -> None:
                super().__init__(parent)
                self._redocking: bool = False
                self.setWindowTitle("Edge Detection — PyPOLAR")
                self.setMinimumSize(360, 240)
                self.resize(660, 305)
                self.setCentralWidget(widget)
                widget.show()
                install_close_shortcut(self)

            def closeEvent(self, event: Any) -> None:
                if not self._redocking and owner._edge_undocked_window is self:
                    owner._remove_edge_detection(from_window_close=True)
                super().closeEvent(event)

        win = _UndockedEdgeDetectionWindow(
            self._edge_tab_widget, parent=self  # type: ignore[arg-type]
        )
        self._edge_undocked_window = win
        self._update_edge_dock_button()
        self._update_tab_bar_accent()
        win.show()
        win.raise_()
        win.activateWindow()
        return win

    def redock_edge_detection(self) -> bool:
        """Return an undocked Edge Detection window back into the main tab bar."""
        if self._edge_undocked_window is None or self._edge_tab_widget is None:
            return False
        win = self._edge_undocked_window
        self._edge_undocked_window = None
        win._redocking = True  # type: ignore[attr-defined]
        widget = win.takeCentralWidget() or self._edge_tab_widget
        win.close()
        win.deleteLater()

        insert_pos = max(0, self.tabs.count() - 1)
        self.tabs.insertTab(insert_pos, widget, "Edge Detection")
        self.tabs.setCurrentIndex(insert_pos)
        widget.show()
        self._update_edge_dock_button()
        self._update_tab_bar_accent()
        return True

    def _insert_edge_detection_tab(self) -> None:
        if self._edge_tab_widget is not None:
            if self._edge_undocked_window is not None:
                self._edge_undocked_window.raise_()
                self._edge_undocked_window.activateWindow()
            return
        scroll, grid = self._build_scrollable_grid_tab()
        scroll.setObjectName("EdgeDetectionTab")
        container = scroll.widget()
        blue_accent = get_palette(self.theme_mode).blue[0]

        edge_card = CardFrame(
            "Canny Edge Detection", parent=container, accent_variant="blue"
        )
        edge_form = QFormLayout()
        edge_form.setSpacing(10)
        edge_form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        edge_tooltips = (
            "Set the high threshold first to establish your anchors: adjust it until the main structures you care about appear without background noise cluttering the image.",
            "Set the low threshold second to close the gaps: lower it to reconnect broken segments of those existing contours, stopping just before edges start bleeding into nearby noise.",
            "Minimum length for a contour",
            "Number of neighboring contour pixels used for local smoothing",
        )
        self.canny_high_spin = QSpinBox(edge_card)
        self.canny_high_spin.setRange(1, 255)
        self.canny_high_spin.setValue(100)
        self.canny_high_spin.setToolTip(edge_tooltips[0])

        self.canny_low_spin = QSpinBox(edge_card)
        self.canny_low_spin.setRange(0, 99)
        self.canny_low_spin.setValue(60)
        self.canny_low_spin.setToolTip(edge_tooltips[1])

        def _on_canny_high_changed(hi_val: int) -> None:
            if (
                self._edge_tab_widget is None
                or not hasattr(self, "canny_high_spin")
                or not hasattr(self, "canny_low_spin")
            ):
                return
            hi_clamped = max(1, min(255, int(hi_val)))
            if hi_clamped != hi_val:
                self.canny_high_spin.blockSignals(True)
                self.canny_high_spin.setValue(hi_clamped)
                self.canny_high_spin.blockSignals(False)
            max_low = hi_clamped - 1
            self.canny_low_spin.blockSignals(True)
            self.canny_low_spin.setMaximum(max_low)
            if self.canny_low_spin.value() > max_low:
                self.canny_low_spin.setValue(max_low)
            self.canny_low_spin.blockSignals(False)
            self.compute_edges()

        def _on_canny_low_changed(lo_val: int) -> None:
            if (
                self._edge_tab_widget is None
                or not hasattr(self, "canny_high_spin")
                or not hasattr(self, "canny_low_spin")
            ):
                return
            max_low = max(0, self.canny_high_spin.value() - 1)
            if lo_val > max_low:
                self.canny_low_spin.blockSignals(True)
                self.canny_low_spin.setValue(max_low)
                self.canny_low_spin.blockSignals(False)
            self.compute_edges()

        self.canny_high_spin.valueChanged.connect(_on_canny_high_changed)
        self.canny_low_spin.valueChanged.connect(_on_canny_low_changed)

        self.canny_len_spin = QSpinBox(edge_card)
        self.canny_len_spin.setRange(5, 10000)
        self.canny_len_spin.setValue(100)
        self.canny_len_spin.setToolTip(edge_tooltips[2])
        self.canny_len_spin.valueChanged.connect(self.compute_edges)

        self.canny_smooth_spin = QSpinBox(edge_card)
        self.canny_smooth_spin.setRange(5, 500)
        self.canny_smooth_spin.setValue(20)
        self.canny_smooth_spin.setToolTip(edge_tooltips[3])
        self.canny_smooth_spin.valueChanged.connect(self.compute_edges)

        edge_top_bar = QWidget(container)
        edge_top_bar.setObjectName("EdgeDetectionActionBar")
        edge_top_bar.setStyleSheet(
            "QWidget#EdgeDetectionActionBar { background: transparent; }"
        )
        edge_bar_layout = QHBoxLayout(edge_top_bar)
        edge_bar_layout.setContentsMargins(0, 0, 0, 0)
        edge_bar_layout.setSpacing(6)
        edge_bar_layout.addStretch(1)

        dock_edge_btn = IconToolButton(
            self.icons.get("open_in_new", color=blue_accent, size=16),
            tooltip="Undock Edge Detection into a separate window",
            parent=edge_top_bar,
            variant="ghost-icon",
            size=26,
        )
        dock_edge_btn.setIconSize(QSize(14, 14))
        dock_edge_btn.clicked.connect(self.toggle_edge_detection_dock)
        self._edge_dock_btn = dock_edge_btn
        edge_bar_layout.addWidget(dock_edge_btn)

        close_edge_btn = IconToolButton(
            self.icons.get("close", color=blue_accent, size=16),
            tooltip="Deactivate edge detection and close",
            parent=edge_top_bar,
            variant="ghost-icon",
            size=26,
        )
        close_edge_btn.setIconSize(QSize(14, 14))
        close_edge_btn.clicked.connect(self._remove_edge_detection)
        self._edge_close_btn = close_edge_btn
        edge_bar_layout.addWidget(close_edge_btn)
        grid.addWidget(edge_top_bar, 0, 0, 1, 2)

        layer_card = CardFrame(
            "Analysis Layer",
            parent=container,
            accent_variant="blue",
        )

        edge_labels = (
            QLabel("High threshold:", edge_card),
            QLabel("Low threshold:", edge_card),
            QLabel("Minimum length (px):", edge_card),
            QLabel("Smoothing window (px):", edge_card),
        )
        for lbl, tip in zip(edge_labels, edge_tooltips):
            lbl.setToolTip(tip)
        layer_labels = (
            QLabel("Distance from contour (px):", layer_card),
            QLabel("Layer width (px):", layer_card),
        )
        all_labels = edge_labels + layer_labels
        shared_label_w = max(lbl.sizeHint().width() for lbl in all_labels) + 8
        for lbl in all_labels:
            lbl.setMinimumWidth(shared_label_w)

        edge_form.addRow(edge_labels[0], self.canny_high_spin)
        edge_form.addRow(edge_labels[1], self.canny_low_spin)
        edge_form.addRow(edge_labels[2], self.canny_len_spin)
        edge_form.addRow(edge_labels[3], self.canny_smooth_spin)
        edge_card.body_layout.addLayout(edge_form)
        edge_card.body_layout.addStretch(1)
        grid.addWidget(edge_card, 1, 0)

        layer_form = QFormLayout()
        layer_form.setSpacing(10)
        layer_form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.layer_dist_spin = QSpinBox(layer_card)
        self.layer_dist_spin.setRange(0, 500)
        self.layer_dist_spin.setValue(0)
        self.layer_width_spin = QSpinBox(layer_card)
        self.layer_width_spin.setRange(1, 500)
        self.layer_width_spin.setValue(10)
        layer_form.addRow(layer_labels[0], self.layer_dist_spin)
        layer_form.addRow(layer_labels[1], self.layer_width_spin)
        layer_card.body_layout.addLayout(layer_form)
        layer_card.body_layout.addStretch(1)
        grid.addWidget(layer_card, 1, 1)
        grid.setRowStretch(2, 1)

        self._edge_tab_widget = scroll
        insert_pos = max(0, self.tabs.count() - 1)
        self.tabs.insertTab(insert_pos, scroll, "Edge Detection")
        self._update_tab_bar_accent()

    def compute_edges(self, *_args: Any) -> None:
        if (
            not hasattr(self, "stack")
            or not hasattr(self, "edge_method")
            or self._edge_tab_widget is None
        ):
            return
        min_len = int(self.canny_len_spin.value())
        win_len = int(self.canny_smooth_spin.value())
        if self.edge_method == "compute":
            field = self.stack.intensity.copy()
            field[field <= self._current_ilow_float()] = 0
            peak = float(np.amax(field))
            field_u8 = (
                (field / peak * 255).astype(np.uint8)
                if peak > 0
                else np.zeros_like(field, dtype=np.uint8)
            )
            blurred = cv2.GaussianBlur(field_u8, (5, 5), 0)
            edges = cv2.Canny(
                image=blurred,
                threshold1=float(self.canny_low_spin.value()),
                threshold2=float(self.canny_high_spin.value()),
            )
            raw_contours, _ = cv2.findContours(
                edges, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE
            )
            self.edge_contours = smooth_contours(raw_contours, min_len, win_len)
            self.ontab_thrsh()
        elif (
            self.edge_method == "download"
            and getattr(self, "edge_mask", None) is not None
        ):
            raw_contours, _ = cv2.findContours(
                self.edge_mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE
            )
            self.edge_contours = smooth_contours(raw_contours, min_len, win_len)
            self.ontab_thrsh()
