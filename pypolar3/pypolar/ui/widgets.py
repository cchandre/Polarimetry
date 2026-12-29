"""Reusable PySide6 UI components, icon tinting, toggle switches, cards, and dialogs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pypolar.config import ICONS_DIR
from pypolar.core.thresholding import IntensityHistogram
from pypolar.theme import ORANGE, TEXT_DISABLED, get_palette


ICON_DPR_SCALES: Tuple[float, ...] = (1.0, 2.0, 3.0)


def _current_screen_dpr() -> float:
    """Return the active display's device pixel ratio (minimum ``2.0`` on macOS Retina)."""
    try:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            dpr = float(screen.devicePixelRatio())
            if dpr >= 1.0:
                return dpr
    except Exception:
        pass
    return 2.0


def _tint_pixmap(
    pixmap: QPixmap,
    color_hex: str,
    size: int,
    *,
    dpr: float = 1.0,
    source_path: Optional[Path] = None,
) -> QPixmap:
    """Scale an icon to ``size * dpr`` physical pixels with crisp filtering and tint it.

    When ``source_path`` is provided, Pillow's Lanczos resampler is used to downscale
    directly from the high-resolution PNG source for razor-sharp edges on Retina/HiDPI
    displays, with ``QPixmap.scaled`` as a fallback.
    """
    target_px = max(1, int(round(size * dpr)))

    if source_path is not None and source_path.exists():
        try:
            from PIL import Image

            with Image.open(source_path) as im:
                rgba = im.convert("RGBA")
                src_w, src_h = rgba.size
                if src_w > 0 and src_h > 0:
                    scale = min(target_px / src_w, target_px / src_h)
                    new_w = max(1, int(round(src_w * scale)))
                    new_h = max(1, int(round(src_h * scale)))
                    resized = rgba.resize((new_w, new_h), Image.Resampling.LANCZOS)
                    alpha = resized.getchannel("A")
                    qc = QColor(color_hex)
                    rgb_fill = Image.new(
                        "RGBA", (new_w, new_h), (qc.red(), qc.green(), qc.blue(), 255)
                    )
                    rgb_fill.putalpha(alpha)
                    raw_bytes = rgb_fill.tobytes("raw", "RGBA")
                    qimg = QImage(
                        raw_bytes,
                        new_w,
                        new_h,
                        new_w * 4,
                        QImage.Format.Format_RGBA8888,
                    ).copy()
                    pm = QPixmap.fromImage(qimg)
                    pm.setDevicePixelRatio(dpr)
                    return pm
        except Exception:
            pass

    scaled = pixmap.scaled(
        target_px,
        target_px,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    tinted = QPixmap(scaled.size())
    tinted.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tinted)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawPixmap(0, 0, scaled)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), QColor(color_hex))
    painter.end()
    tinted.setDevicePixelRatio(dpr)
    return tinted


ICON_TEXT_GAP_PX: int = 10
BUTTON_ICON_SIZE_PX: int = 18


def _pad_pixmap_right(pixmap: QPixmap, pad_right: int) -> QPixmap:
    """Return ``pixmap`` left-aligned inside a wider transparent HiDPI canvas."""
    if pad_right <= 0 or pixmap.isNull():
        return pixmap
    dpr = float(pixmap.devicePixelRatio()) or 1.0
    pad_px = int(round(pad_right * dpr))
    padded = QPixmap(pixmap.width() + pad_px, pixmap.height())
    padded.setDevicePixelRatio(dpr)
    padded.fill(Qt.GlobalColor.transparent)
    painter = QPainter(padded)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    return padded


def pad_icon_right(icon: QIcon, base_size: QSize, pad_right: int) -> QIcon:
    """Pad every mode/state/DPR pixmap of ``icon`` on the right by ``pad_right`` logical px."""
    if pad_right <= 0 or icon.isNull():
        return icon
    padded = QIcon()
    for mode in (
        QIcon.Mode.Normal,
        QIcon.Mode.Disabled,
        QIcon.Mode.Active,
        QIcon.Mode.Selected,
    ):
        for state in (QIcon.State.Off, QIcon.State.On):
            for dpr in ICON_DPR_SCALES:
                pm = icon.pixmap(base_size, dpr, mode, state)
                if not pm.isNull():
                    padded.addPixmap(_pad_pixmap_right(pm, pad_right), mode, state)
    return padded


