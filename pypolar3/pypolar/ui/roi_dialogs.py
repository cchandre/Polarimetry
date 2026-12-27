"""ImageJ-style ROI option dialogs (Specify, Rotate, Translate, Scale, Enlarge)."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pypolar.core.math_utils import (
    enlarge_roi,
    make_specified_roi_vertices,
    rotate_roi,
    scale_roi,
    translate_roi,
)
from pypolar.ui.widgets import (
    IconRegistry,
    _resolve_icon_registry,
    apply_uniform_icon_spacing,
    install_close_shortcut,
)


class SpecifyROIDialog(QDialog):
    """ImageJ-style ``Specify...`` dialog for numerically creating a Rectangle or Oval ROI."""

    def __init__(
        self,
        image_width: int,
        image_height: int,
        *,
        default_shape: str = "Rectangle",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Specify ROI")
        install_close_shortcut(self)
        self.setModal(True)
        self.setMinimumWidth(340)

        w = max(1, int(image_width))
        h = max(1, int(image_height))
        default_w = max(4.0, round(w * 0.25))
        default_h = max(4.0, round(h * 0.25))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        header = QLabel("Specify ROI Geometry", self)
        header.setObjectName("CardTitle")
        layout.addWidget(header)

        form = QFormLayout()
        form.setSpacing(8)

        self.width_spin = QDoubleSpinBox(self)
        self.width_spin.setRange(1.0, float(max(w * 2, 10000)))
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" px")
        self.width_spin.setValue(default_w)

        self.height_spin = QDoubleSpinBox(self)
        self.height_spin.setRange(1.0, float(max(h * 2, 10000)))
        self.height_spin.setDecimals(1)
        self.height_spin.setSuffix(" px")
        self.height_spin.setValue(default_h)

        self.x_spin = QDoubleSpinBox(self)
        self.x_spin.setRange(-10000.0, float(max(w * 2, 10000)))
        self.x_spin.setDecimals(1)
        self.x_spin.setSuffix(" px")
        self.x_spin.setValue(round(w / 2.0, 1))

        self.y_spin = QDoubleSpinBox(self)
        self.y_spin.setRange(-10000.0, float(max(h * 2, 10000)))
        self.y_spin.setDecimals(1)
        self.y_spin.setSuffix(" px")
        self.y_spin.setValue(round(h / 2.0, 1))

        self.angle_spin = QDoubleSpinBox(self)
        self.angle_spin.setRange(-360.0, 360.0)
        self.angle_spin.setDecimals(1)
        self.angle_spin.setSingleStep(5.0)
        self.angle_spin.setSuffix("\u00B0")
        self.angle_spin.setValue(0.0)

        form.addRow("Width:", self.width_spin)
        form.addRow("Height:", self.height_spin)
        form.addRow("X coordinate:", self.x_spin)
        form.addRow("Y coordinate:", self.y_spin)
        form.addRow("Rotation:", self.angle_spin)
        layout.addLayout(form)

        opts_row = QHBoxLayout()
        opts_row.setSpacing(16)
        self.oval_check = QCheckBox("Oval / Ellipse", self)
        self.oval_check.setChecked(default_shape.lower().startswith(("ellip", "oval")))
        self.centered_check = QCheckBox("Centered", self)
        self.centered_check.setChecked(True)
        self.centered_check.setToolTip(
            "When checked, (X, Y) is the ROI center; otherwise it is the top-left corner."
        )
        opts_row.addWidget(self.oval_check)
        opts_row.addWidget(self.centered_check)
        opts_row.addStretch(1)
        layout.addLayout(opts_row)

        icons: IconRegistry = _resolve_icon_registry(parent)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setIcon(icons.get("close", size=18))
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("Create ROI", self)
        ok_btn.setIcon(icons.get("roi", size=18))
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)
        apply_uniform_icon_spacing(self)

    def build_roi_geometry(self) -> Tuple[np.ndarray, Tuple[float, float], float]:
        """Return ``(vertices, label_pos, angle_deg)`` matching the dialog values."""
        shape = "Ellipse" if self.oval_check.isChecked() else "Rectangle"
        angle = float(self.angle_spin.value())
        verts, label = make_specified_roi_vertices(
            self.width_spin.value(),
            self.height_spin.value(),
            self.x_spin.value(),
            self.y_spin.value(),
            shape=shape,
            centered=self.centered_check.isChecked(),
            angle_deg=angle,
        )
        return verts, label, angle


class _LiveROITransformDialog(QDialog):
    """Base dialog supporting ImageJ-style live canvas preview with full cancel rollback."""

    def __init__(
        self,
        title: str,
        rois: Sequence[Dict[str, Any]],
        *,
        on_preview: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        install_close_shortcut(self)
        self.setModal(True)
        self.setMinimumWidth(340)

        self._rois: List[Dict[str, Any]] = list(rois)
        self._on_preview = on_preview
        self._snapshots: List[Tuple[np.ndarray, Tuple[float, float], float]] = [
            (
                np.asarray(r["vertices"], dtype=float).copy(),
                (float(r["label"][0]), float(r["label"][1])),
                float(r.get("angle", 0.0)),
            )
            for r in self._rois
        ]

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(20, 18, 20, 18)
        self._layout.setSpacing(12)

        self.preview_check = QCheckBox("Preview", self)
        self.preview_check.setChecked(True)
        self.preview_check.toggled.connect(self._update_preview)

    def _finish_layout(self, ok_label: str = "OK") -> None:
        self._layout.addWidget(self.preview_check)
        icons: IconRegistry = _resolve_icon_registry(self.parentWidget())
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setIcon(icons.get("close", size=18))
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton(ok_label, self)
        ok_btn.setIcon(icons.get("check_circle", size=18))
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        self._layout.addLayout(btn_row)
        apply_uniform_icon_spacing(self)

    def _restore_snapshots(self) -> None:
        for roi, (verts, label, angle) in zip(self._rois, self._snapshots):
            roi["vertices"] = verts.copy()
            roi["label"] = label
            roi["angle"] = angle

    def _apply_transform_to_roi(self, roi: Dict[str, Any]) -> None:
        raise NotImplementedError

    def _update_preview(self) -> None:
        self._restore_snapshots()
        if self.preview_check.isChecked():
            for roi in self._rois:
                self._apply_transform_to_roi(roi)
        if self._on_preview is not None:
            self._on_preview()

    def accept(self) -> None:
        self._restore_snapshots()
        for roi in self._rois:
            self._apply_transform_to_roi(roi)
        if self._on_preview is not None:
            self._on_preview()
        super().accept()

    def reject(self) -> None:
        self._restore_snapshots()
        if self._on_preview is not None:
            self._on_preview()
        super().reject()


class RotateROIDialog(_LiveROITransformDialog):
    """ImageJ-style ``Edit → Selection → Rotate...`` dialog."""

    def __init__(
        self,
        rois: Sequence[Dict[str, Any]],
        *,
        image_size: Tuple[int, int] = (1, 1),
        on_preview: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("Rotate ROI", rois, on_preview=on_preview, parent=parent)
        self._image_center = (image_size[0] / 2.0, image_size[1] / 2.0)

        header = QLabel(
            f"Rotate {len(self._rois)} ROI(s)", self
        )
        header.setObjectName("CardTitle")
        self._layout.addWidget(header)

        form = QFormLayout()
        form.setSpacing(8)
        self.angle_spin = QDoubleSpinBox(self)
        self.angle_spin.setRange(-360.0, 360.0)
        self.angle_spin.setDecimals(1)
        self.angle_spin.setSingleStep(5.0)
        self.angle_spin.setSuffix("\u00B0")
        self.angle_spin.setValue(0.0)
        self.angle_spin.setToolTip(
            "Positive = counter-clockwise, negative = clockwise"
        )
        self.angle_spin.valueChanged.connect(self._update_preview)
        form.addRow("Angle:", self.angle_spin)
        self._layout.addLayout(form)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        for deg in (-90.0, -45.0, 45.0, 90.0):
            btn = QPushButton(f"{deg:+.0f}\u00B0", self)
            btn.clicked.connect(
                lambda _checked=False, d=deg: self.angle_spin.setValue(
                    float(self.angle_spin.value()) + d
                )
            )
            presets.addWidget(btn)
        self._layout.addLayout(presets)

        self.image_center_check = QCheckBox("Rotate around image center", self)
        self.image_center_check.setToolTip(
            "Unchecked rotates each ROI around its own center"
        )
        self.image_center_check.toggled.connect(self._update_preview)
        self._layout.addWidget(self.image_center_check)

        self._finish_layout()

    def _apply_transform_to_roi(self, roi: Dict[str, Any]) -> None:
        center = self._image_center if self.image_center_check.isChecked() else None
        rotate_roi(roi, float(self.angle_spin.value()), center=center)


class TranslateROIDialog(_LiveROITransformDialog):
    """ImageJ-style ``Edit → Selection → Translate...`` dialog."""

    def __init__(
        self,
        rois: Sequence[Dict[str, Any]],
        *,
        on_preview: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("Translate ROI", rois, on_preview=on_preview, parent=parent)
        header = QLabel(f"Translate {len(self._rois)} ROI(s)", self)
        header.setObjectName("CardTitle")
        self._layout.addWidget(header)

        form = QFormLayout()
        form.setSpacing(8)
        self.dx_spin = QDoubleSpinBox(self)
        self.dx_spin.setRange(-10000.0, 10000.0)
        self.dx_spin.setDecimals(1)
        self.dx_spin.setSingleStep(1.0)
        self.dx_spin.setSuffix(" px")
        self.dx_spin.valueChanged.connect(self._update_preview)

        self.dy_spin = QDoubleSpinBox(self)
        self.dy_spin.setRange(-10000.0, 10000.0)
        self.dy_spin.setDecimals(1)
        self.dy_spin.setSingleStep(1.0)
        self.dy_spin.setSuffix(" px")
        self.dy_spin.valueChanged.connect(self._update_preview)

        form.addRow("X offset:", self.dx_spin)
        form.addRow("Y offset:", self.dy_spin)
        self._layout.addLayout(form)
        self._finish_layout()

    def _apply_transform_to_roi(self, roi: Dict[str, Any]) -> None:
        translate_roi(roi, float(self.dx_spin.value()), float(self.dy_spin.value()))


class ScaleROIDialog(_LiveROITransformDialog):
    """ImageJ-style ``Edit → Selection → Scale...`` dialog."""

    def __init__(
        self,
        rois: Sequence[Dict[str, Any]],
        *,
        on_preview: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("Scale ROI", rois, on_preview=on_preview, parent=parent)
        header = QLabel(f"Scale {len(self._rois)} ROI(s)", self)
        header.setObjectName("CardTitle")
        self._layout.addWidget(header)

        form = QFormLayout()
        form.setSpacing(8)
        self.sx_spin = QDoubleSpinBox(self)
        self.sx_spin.setRange(0.05, 20.0)
        self.sx_spin.setDecimals(2)
        self.sx_spin.setSingleStep(0.1)
        self.sx_spin.setValue(1.0)
        self.sx_spin.valueChanged.connect(self._update_preview)

        self.sy_spin = QDoubleSpinBox(self)
        self.sy_spin.setRange(0.05, 20.0)
        self.sy_spin.setDecimals(2)
        self.sy_spin.setSingleStep(0.1)
        self.sy_spin.setValue(1.0)
        self.sy_spin.valueChanged.connect(self._update_preview)

        form.addRow("X scale factor:", self.sx_spin)
        form.addRow("Y scale factor:", self.sy_spin)
        self._layout.addLayout(form)

        self.centered_check = QCheckBox("Centered", self)
        self.centered_check.setChecked(True)
        self.centered_check.toggled.connect(self._update_preview)
        self._layout.addWidget(self.centered_check)
        self._finish_layout()

    def _apply_transform_to_roi(self, roi: Dict[str, Any]) -> None:
        scale_roi(
            roi,
            float(self.sx_spin.value()),
            float(self.sy_spin.value()),
            centered=self.centered_check.isChecked(),
        )


class EnlargeROIDialog(_LiveROITransformDialog):
    """ImageJ-style ``Edit → Selection → Enlarge...`` dialog (negative shrinks)."""

    def __init__(
        self,
        rois: Sequence[Dict[str, Any]],
        *,
        on_preview: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("Enlarge ROI", rois, on_preview=on_preview, parent=parent)
        header = QLabel(f"Enlarge / Shrink {len(self._rois)} ROI(s)", self)
        header.setObjectName("CardTitle")
        self._layout.addWidget(header)

        form = QFormLayout()
        form.setSpacing(8)
        self.pixels_spin = QDoubleSpinBox(self)
        self.pixels_spin.setRange(-500.0, 500.0)
        self.pixels_spin.setDecimals(1)
        self.pixels_spin.setSingleStep(1.0)
        self.pixels_spin.setSuffix(" px")
        self.pixels_spin.setValue(0.0)
        self.pixels_spin.setToolTip(
            "Enter a positive value to expand or a negative value to shrink"
        )
        self.pixels_spin.valueChanged.connect(self._update_preview)
        form.addRow("Enlarge by:", self.pixels_spin)
        self._layout.addLayout(form)
        self._finish_layout()

    def _apply_transform_to_roi(self, roi: Dict[str, Any]) -> None:
        enlarge_roi(roi, float(self.pixels_spin.value()))