def apply_uniform_icon_spacing(
    root: QWidget,
    target_gap: int = ICON_TEXT_GAP_PX,
    icon_size: int = BUTTON_ICON_SIZE_PX,
) -> None:
    """Normalize icon size (``18×18``) and icon-to-text gap (``10 px``) on all buttons & comboboxes.

    Leaves icon-only buttons untouched so centered tool icons remain perfectly centered.
    """
    for btn in root.findChildren(QPushButton):
        sp = btn.sizePolicy()
        if sp.verticalPolicy() != QSizePolicy.Policy.Fixed:
            btn.setSizePolicy(sp.horizontalPolicy(), QSizePolicy.Policy.Fixed)
        if btn.icon().isNull() or not btn.text().strip():
            continue
        if btn.property("_icon_spaced"):
            continue
        variant = btn.property("variant")
        native_gap = (
            4 if variant in ("sidebar", "card-action", "split-left") else 2
        )
        pad = max(0, target_gap - native_gap)
        h = icon_size
        if pad > 0:
            btn.setIcon(pad_icon_right(btn.icon(), QSize(h, h), pad))
            btn.setIconSize(QSize(h + pad, h))
        else:
            btn.setIconSize(QSize(h, h))
        btn.setProperty("_icon_spaced", True)

    for combo in root.findChildren(QComboBox):
        if combo.property("_icon_spaced"):
            continue
        has_icon = any(
            not combo.itemIcon(i).isNull() and bool(combo.itemText(i).strip())
            for i in range(combo.count())
        )
        if not has_icon:
            continue
        pad = max(0, target_gap - 6)
        h = icon_size
        if pad > 0:
            for i in range(combo.count()):
                ic = combo.itemIcon(i)
                if not ic.isNull() and combo.itemText(i).strip():
                    combo.setItemIcon(i, pad_icon_right(ic, QSize(h, h), pad))
            combo.setIconSize(QSize(h + pad, h))
        else:
            combo.setIconSize(QSize(h, h))
        combo.setProperty("_icon_spaced", True)


def load_tinted_icon(
    path: Path,
    color: str = ORANGE[0],
    size: int = 20,
    active_color: Optional[str] = None,
    pad_right: int = 0,
) -> QIcon:
    """Load a monochrome PNG icon and tint multi-DPI (1x/2x/3x) variants for PyPOLAR."""
    if not path.exists():
        return QIcon()
    raw = QPixmap(str(path))
    if raw.isNull():
        return QIcon()

    icon = QIcon()
    for dpr in ICON_DPR_SCALES:
        normal_pm = _pad_pixmap_right(
            _tint_pixmap(raw, color, size, dpr=dpr, source_path=path), pad_right
        )
        icon.addPixmap(normal_pm, QIcon.Mode.Normal, QIcon.State.Off)

        disabled_color = get_palette().text_disabled
        disabled_pm = _pad_pixmap_right(
            _tint_pixmap(raw, disabled_color, size, dpr=dpr, source_path=path),
            pad_right,
        )
        icon.addPixmap(disabled_pm, QIcon.Mode.Disabled, QIcon.State.Off)

        if active_color is not None:
            active_pm = _pad_pixmap_right(
                _tint_pixmap(raw, active_color, size, dpr=dpr, source_path=path),
                pad_right,
            )
            icon.addPixmap(active_pm, QIcon.Mode.Normal, QIcon.State.On)
            icon.addPixmap(active_pm, QIcon.Mode.Active, QIcon.State.On)
    return icon


_VECTOR_ICONS = frozenset(
    {
        "csv_file",
        "plot_lowest",
        "plot_all",
        "subplots",
        "edit_parameters",
        "live_fit",
        "dock_in",
        "stop",
    }
)


def _render_vector_pixmap(
    stem: str, color_hex: str, size: int, *, dpr: float = 1.0
) -> QPixmap:
    """Render a crisp HiDPI vector icon on a 24x24 logical grid."""
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(px / 24.0, px / 24.0)

    qc = QColor(color_hex)

    def _pen(width: float) -> QPen:
        pen = QPen(qc, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    if stem == "csv_file":
        # Folded document sheet with a 2x2 tabular CSV grid inside
        painter.setPen(_pen(1.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        doc = QPolygonF(
            [
                QPointF(4.5, 2.5),
                QPointF(14.5, 2.5),
                QPointF(19.5, 7.5),
                QPointF(19.5, 21.5),
                QPointF(4.5, 21.5),
            ]
        )
        painter.drawPolygon(doc)
        painter.drawPolyline(
            QPolygonF([QPointF(14.5, 2.5), QPointF(14.5, 7.5), QPointF(19.5, 7.5)])
        )
        # Table grid (rows + columns)
        painter.setPen(_pen(1.4))
        painter.drawRect(QRectF(7.5, 11.0, 9.0, 7.5))
        painter.drawLine(QPointF(7.5, 14.75), QPointF(16.5, 14.75))
        painter.drawLine(QPointF(12.0, 11.0), QPointF(12.0, 18.5))

    elif stem == "plot_lowest":
        # L-shaped axes + 3 ascending bars + downward arrow pointing at the lowest bar
        painter.setPen(_pen(1.8))
        painter.drawPolyline(
            QPolygonF([QPointF(3.0, 3.0), QPointF(3.0, 20.5), QPointF(21.0, 20.5)])
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qc)
        painter.drawRoundedRect(QRectF(6.2, 15.2, 3.2, 4.3), 0.9, 0.9)
        painter.drawRoundedRect(QRectF(11.4, 11.0, 3.2, 8.5), 0.9, 0.9)
        painter.drawRoundedRect(QRectF(16.6, 6.2, 3.2, 13.3), 0.9, 0.9)
        # Downward pointer arrow directly above the lowest bar
        painter.setPen(_pen(1.7))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QPointF(7.8, 4.0), QPointF(7.8, 11.8))
        painter.drawPolyline(
            QPolygonF([QPointF(5.5, 9.6), QPointF(7.8, 12.1), QPointF(10.1, 9.6)])
        )

    elif stem == "plot_all":
        # 2x2 grid of miniature plots representing all 4 calibration summary charts
        panels = (
            QRectF(2.5, 2.5, 8.2, 8.2),
            QRectF(13.3, 2.5, 8.2, 8.2),
            QRectF(2.5, 13.3, 8.2, 8.2),
            QRectF(13.3, 13.3, 8.2, 8.2),
        )
        painter.setPen(_pen(1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for rect in panels:
            painter.drawRoundedRect(rect, 1.5, 1.5)
        # Miniature scatter dots inside each panel
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qc)
        dots = (
            (5.0, 8.0), (6.7, 6.2), (8.4, 4.8),
            (15.8, 5.2), (17.5, 7.6), (19.2, 6.0),
            (5.0, 16.0), (6.7, 18.2), (8.4, 16.6),
            (15.8, 18.4), (17.4, 17.0), (19.1, 15.6),
        )
        for dx, dy in dots:
            painter.drawEllipse(QPointF(dx, dy), 0.95, 0.95)

    elif stem == "subplots":
        # Bold Material-style 3-slider tune icon matching PyPOLAR toolbar icon weight
        painter.setPen(_pen(2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Row 1 (knob left)
        painter.drawLine(QPointF(2.8, 5.5), QPointF(6.5, 5.5))
        painter.drawLine(QPointF(11.5, 5.5), QPointF(21.2, 5.5))
        painter.drawLine(QPointF(9.0, 2.8), QPointF(9.0, 8.2))
        # Row 2 (knob right)
        painter.drawLine(QPointF(2.8, 12.0), QPointF(13.5, 12.0))
        painter.drawLine(QPointF(18.5, 12.0), QPointF(21.2, 12.0))
        painter.drawLine(QPointF(16.0, 9.3), QPointF(16.0, 14.7))
        # Row 3 (knob center-left)
        painter.drawLine(QPointF(2.8, 18.5), QPointF(8.5, 18.5))
        painter.drawLine(QPointF(13.5, 18.5), QPointF(21.2, 18.5))
        painter.drawLine(QPointF(11.0, 15.8), QPointF(11.0, 21.2))

    elif stem == "edit_parameters":
        # Bold axes + rising curve with nodes matching PyPOLAR toolbar icon weight
        painter.setPen(_pen(2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(
            QPolygonF([QPointF(3.0, 3.0), QPointF(3.0, 20.8), QPointF(21.0, 20.8)])
        )
        curve = (
            QPointF(6.5, 16.0),
            QPointF(10.8, 9.8),
            QPointF(14.8, 12.8),
            QPointF(20.2, 5.0),
        )
        painter.setPen(_pen(2.0))
        painter.drawPolyline(QPolygonF(list(curve)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qc)
        for pt in curve:
            painter.drawEllipse(pt, 1.75, 1.75)

    elif stem == "live_fit":
        # Smooth sinusoidal modulation curve with measured data points
        path = QPainterPath()
        path.moveTo(2.6, 12.0)
        path.cubicTo(4.6, 3.6, 10.0, 3.6, 12.0, 12.0)
        path.cubicTo(14.0, 20.4, 19.4, 20.4, 21.4, 12.0)
        painter.setPen(_pen(2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qc)
        for pt in (QPointF(7.3, 5.7), QPointF(12.0, 12.0), QPointF(16.7, 18.3)):
            painter.drawEllipse(pt, 1.95, 1.95)

    elif stem == "dock_in":
        # Window frame with inward arrow pointing down-left (visual inverse of open_in_new)
        painter.setPen(_pen(2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        frame = QPainterPath()
        frame.moveTo(12.0, 4.5)
        frame.lineTo(5.5, 4.5)
        frame.quadTo(3.8, 4.5, 3.8, 6.2)
        frame.lineTo(3.8, 18.5)
        frame.quadTo(3.8, 20.2, 5.5, 20.2)
        frame.lineTo(17.8, 20.2)
        frame.quadTo(19.5, 20.2, 19.5, 18.5)
        frame.lineTo(19.5, 12.0)
        painter.drawPath(frame)
        # Inward diagonal arrow from top-right into the frame
        painter.drawLine(QPointF(20.2, 3.8), QPointF(11.0, 13.0))
        painter.drawPolyline(
            QPolygonF([QPointF(11.0, 7.6), QPointF(11.0, 13.0), QPointF(16.4, 13.0)])
        )

    elif stem == "stop":
        # Solid filled square stop icon (visual counterpart to the Play triangle)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qc)
        painter.drawRoundedRect(QRectF(5.5, 5.5, 13.0, 13.0), 1.8, 1.8)

    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def load_vector_icon(
    stem: str,
    color: str = ORANGE[0],
    size: int = 20,
    active_color: Optional[str] = None,
    pad_right: int = 0,
) -> QIcon:
    """Build a multi-DPI (1x/2x/3x) vector ``QIcon`` matching ``load_tinted_icon``."""
    icon = QIcon()
    for dpr in ICON_DPR_SCALES:
        normal_pm = _pad_pixmap_right(
            _render_vector_pixmap(stem, color, size, dpr=dpr), pad_right
        )
        icon.addPixmap(normal_pm, QIcon.Mode.Normal, QIcon.State.Off)

        disabled_pm = _pad_pixmap_right(
            _render_vector_pixmap(stem, get_palette().text_disabled, size, dpr=dpr),
            pad_right,
        )
        icon.addPixmap(disabled_pm, QIcon.Mode.Disabled, QIcon.State.Off)

        if active_color is not None:
            active_pm = _pad_pixmap_right(
                _render_vector_pixmap(stem, active_color, size, dpr=dpr), pad_right
            )
            icon.addPixmap(active_pm, QIcon.Mode.Normal, QIcon.State.On)
            icon.addPixmap(active_pm, QIcon.Mode.Active, QIcon.State.On)
    return icon


class IconRegistry:
    """Lazy cache of tinted Material Design icons stored in ``pypolar/icons``."""

    def __init__(self, icons_dir: Path = ICONS_DIR) -> None:
        self._dir = icons_dir
        self._cache: Dict[Tuple[str, str, int, Optional[str], int, str], QIcon] = {}

    def get(
        self,
        stem: str,
        *,
        color: str = ORANGE[0],
        size: int = 20,
        active_color: Optional[str] = None,
        pad_right: int = 0,
    ) -> QIcon:
        disabled_color = get_palette().text_disabled
        key = (stem, color, size, active_color, pad_right, disabled_color)
        if key not in self._cache:
            if stem in _VECTOR_ICONS and not (self._dir / f"{stem}.png").exists():
                self._cache[key] = load_vector_icon(
                    stem,
                    color=color,
                    size=size,
                    active_color=active_color,
                    pad_right=pad_right,
                )
            else:
                self._cache[key] = load_tinted_icon(
                    self._dir / f"{stem}.png",
                    color=color,
                    size=size,
                    active_color=active_color,
                    pad_right=pad_right,
                )
        return self._cache[key]

    def pixmap(
        self,
        stem: str,
        *,
        color: str = ORANGE[0],
        size: int = 32,
        dpr: Optional[float] = None,
    ) -> QPixmap:
        scale = _current_screen_dpr() if dpr is None else float(dpr)
        return self.get(stem, color=color, size=size).pixmap(QSize(size, size), scale)


class ToggleSwitch(QCheckBox):
    """Sleek animated pill-shaped toggle switch backed by :class:`QCheckBox`."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(40, 22)
        self._thumb_pos: float = 1.0 if self.isChecked() else 0.0
        self._hovered: bool = False

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)
        self.toggled.connect(self._on_toggled)

    def _on_anim_value(self, value: Any) -> None:
        self._thumb_pos = float(value)
        self.update()

    def _on_toggled(self, checked: bool) -> None:
        target = 1.0 if checked else 0.0
        if not self.isVisible():
            self._anim.stop()
            self._thumb_pos = target
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._thumb_pos)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event: Any) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def hitButton(self, pos: Any) -> bool:
        return self.contentsRect().contains(pos)

    def paintEvent(self, _event: Any) -> None:
        if self._anim.state() != QVariantAnimation.State.Running:
            self._thumb_pos = 1.0 if self.isChecked() else 0.0
        p = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        radius = rect.height() / 2.0

        off_color = QColor(p.bg_input)
        on_color = QColor(p.orange[0])

        if not self.isEnabled():
            track_color = QColor(p.bg_window)
            thumb_color = QColor(p.text_disabled)
            border_pen = QPen(QColor(p.border_color), 1.0)
        else:
            t = max(0.0, min(1.0, self._thumb_pos))
            track_color = QColor(
                int(round(off_color.red() * (1.0 - t) + on_color.red() * t)),
                int(round(off_color.green() * (1.0 - t) + on_color.green() * t)),
                int(round(off_color.blue() * (1.0 - t) + on_color.blue() * t)),
            )
            thumb_off = QColor(p.orange[0])
            thumb_on = QColor(p.text_on_accent)
            thumb_color = QColor(
                int(round(thumb_off.red() * (1.0 - t) + thumb_on.red() * t)),
                int(round(thumb_off.green() * (1.0 - t) + thumb_on.green() * t)),
                int(round(thumb_off.blue() * (1.0 - t) + thumb_on.blue() * t)),
            )
            if self._hovered:
                border_pen = QPen(QColor(p.orange[1]), 1.4)
            elif t < 0.5:
                border_pen = QPen(QColor(p.border_color), 1.1)
            else:
                border_pen = QPen(Qt.PenStyle.NoPen)

        painter.setPen(border_pen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(rect, radius, radius)

        thumb_r = radius - 2.6
        left_x = rect.left() + radius
        right_x = rect.right() - radius
        cx = left_x + max(0.0, min(1.0, self._thumb_pos)) * (right_x - left_x)
        cy = rect.center().y()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(thumb_color)
        painter.drawEllipse(QPointF(cx, cy), thumb_r, thumb_r)
        painter.end()


class FlowLayout(QLayout):
    """Responsive wrapping layout that flows child widgets onto new rows when width is tight."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        margin: int = 0,
        h_spacing: int = 8,
        v_spacing: int = 8,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_space = max(0, int(h_spacing))
        self._v_space = max(0, int(v_spacing))
        self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self) -> None:
        while self._items:
            self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0

        for item in self._items:
            w = item.widget()
            if w is not None and w.isHidden():
                continue
            item_size = item.sizeHint()
            next_x = x + item_size.width() + self._h_space
            if next_x - self._h_space > effective.right() and line_height > 0:
                x = effective.x()
                y = y + line_height + self._v_space
                next_x = x + item_size.width() + self._h_space
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))
            x = next_x
            line_height = max(line_height, item_size.height())

        return y + line_height - rect.y() + m.bottom()


class SectionLabel(QLabel):
    """Uppercase muted section heading for sidebar navigation groups."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text.upper(), parent)
        self.setObjectName("SectionLabel")


class CardFrame(QFrame):
    """Rounded card with an accent bar, title bar, optional header control, and body."""

    def __init__(
        self,
        title: str,
        parent: Optional[QWidget] = None,
        header_widget: Optional[QWidget] = None,
        accent_variant: Optional[str] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(12)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(9)

        accent_bar = QFrame(self)
        accent_bar.setObjectName("CardAccentBar")
        if accent_variant:
            accent_bar.setProperty("variant", accent_variant)
        accent_bar.setFixedSize(3, 16)
        header_row.addWidget(accent_bar)

        title_lbl = QLabel(title, self)
        title_lbl.setObjectName("CardTitle")
        header_row.addWidget(title_lbl)
        header_row.addStretch(1)
        if header_widget is not None:
            header_row.addWidget(header_widget)
        outer.addLayout(header_row)

        divider = QFrame(self)
        divider.setObjectName("CardDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        outer.addWidget(divider)

        self.body_layout = QVBoxLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(10)
        outer.addLayout(self.body_layout)


class SidebarToggleWedge(QPushButton):
    """Slim rounded-right wedge handle for collapsing and reopening the left sidebar."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._sidebar_open: bool = True
        self._hovered: bool = False
        self.setObjectName("SidebarToggleWedge")
        self.setFixedSize(14, 56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    @property
    def sidebar_open(self) -> bool:
        return self._sidebar_open

    def set_sidebar_open(self, is_open: bool) -> None:
        self._sidebar_open = bool(is_open)
        self.update()

    def enterEvent(self, event: Any) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event: Any) -> None:
        p = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        r = 6.0

        # Flat left edge flush with sidebar/window border, softly rounded right edge
        path = QPainterPath()
        path.moveTo(0.0, 0.5)
        path.lineTo(w - r - 0.5, 0.5)
        path.quadTo(w - 0.5, 0.5, w - 0.5, r + 0.5)
        path.lineTo(w - 0.5, h - r - 0.5)
        path.quadTo(w - 0.5, h - 0.5, w - r - 0.5, h - 0.5)
        path.lineTo(0.0, h - 0.5)
        path.closeSubpath()

        fill_color = QColor(p.bg_hover if self._hovered else p.bg_card)
        border_color = QColor(p.orange[0] if self._hovered else p.border_color)
        painter.setBrush(fill_color)
        painter.setPen(QPen(border_color, 1.0))
        painter.drawPath(path)

        # Draw crisp directional triangle wedge (points left to collapse, right to expand)
        cy = h / 2.0
        cx = w / 2.0
        half_h = 4.6
        half_w = 2.8
        if self._sidebar_open:
            tri = QPolygonF(
                [
                    QPointF(cx - half_w, cy),
                    QPointF(cx + half_w, cy - half_h),
                    QPointF(cx + half_w, cy + half_h),
                ]
            )
        else:
            tri = QPolygonF(
                [
                    QPointF(cx + half_w, cy),
                    QPointF(cx - half_w, cy - half_h),
                    QPointF(cx - half_w, cy + half_h),
                ]
            )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.orange[1] if self._hovered else p.orange[0]))
        painter.drawPolygon(tri)
        painter.end()


class IconToolButton(QPushButton):
    """Compact square icon button for vertical tool rails and compact toolbars."""

    def __init__(
        self,
        icon: QIcon,
        tooltip: str = "",
        parent: Optional[QWidget] = None,
        *,
        checkable: bool = False,
        variant: str = "tool",
        size: int = 38,
    ) -> None:
        super().__init__(parent)
        self.setIcon(icon)
        self.setIconSize(QSize(20, 20))
        self.setFixedSize(size, size)
        self.setCheckable(checkable)
        self.setProperty("variant", variant)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip.strip())


class ColormapSwatch(QWidget):
    """Compact rounded horizontal gradient strip previewing a Matplotlib/colorcet colormap."""

    def __init__(
        self,
        cmap_spec: Any = "hsv",
        *,
        width: int = 64,
        height: int = 12,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._stops: list[Tuple[float, QColor]] = []
        self._cmap_name: str = ""
        self.setFixedSize(width, height)
        self.set_colormap(cmap_spec)

    def set_colormap(self, cmap_spec: Any) -> None:
        """Update the displayed colormap gradient from a name, token, or Colormap."""
        from pypolar.core.models import resolve_colormap

        cmap = resolve_colormap(cmap_spec)
        self._cmap_name = getattr(cmap, "name", str(cmap_spec))
        stops: list[Tuple[float, QColor]] = []
        n_samples = 32
        for i in range(n_samples):
            t = i / (n_samples - 1)
            r, g, b, a = cmap(t)
            stops.append(
                (
                    t,
                    QColor(
                        int(round(r * 255)),
                        int(round(g * 255)),
                        int(round(b * 255)),
                        int(round(a * 255)),
                    ),
                )
            )
        self._stops = stops
        self.setToolTip(f"Colormap: {self._cmap_name}")
        self.update()

    def paintEvent(self, _event: Any) -> None:
        p = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
        radius = min(rect.height() / 2.0, 5.0)
        grad = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
        for pos, col in self._stops:
            grad.setColorAt(pos, col)
        painter.setBrush(grad)
        painter.setPen(QPen(QColor(p.border_color), 1.0))
        painter.drawRoundedRect(rect, radius, radius)
        painter.end()


class IntensityHistogramWidget(QWidget):
    """Compact interactive intensity histogram with a draggable ``Ilow`` marker.

    Clicking or dragging anywhere along the histogram emits
    :attr:`threshold_changed` with the corresponding intensity value.
    """

    threshold_changed = Signal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._histogram: Optional[IntensityHistogram] = None
        self._threshold: float = 0.0
        self._dragging: bool = False
        self.setMinimumHeight(56)
        self.setMaximumHeight(64)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setToolTip(
            "Intensity distribution — click or drag to adjust Ilow threshold"
        )

    def set_histogram(
        self, histogram: Optional[IntensityHistogram], threshold: float
    ) -> None:
        """Replace the displayed histogram and update the threshold marker."""
        self._histogram = histogram
        self._threshold = float(threshold)
        self.update()

    def set_threshold(self, threshold: float) -> None:
        """Move the vertical threshold marker without recomputing bins."""
        self._threshold = float(threshold)
        self.update()

    def _plot_rect(self) -> QRectF:
        return QRectF(6.0, 8.0, max(1.0, self.width() - 12.0), max(1.0, self.height() - 16.0))

    def _x_to_threshold(self, x_pos: float) -> float:
        assert self._histogram is not None
        rect = self._plot_rect()
        frac = max(0.0, min(1.0, (x_pos - rect.left()) / rect.width()))
        span = self._histogram.vmax - self._histogram.vmin
        return self._histogram.vmin + frac * span

    def _threshold_to_x(self, value: float) -> float:
        assert self._histogram is not None
        rect = self._plot_rect()
        span = self._histogram.vmax - self._histogram.vmin
        frac = (value - self._histogram.vmin) / span if span > 0 else 0.0
        frac = max(0.0, min(1.0, frac))
        return rect.left() + frac * rect.width()

    def mousePressEvent(self, event: Any) -> None:
        if (
            self._histogram is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._dragging = True
            val = self._x_to_threshold(event.position().x())
            self._threshold = val
            self.update()
            self.threshold_changed.emit(val)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:
        if self._dragging and self._histogram is not None:
            val = self._x_to_threshold(event.position().x())
            self._threshold = val
            self.update()
            self.threshold_changed.emit(val)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: Any) -> None:
        p = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(QColor(p.border_color), 1.0))
        painter.setBrush(QColor(p.bg_window))
        painter.drawRoundedRect(outer, 7.0, 7.0)

        rect = self._plot_rect()
        if self._histogram is None or self._histogram.display_heights.size == 0:
            painter.setPen(QColor(p.text_disabled))
            fnt = QFont(self.font())
            fnt.setPointSize(11)
            painter.setFont(fnt)
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignCenter,
                "Load a TIFF stack to view intensity histogram",
            )
            painter.end()
            return

        heights = self._histogram.display_heights
        edges = self._histogram.bin_edges
        nbins = len(heights)
        bar_w = rect.width() / nbins

        below_color = QColor("#C6CFDC" if p.mode == "light" else "#3D4452")
        above_color = QColor(p.orange[0])
        above_color.setAlpha(215)

        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(nbins):
            h_frac = float(heights[i])
            if h_frac <= 0.0:
                continue
            bar_h = max(1.5, h_frac * (rect.height() - 4.0))
            x_left = rect.left() + i * bar_w
            y_top = rect.bottom() - bar_h
            bin_center = 0.5 * (float(edges[i]) + float(edges[i + 1]))
            painter.setBrush(above_color if bin_center >= self._threshold else below_color)
            painter.drawRect(QRectF(x_left, y_top, max(1.0, bar_w - 0.4), bar_h))

        # Subtle baseline
        painter.setPen(QPen(QColor(p.border_color), 1.0))
        painter.drawLine(
            QPointF(rect.left(), rect.bottom()),
            QPointF(rect.right(), rect.bottom()),
        )

        # Threshold cursor line + top pointer triangle
        tx = self._threshold_to_x(self._threshold)
        painter.setPen(QPen(QColor(p.text_primary), 1.8))
        painter.drawLine(QPointF(tx, rect.top() - 2.0), QPointF(tx, rect.bottom()))

        tri = QPolygonF(
            [
                QPointF(tx - 5.0, rect.top() - 6.0),
                QPointF(tx + 5.0, rect.top() - 6.0),
                QPointF(tx, rect.top() + 1.0),
            ]
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.orange[0]))
        painter.drawPolygon(tri)

        # Compact min / max labels
        lbl_font = QFont(self.font())
        lbl_font.setPointSize(9)
        painter.setFont(lbl_font)
        painter.setPen(QColor(p.text_secondary))
        painter.drawText(
            QRectF(rect.left() + 2.0, rect.top(), 80.0, 14.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            f"{self._histogram.vmin:.0f}",
        )
        painter.drawText(
            QRectF(rect.right() - 82.0, rect.top(), 80.0, 14.0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
            f"{self._histogram.vmax:.0f}",
        )
        painter.end()


_SHARED_ICON_REGISTRY: Optional[IconRegistry] = None


def _resolve_icon_registry(parent: Optional[QWidget] = None) -> IconRegistry:
    """Return an :class:`IconRegistry` from ``parent`` if available, else a shared instance."""
    for candidate in (
        parent,
        getattr(parent, "app", None),
        parent.window() if isinstance(parent, QWidget) else None,
    ):
        for attr in ("icons", "_icons"):
            reg = getattr(candidate, attr, None)
            if isinstance(reg, IconRegistry):
                return reg
    global _SHARED_ICON_REGISTRY
    if _SHARED_ICON_REGISTRY is None:
        _SHARED_ICON_REGISTRY = IconRegistry()
    return _SHARED_ICON_REGISTRY


class _HoverIconFilter(QObject):
    """Swap a button's icon between normal and hovered states (e.g. red -> white on hover)."""

    def __init__(
        self, btn: QPushButton, normal_icon: QIcon, hover_icon: QIcon
    ) -> None:
        super().__init__(btn)
        self._btn = btn
        self.normal_icon = normal_icon
        self.hover_icon = hover_icon
        self._hovered = False

    def set_icons(self, normal_icon: QIcon, hover_icon: QIcon) -> None:
        self.normal_icon = normal_icon
        self.hover_icon = hover_icon
        self._btn.setIcon(
            self.hover_icon
            if (self._hovered and self._btn.isEnabled())
            else self.normal_icon
        )

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self._btn:
            et = event.type()
            if et in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
                self._hovered = True
                if self._btn.isEnabled():
                    self._btn.setIcon(self.hover_icon)
            elif et in (
                QEvent.Type.Leave,
                QEvent.Type.HoverLeave,
                QEvent.Type.Hide,
            ):
                self._hovered = False
                self._btn.setIcon(self.normal_icon)
            elif et == QEvent.Type.EnabledChange:
                self._btn.setIcon(
                    self.hover_icon
                    if (self._hovered and self._btn.isEnabled())
                    else self.normal_icon
                )
        return False


def install_hover_icon(
    btn: QPushButton,
    normal_icon: QIcon,
    hover_icon: QIcon,
    *,
    icon_size: int = BUTTON_ICON_SIZE_PX,
    target_gap: int = ICON_TEXT_GAP_PX,
) -> _HoverIconFilter:
    """Configure ``btn`` to display ``normal_icon`` at rest and ``hover_icon`` when hovered."""
    if btn.text().strip():
        variant = btn.property("variant")
        native_gap = (
            4 if variant in ("sidebar", "card-action", "split-left") else 2
        )
        pad = max(0, target_gap - native_gap)
        if pad > 0:
            normal_icon = pad_icon_right(normal_icon, QSize(icon_size, icon_size), pad)
            hover_icon = pad_icon_right(hover_icon, QSize(icon_size, icon_size), pad)
            btn.setIconSize(QSize(icon_size + pad, icon_size))
        else:
            btn.setIconSize(QSize(icon_size, icon_size))
        btn.setProperty("_icon_spaced", True)
    else:
        btn.setIconSize(QSize(icon_size, icon_size))

    existing = getattr(btn, "_pypolar_hover_icon_filter", None)
    if isinstance(existing, _HoverIconFilter):
        existing.set_icons(normal_icon, hover_icon)
        return existing

    btn.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
    flt = _HoverIconFilter(btn, normal_icon, hover_icon)
    btn.installEventFilter(flt)
    btn.setIcon(normal_icon)
    btn._pypolar_hover_icon_filter = flt  # type: ignore[attr-defined]
    return flt


class _CloseWindowKeyFilter(QObject):
    """Close ``window`` on ``Cmd+W`` (macOS) / ``Ctrl+W`` (Windows & Linux) key presses."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            key = getattr(event, "key", lambda: None)()
            mods = getattr(event, "modifiers", lambda: Qt.KeyboardModifier.NoModifier)()
            if (
                key == Qt.Key.Key_W
                and bool(mods & Qt.KeyboardModifier.ControlModifier)
                and not bool(
                    mods
                    & (
                        Qt.KeyboardModifier.ShiftModifier
                        | Qt.KeyboardModifier.AltModifier
                        | Qt.KeyboardModifier.MetaModifier
                    )
                )
            ):
                if self._window.isVisible():
                    self._window.close()
                event.accept()
                return True
        return False


def install_close_shortcut(window: QWidget) -> Any:
    """Bind ``Cmd+W`` (macOS) / ``Ctrl+W`` (Windows & Linux) to close ``window``."""
    from PySide6.QtGui import QKeySequence, QShortcut

    shortcut = QShortcut(QKeySequence("Ctrl+W"), window)
    shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
    shortcut.activated.connect(window.close)
    key_filter = _CloseWindowKeyFilter(window)
    window.installEventFilter(key_filter)
    window._pypolar_close_shortcut = shortcut  # type: ignore[attr-defined]
    window._pypolar_close_key_filter = key_filter  # type: ignore[attr-defined]
    return shortcut


class ActionPromptDialog(QDialog):
    """Styled action dialog supporting an icon, message, and arbitrary action buttons."""

    _DEFAULT_BUTTON_ICON_MAP: Dict[str, str] = {
        "OK": "check_circle",
        "Cancel": "close",
        "Close": "close",
        "Later": "close",
        "Download": "download",
        "Open Releases": "open_in_new",
        "Delete": "delete",
        "Validate": "check_circle",
        "Save": "save",
        "Perform": "play",
        "Load": "download_file",
    }

    def __init__(
        self,
        message: str,
        button_labels: Sequence[str],
        parent: Optional[QWidget] = None,
        *,
        title: str = "PyPOLAR",
        pixmap: Optional[QPixmap] = None,
        disabled_labels: Sequence[str] = (),
        primary_label: Optional[str] = None,
        button_icons: Optional[Dict[str, QIcon]] = None,
        modal: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(modal)
        self.setWindowModality(
            Qt.WindowModality.ApplicationModal
            if modal
            else Qt.WindowModality.NonModal
        )
        self.selected_label: Optional[str] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(18)

        content_row = QHBoxLayout()
        content_row.setSpacing(16)
        if pixmap is not None and not pixmap.isNull():
            icon_lbl = QLabel(self)
            icon_lbl.setPixmap(pixmap)
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
            content_row.addWidget(icon_lbl)

        msg_lbl = QLabel(message.strip(), self)
        msg_lbl.setWordWrap(True)
        msg_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        msg_lbl.setMinimumWidth(260)
        content_row.addWidget(msg_lbl, stretch=1)
        layout.addLayout(content_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        disabled_set = set(disabled_labels)
        icons_map = button_icons or {}
        registry = _resolve_icon_registry(parent)
        any_icon = False
        for idx, label in enumerate(button_labels):
            btn = QPushButton(label, self)
            btn.setMinimumWidth(90)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if label in icons_map:
                btn.setIcon(icons_map[label])
                any_icon = True
            else:
                default_stem = self._DEFAULT_BUTTON_ICON_MAP.get(label)
                if default_stem:
                    btn.setIcon(registry.get(default_stem, size=18))
                    any_icon = True
            if label in disabled_set:
                btn.setEnabled(False)
            if primary_label is not None and label == primary_label and label != "OK":
                btn.setProperty("variant", "accent")
            elif primary_label is None and idx == 0 and label not in ("OK", "Cancel"):
                btn.setProperty("variant", "accent")
            btn.clicked.connect(lambda _checked=False, lbl=label: self._choose(lbl))
            btn_row.addWidget(btn)
        layout.addLayout(btn_row)
        if any_icon:
            apply_uniform_icon_spacing(self)
        install_close_shortcut(self)

    def _choose(self, label: str) -> None:
        self.selected_label = label
        self.accept()


def prompt_action(
    parent: Optional[QWidget],
    message: str,
    button_labels: Sequence[str] = ("OK",),
    *,
    title: str = "PyPOLAR",
    pixmap: Optional[QPixmap] = None,
    disabled_labels: Sequence[str] = (),
    primary_label: Optional[str] = None,
    button_icons: Optional[Dict[str, QIcon]] = None,
) -> Optional[str]:
    """Show an :class:`ActionPromptDialog` and return the clicked button label."""
    dlg = ActionPromptDialog(
        message=message,
        button_labels=button_labels,
        parent=parent,
        title=title,
        pixmap=pixmap,
        disabled_labels=disabled_labels,
        primary_label=primary_label,
        button_icons=button_icons,
    )
    dlg.exec()
    return dlg.selected_label
