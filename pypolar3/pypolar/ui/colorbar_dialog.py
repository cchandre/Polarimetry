"""Interactive PyPOLAR Colorbar Generator dialog and standalone colorbar figure window."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, List, Optional

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pypolar.plotting.colorbar import (
    COLORBAR_COLORS,
    COLORBAR_EXTENSIONS,
    COLORBAR_FONT_STYLES,
    COLORBAR_FONTS,
    COLORBAR_LABEL_SIDES,
    COLORBAR_RESOLUTIONS,
    COLORBAR_TICK_TYPES,
    COLORBAR_VARIABLES,
    ColorbarSpec,
    build_colorbar_figure,
    default_colorbar_figsize,
    default_colorbar_ticks,
    save_colorbar_figure,
)
from pypolar.plotting.toolbar import PyPOLARCanvasWidget
from pypolar.theme import get_palette
from pypolar.ui.widgets import (
    CardFrame,
    ColormapSwatch,
    IconRegistry,
    ToggleSwitch,
    apply_uniform_icon_spacing,
    install_close_shortcut,
)


def _default_axis_text_color() -> str:
    """Return the axis/text color opposite to the active Light/Dark theme."""
    return "black" if get_palette().mode == "light" else "white"


def _contrasting_preview_bg(axis_color: str) -> str:
    """Return ``figure_bg`` when it contrasts with ``axis_color``, else the opposite theme's bg."""
    from matplotlib.colors import to_rgb
    from pypolar.theme import DARK_PALETTE, LIGHT_PALETTE

    p = get_palette()
    bg = p.figure_bg
    try:
        tr, tg, tb = to_rgb(axis_color)
        br, bg_g, bb = to_rgb(bg)
        lum_text = 0.299 * tr + 0.587 * tg + 0.114 * tb
        lum_bg = 0.299 * br + 0.587 * bg_g + 0.114 * bb
        if abs(lum_text - lum_bg) < 0.25:
            return DARK_PALETTE.figure_bg if lum_text >= 0.5 else LIGHT_PALETTE.figure_bg
    except ValueError:
        pass
    return bg


def _save_dialog_filter(extension: str) -> str:
    ext = extension.lower()
    mapping = {
        ".tif": "TIFF Image (*.tif *.tiff)",
        ".png": "PNG Image (*.png)",
        ".pdf": "PDF Document (*.pdf)",
        ".svg": "SVG Vector (*.svg)",
    }
    ordered = [mapping[ext]] if ext in mapping else []
    for k, label in mapping.items():
        if k != ext:
            ordered.append(label)
    ordered.append("All Files (*)")
    return ";;".join(ordered)


class ColorbarFigureWindow(QDialog):
    """Standalone interactive figure window displaying a generated PyPOLAR colorbar."""

    def __init__(
        self,
        fig: Figure,
        spec: ColorbarSpec,
        icons: IconRegistry,
        *,
        initial_dir: Optional[Path] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.figure = fig
        self.spec = spec
        self._initial_dir = initial_dir or Path.home()

        self.setWindowTitle(
            f"PyPOLAR Colorbar \u2014 {spec.variable} ({spec.colorbar_type})"
        )
        install_close_shortcut(self)
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(620, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(10)
        vmin, vmax = spec.effective_range()
        summary = (
            f"{spec.variable}  \u00b7  {spec.colorbar_type}  \u00b7  "
            f"[{vmin:g}, {vmax:g}]  \u00b7  {spec.resolution} DPI"
        )
        summary_lbl = QLabel(summary, self)
        summary_lbl.setObjectName("MutedLabel")
        header.addWidget(summary_lbl, stretch=1)

        save_btn = QPushButton(f"Save ({spec.save_extension})", self)
        save_btn.setIcon(icons.get("save", size=18))
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setToolTip(
            f"Save transparent colorbar at {spec.resolution} DPI (bbox_inches='tight')"
        )
        save_btn.clicked.connect(self._save_figure)
        header.addWidget(save_btn)
        layout.addLayout(header)

        self.canvas_widget = PyPOLARCanvasWidget(
            fig, parent=self, tab_title=f"{spec.variable} Colorbar"
        )
        layout.addWidget(self.canvas_widget, stretch=1)
        apply_uniform_icon_spacing(self)

    def _save_figure(self) -> None:
        default_path = self._initial_dir / self.spec.default_filename()
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Colorbar",
            str(default_path),
            _save_dialog_filter(self.spec.save_extension),
        )
        if not selected:
            return
        dest = Path(selected)
        if not dest.suffix:
            dest = dest.with_suffix(self.spec.save_extension)
        try:
            save_colorbar_figure(
                self.figure,
                dest,
                dpi=self.spec.resolution,
                transparent=True,
            )
            self._initial_dir = dest.parent
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Save Colorbar Failed",
                f"Could not save colorbar:\n{exc}",
            )


class ColorbarDialog(QDialog):
    """Interactive PyPOLAR Colorbar Generator exposing all notebook options."""

    def __init__(
        self,
        icons: IconRegistry,
        *,
        initial_colorblind: bool = True,
        initial_dir_provider: Optional[Callable[[], Path]] = None,
        on_figure_created: Optional[Callable[[ColorbarFigureWindow], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.icons = icons
        self._initial_colorblind = bool(initial_colorblind)
        self._initial_dir_provider = initial_dir_provider
        self._on_figure_created = on_figure_created
        self._open_windows: List[ColorbarFigureWindow] = []
        self._preview_canvas: Optional[FigureCanvasQTAgg] = None
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self.refresh_preview)

        self.setWindowTitle("PyPOLAR Colorbar Generator")
        install_close_shortcut(self)
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setMinimumWidth(720)
        self.setMinimumHeight(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        scroll = QScrollArea(self)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setAutoFillBackground(False)
        self._scroll_area = scroll

        content = QWidget(scroll)
        content.setObjectName("ColorbarScrollContent")
        content.setStyleSheet(
            "QWidget#ColorbarScrollContent { background: transparent; }"
        )
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(8)

        def _compact_card(card: CardFrame) -> CardFrame:
            outer = card.layout()
            if outer is not None:
                outer.setContentsMargins(12, 8, 12, 8)
                outer.setSpacing(6)
            card.body_layout.setSpacing(6)
            return card

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        # --- Card 1: Variable & Range ---
        self.colorblind_switch = ToggleSwitch()
        self.colorblind_switch.setChecked(self._initial_colorblind)
        self.colorblind_switch.setToolTip(
            "Use colorblind-friendly colormaps (colorwheel / viridis / plasma)"
        )
        self.colorblind_switch.toggled.connect(lambda _c: self._update_palette_preview())
        cb_header = QWidget(content)
        cb_header.setObjectName("ColorbarHeader")
        cb_header.setStyleSheet("QWidget#ColorbarHeader { background: transparent; }")
        cb_header_layout = QHBoxLayout(cb_header)
        cb_header_layout.setContentsMargins(0, 0, 0, 0)
        cb_header_layout.setSpacing(6)
        cb_lbl = QLabel("Colorblind", cb_header)
        cb_lbl.setObjectName("MutedLabel")
        cb_header_layout.addWidget(cb_lbl)
        cb_header_layout.addWidget(self.colorblind_switch)

        data_card = _compact_card(
            CardFrame("Variable & Colormap", content, header_widget=cb_header)
        )
        data_form = QFormLayout()
        data_form.setHorizontalSpacing(10)
        data_form.setVerticalSpacing(5)

        self.variable_combo = QComboBox(data_card)
        self.variable_combo.addItems(list(COLORBAR_VARIABLES.keys()))
        self.variable_combo.setToolTip("Polarimetry variable whose colormap is displayed")
        self.variable_combo.currentTextChanged.connect(self._on_variable_changed)
        data_form.addRow("Variable:", self.variable_combo)

        self.type_combo = QComboBox(data_card)
        self.type_combo.setToolTip("Colorbar layout (linear bar or polar arc)")
        self.type_combo.currentTextChanged.connect(self._on_type_changed)
        data_form.addRow("Colorbar type:", self.type_combo)

        self.vmin_spin = QDoubleSpinBox(data_card)
        self.vmin_spin.setRange(-10000.0, 10000.0)
        self.vmin_spin.setDecimals(2)
        self.vmin_spin.setSingleStep(10.0)
        self.vmin_spin.setToolTip("Lower bound shown on the colorbar")
        data_form.addRow("Minimum value:", self.vmin_spin)

        self.vmax_spin = QDoubleSpinBox(data_card)
        self.vmax_spin.setRange(-10000.0, 10000.0)
        self.vmax_spin.setDecimals(2)
        self.vmax_spin.setSingleStep(10.0)
        self.vmax_spin.setToolTip("Upper bound shown on the colorbar")
        data_form.addRow("Maximum value:", self.vmax_spin)

        self.palette_preview = ColormapSwatch(width=150, height=13, parent=data_card)
        data_form.addRow("Colormap preview:", self.palette_preview)

        data_card.body_layout.addLayout(data_form)
        data_card.body_layout.addStretch(1)
        grid.addWidget(data_card, 0, 0)

        # --- Card 2: Layout & Ticks ---
        layout_card = _compact_card(CardFrame("Layout & Ticks", content))
        layout_form = QFormLayout()
        layout_form.setHorizontalSpacing(10)
        layout_form.setVerticalSpacing(5)

        self.color_combo = QComboBox(layout_card)
        self.color_combo.setEditable(True)
        self.color_combo.addItems(list(COLORBAR_COLORS))
        self._last_theme_default_color: str = _default_axis_text_color()
        self.color_combo.setCurrentText(self._last_theme_default_color)
        self.color_combo.setToolTip(
            "Axis, tick, and label color ('black', 'white', or any Matplotlib color/hex)"
        )
        layout_form.addRow("Axis / text color:", self.color_combo)

        self.label_side_combo = QComboBox(layout_card)
        self.label_side_combo.addItems(list(COLORBAR_LABEL_SIDES))
        self.label_side_combo.setCurrentText("bottom")
        self.label_side_combo.setToolTip(
            "Side where tick labels appear ('none' hides tick labels)"
        )
        layout_form.addRow("Label side:", self.label_side_combo)

        self.ticks_spin = QSpinBox(layout_card)
        self.ticks_spin.setRange(2, 30)
        self.ticks_spin.setValue(10)
        self.ticks_spin.setToolTip("Number of evenly spaced ticks along the colorbar")
        layout_form.addRow("Number of ticks:", self.ticks_spin)

        self.tick_type_combo = QComboBox(layout_card)
        self.tick_type_combo.addItems(list(COLORBAR_TICK_TYPES))
        self.tick_type_combo.setCurrentText("ticks inwards")
        self.tick_type_combo.setToolTip(
            "Tick style along the colorbar ('single tick outwards' points toward the tick labels)"
        )
        layout_form.addRow("Tick type:", self.tick_type_combo)

        self.aspect_spin = QSpinBox(layout_card)
        self.aspect_spin.setRange(1, 100)
        self.aspect_spin.setValue(15)
        self.aspect_spin.setToolTip(
            "Length-to-thickness ratio for linear colorbars (unused for polar arcs)"
        )
        layout_form.addRow("Aspect ratio:", self.aspect_spin)

        layout_card.body_layout.addLayout(layout_form)
        layout_card.body_layout.addStretch(1)
        grid.addWidget(layout_card, 0, 1)

        # --- Card 3: Typography & Export ---
        typo_card = _compact_card(CardFrame("Typography & Export", content))
        typo_grid = QGridLayout()
        typo_grid.setHorizontalSpacing(14)
        typo_grid.setVerticalSpacing(5)

        left_form = QFormLayout()
        left_form.setHorizontalSpacing(10)
        left_form.setVerticalSpacing(5)
        self.font_combo = QComboBox(typo_card)
        self.font_combo.addItems(list(COLORBAR_FONTS))
        self.font_combo.setCurrentText("Nunito")
        left_form.addRow("Font family:", self.font_combo)

        self.font_style_combo = QComboBox(typo_card)
        self.font_style_combo.addItems(list(COLORBAR_FONT_STYLES))
        self.font_style_combo.setCurrentText("bold")
        left_form.addRow("Font style:", self.font_style_combo)

        self.font_size_spin = QSpinBox(typo_card)
        self.font_size_spin.setRange(6, 48)
        self.font_size_spin.setValue(18)
        left_form.addRow("Font size (pt):", self.font_size_spin)

        right_form = QFormLayout()
        right_form.setHorizontalSpacing(10)
        right_form.setVerticalSpacing(5)
        self.extension_combo = QComboBox(typo_card)
        self.extension_combo.addItems(list(COLORBAR_EXTENSIONS))
        self.extension_combo.setCurrentText(".pdf")
        self.extension_combo.setToolTip("Default file format when saving colorbars")
        right_form.addRow("Save format:", self.extension_combo)

        self.resolution_combo = QComboBox(typo_card)
        self.resolution_combo.setEditable(True)
        self.resolution_combo.addItems([str(r) for r in COLORBAR_RESOLUTIONS])
        self.resolution_combo.setCurrentText("150")
        self.resolution_combo.setToolTip("Export resolution in DPI (e.g. 150, 300, 600)")
        right_form.addRow("Resolution (DPI):", self.resolution_combo)

        typo_grid.addLayout(left_form, 0, 0)
        typo_grid.addLayout(right_form, 0, 1)
        typo_grid.setColumnStretch(0, 1)
        typo_grid.setColumnStretch(1, 1)
        typo_card.body_layout.addLayout(typo_grid)
        grid.addWidget(typo_card, 1, 0, 1, 2)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        content_layout.addLayout(grid)

        # --- Card 4: Live Preview (sized so all tick labels stay visible) ---
        self.preview_info_label = QLabel("", content)
        self.preview_info_label.setObjectName("MutedLabel")
        preview_card = _compact_card(
            CardFrame("Live Preview", content, header_widget=self.preview_info_label)
        )
        self.preview_frame = QFrame(preview_card)
        self.preview_frame.setObjectName("ColorbarPreviewFrame")
        self.preview_frame.setMinimumHeight(160)
        self.preview_frame.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._preview_layout = QVBoxLayout(self.preview_frame)
        self._preview_layout.setContentsMargins(0, 0, 0, 0)
        self._preview_layout.setSpacing(0)

        self.preview_error_label = QLabel("", self.preview_frame)
        self.preview_error_label.setObjectName("MutedLabel")
        self.preview_error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_error_label.setWordWrap(True)
        self.preview_error_label.setVisible(False)
        self._preview_layout.addWidget(self.preview_error_label)
        preview_card.body_layout.addWidget(self.preview_frame, stretch=1)
        content_layout.addWidget(preview_card, stretch=1)

        scroll.setWidget(content)
        root.addWidget(scroll, stretch=1)

        # --- Bottom action buttons (always visible below scrollable cards) ---
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        reset_btn = QPushButton("Reset Defaults", self)
        reset_btn.setIcon(icons.get("reset", size=18))
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.clicked.connect(self.reset_defaults)
        btn_row.addWidget(reset_btn)

        btn_row.addStretch(1)

        save_btn = QPushButton("Save Colorbar", self)
        save_btn.setIcon(icons.get("save", size=18))
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setToolTip("Generate and save colorbar directly with transparent background")
        save_btn.clicked.connect(self.save_colorbar)
        btn_row.addWidget(save_btn)

        self.show_btn = QPushButton("Show Colorbar", self)
        self.show_btn.setIcon(icons.get("palette", size=18))
        self.show_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_btn.setToolTip("Render the colorbar in a new figure window")
        self.show_btn.clicked.connect(self.show_colorbar)
        btn_row.addWidget(self.show_btn)

        close_btn = QPushButton("Close", self)
        close_btn.setIcon(icons.get("close", size=18))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        btn_row.addWidget(close_btn)

        root.addLayout(btn_row)

        # Match Options / Advanced compact spinner width and connect live preview triggers
        for spin in (
            self.vmin_spin,
            self.vmax_spin,
            self.ticks_spin,
            self.aspect_spin,
            self.font_size_spin,
        ):
            spin.setProperty("compact", True)
            spin.setMinimumWidth(116)
            spin.setMaximumWidth(124)
            spin.valueChanged.connect(lambda _v: self._schedule_preview())
        for combo in (
            self.color_combo,
            self.label_side_combo,
            self.tick_type_combo,
            self.font_combo,
            self.font_style_combo,
            self.resolution_combo,
        ):
            combo.currentTextChanged.connect(lambda _t: self._schedule_preview())

        # Populate dependent choices for default variable ("Rho")
        self._on_variable_changed(self.variable_combo.currentText())
        self.type_combo.setCurrentText("horizontal")
        apply_uniform_icon_spacing(self)
        self.refresh_preview()

        # Fit comfortably with generous room for Live Preview labels without overflowing small screens
        content_hint = content.sizeHint()
        desired_w = max(760, self.minimumWidth(), content_hint.width() + 40)
        desired_h = max(
            640,
            self.minimumHeight(),
            content_hint.height() + btn_row.sizeHint().height() + 40,
        )
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            desired_w = min(desired_w, max(self.minimumWidth(), avail.width() - 40))
            desired_h = min(desired_h, max(self.minimumHeight(), int(avail.height() * 0.9)))
        self.resize(desired_w, desired_h)

    def _clear_active_input_focus(self) -> None:
        """Commit and deactivate any focused spinner or editable combo box."""
        popup = QApplication.activePopupWidget()
        if popup is not None and (popup is self or self.isAncestorOf(popup)):
            return
        fw = self.focusWidget()
        if fw is None:
            return
        target: QWidget = fw
        parent = fw.parentWidget()
        if isinstance(parent, (QSpinBox, QDoubleSpinBox, QComboBox)):
            target = parent
        if isinstance(target, (QSpinBox, QDoubleSpinBox)):
            target.interpretText()
            if target.lineEdit() is not None:
                target.lineEdit().deselect()
        elif isinstance(target, QComboBox) and target.lineEdit() is not None:
            target.lineEdit().deselect()
        if isinstance(fw, QLineEdit):
            fw.deselect()
        fw.clearFocus()
        if target is not fw:
            target.clearFocus()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowDeactivate:
            self._clear_active_input_focus()
        return super().event(event)

    def changeEvent(self, event: QEvent) -> None:
        if (
            event.type() == QEvent.Type.ActivationChange
            and not self.isActiveWindow()
        ):
            self._clear_active_input_focus()
        super().changeEvent(event)

    def mousePressEvent(self, event: Any) -> None:
        self._clear_active_input_focus()
        super().mousePressEvent(event)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if (
            obj is self._preview_canvas
            and event.type() == QEvent.Type.MouseButtonPress
        ):
            self._clear_active_input_focus()
        return super().eventFilter(obj, event)

    def _current_initial_dir(self) -> Path:
        if self._initial_dir_provider is not None:
            try:
                return Path(self._initial_dir_provider())
            except Exception:
                pass
        return Path.home()

    def _on_variable_changed(self, variable: str) -> None:
        info = COLORBAR_VARIABLES.get(variable)
        if info is None:
            return
        prev_type = self.type_combo.currentText()
        self.type_combo.blockSignals(True)
        self.type_combo.clear()
        self.type_combo.addItems(list(info.allowed_types))
        if prev_type in info.allowed_types:
            self.type_combo.setCurrentText(prev_type)
        else:
            self.type_combo.setCurrentIndex(0)
        self.type_combo.blockSignals(False)
        self._on_type_changed(self.type_combo.currentText())
        self._update_palette_preview()

    def _update_palette_preview(self) -> None:
        info = COLORBAR_VARIABLES.get(self.variable_combo.currentText())
        if info is None or not hasattr(self, "palette_preview"):
            return
        cmap_spec = info.colormaps[1] if self.colorblind_switch.isChecked() else info.colormaps[0]
        self.palette_preview.set_colormap(cmap_spec)
        self._schedule_preview()

    def _on_type_changed(self, cbar_type: str) -> None:
        variable = self.variable_combo.currentText()
        info = COLORBAR_VARIABLES.get(variable)
        if info is None:
            return
        is_polar = cbar_type.startswith("polar")
        self.aspect_spin.setEnabled(not is_polar)

        vmin, vmax = (0.0, 90.0) if cbar_type == "polar90" else info.default_range
        lim_lo, lim_hi = (0.0, 90.0) if cbar_type == "polar90" else info.allowed_range
        step = 0.2 if variable.startswith("S") else 10.0
        for spin, val, tip_prefix in (
            (self.vmin_spin, vmin, "Lower bound"),
            (self.vmax_spin, vmax, "Upper bound"),
        ):
            spin.blockSignals(True)
            spin.setRange(lim_lo, lim_hi)
            spin.setSingleStep(step)
            spin.setValue(val)
            spin.setToolTip(
                f"{tip_prefix} shown on the colorbar (allowed: {lim_lo:g} to {lim_hi:g})"
            )
            spin.blockSignals(False)

        self.ticks_spin.blockSignals(True)
        self.ticks_spin.setValue(default_colorbar_ticks(variable, cbar_type))
        self.ticks_spin.blockSignals(False)

        # Keep label side aligned with orientation when switching vertical <-> horizontal
        current_side = self.label_side_combo.currentText()
        if cbar_type == "vertical" and current_side in ("bottom", "top"):
            self.label_side_combo.setCurrentText("right")
        elif cbar_type == "horizontal" and current_side in ("left", "right"):
            self.label_side_combo.setCurrentText("bottom")
        self._schedule_preview()

    def _schedule_preview(self) -> None:
        if hasattr(self, "_preview_timer"):
            self._preview_timer.start()

    def refresh_preview(self) -> bool:
        """Render the current colorbar specification into the embedded live preview."""
        if not hasattr(self, "_preview_layout"):
            return False
        if self._preview_timer.isActive():
            self._preview_timer.stop()
        try:
            spec = self.current_spec()
            rotated_vertical = spec.colorbar_type == "vertical"
            rotated_side = spec.label_side
            if rotated_vertical:
                rotated_side = {
                    "right": "bottom",
                    "left": "top",
                }.get(spec.label_side.lower(), spec.label_side)
                preview_spec = replace(
                    spec,
                    colorbar_type="horizontal",
                    label_side=rotated_side,
                    figsize=2.8,
                )
            else:
                preview_spec = replace(
                    spec,
                    figsize=2.2 if spec.colorbar_type.startswith("polar") else 2.8,
                )
            fig = build_colorbar_figure(
                preview_spec, preview_bg=get_palette().bg_card
            )
            if rotated_vertical and fig.axes:
                ax_prev = fig.axes[0]
                va = "bottom" if rotated_side == "top" else "top"
                for lbl in ax_prev.get_xticklabels():
                    lbl.set_rotation(-90)
                    lbl.set_ha("center")
                    lbl.set_va(va)
            try:
                import warnings

                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    fig_dpi = float(fig.get_dpi() or 100.0)
                    preview_w = max(6.8, self.preview_frame.width() / fig_dpi)
                    preview_h = max(1.55, self.preview_frame.height() / fig_dpi)
                    fig.set_size_inches(preview_w, preview_h, forward=False)
                    fig.tight_layout(pad=0.35)
            except Exception:
                pass
        except Exception as exc:
            if self._preview_canvas is not None:
                self._preview_canvas.setVisible(False)
            self.preview_info_label.setText("Invalid settings")
            self.preview_error_label.setText(str(exc))
            self.preview_error_label.setVisible(True)
            return False

        vmin, vmax = spec.effective_range()
        type_summary = (
            "vertical (rotated preview)"
            if rotated_vertical
            else spec.colorbar_type
        )
        self.preview_info_label.setText(
            f"{spec.variable}  \u00b7  {type_summary}  \u00b7  "
            f"[{vmin:g}, {vmax:g}]  \u00b7  {spec.font_size} pt  \u00b7  {spec.resolution} DPI"
        )
        self.preview_error_label.setVisible(False)

        if self._preview_canvas is not None:
            self._preview_layout.removeWidget(self._preview_canvas)
            self._preview_canvas.deleteLater()
            self._preview_canvas = None

        canvas = FigureCanvasQTAgg(fig)
        canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        canvas.installEventFilter(self)
        self._preview_layout.addWidget(canvas)
        self._preview_canvas = canvas
        canvas.draw_idle()
        return True

    def reset_defaults(self) -> None:
        """Restore all controls to the PyPOLAR defaults."""
        self.variable_combo.blockSignals(True)
        self.variable_combo.setCurrentText("Rho")
        self.variable_combo.blockSignals(False)
        self._on_variable_changed("Rho")
        self.type_combo.blockSignals(True)
        self.type_combo.setCurrentText("horizontal")
        self.type_combo.blockSignals(False)
        self._on_type_changed("horizontal")
        self._last_theme_default_color = _default_axis_text_color()
        self.color_combo.setCurrentText(self._last_theme_default_color)
        self.label_side_combo.setCurrentText("bottom")
        self.tick_type_combo.setCurrentText("ticks inwards")
        self.colorblind_switch.setChecked(self._initial_colorblind)
        self.ticks_spin.setValue(default_colorbar_ticks("Rho", "horizontal"))
        self.aspect_spin.setValue(15)
        self.font_combo.setCurrentText("Nunito")
        self.font_style_combo.setCurrentText("bold")
        self.font_size_spin.setValue(18)
        self.extension_combo.setCurrentText(".pdf")
        self.resolution_combo.setCurrentText("150")
        self.refresh_preview()

    def current_spec(self) -> ColorbarSpec:
        """Collect current dialog inputs into a :class:`ColorbarSpec`."""
        try:
            dpi = max(36, int(float(self.resolution_combo.currentText().strip())))
        except ValueError:
            dpi = 150
        color_text = (
            self.color_combo.currentText().strip() or _default_axis_text_color()
        )
        vmin = float(self.vmin_spin.value())
        vmax = float(self.vmax_spin.value())
        if vmax <= vmin:
            raise ValueError("Maximum value must be strictly greater than minimum value.")

        cbar_type = self.type_combo.currentText()
        return ColorbarSpec(
            variable=self.variable_combo.currentText(),
            colorbar_type=cbar_type,
            color=color_text,
            label_side=self.label_side_combo.currentText(),
            tick_type=self.tick_type_combo.currentText(),
            colorblind=self.colorblind_switch.isChecked(),
            nbr_ticks=int(self.ticks_spin.value()),
            figsize=default_colorbar_figsize(cbar_type),
            aspect_ratio=int(self.aspect_spin.value()),
            font_size=int(self.font_size_spin.value()),
            font=self.font_combo.currentText(),
            font_style=self.font_style_combo.currentText(),
            save_extension=self.extension_combo.currentText(),
            resolution=dpi,
            value_range=(vmin, vmax),
        )

    def apply_theme_palette(self) -> None:
        """Refresh Live Preview, default axis color, and open colorbar windows to match the active theme."""
        new_default = _default_axis_text_color()
        if (
            self.color_combo.currentText().strip().lower()
            == self._last_theme_default_color
        ):
            self.color_combo.blockSignals(True)
            self.color_combo.setCurrentText(new_default)
            self.color_combo.blockSignals(False)
        self._last_theme_default_color = new_default

        self.refresh_preview()
        for win in list(self._open_windows):
            try:
                bg = _contrasting_preview_bg(win.spec.color)
                win.figure.set_facecolor(bg)
                win.figure.patch.set_facecolor(bg)
                for ax in win.figure.axes:
                    ax.set_facecolor(bg)
                win.canvas_widget.canvas.draw_idle()
            except RuntimeError:
                pass

    def show_colorbar(self) -> Optional[ColorbarFigureWindow]:
        """Build the colorbar figure and display it in a new figure window."""
        try:
            spec = self.current_spec()
            fig = build_colorbar_figure(
                spec, preview_bg=_contrasting_preview_bg(spec.color)
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Invalid Colorbar Settings",
                str(exc),
            )
            return None

        win = ColorbarFigureWindow(
            fig,
            spec,
            self.icons,
            initial_dir=self._current_initial_dir(),
            parent=self.parentWidget(),
        )
        self._open_windows.append(win)
        win.destroyed.connect(
            lambda _obj=None, w=win: self._open_windows.remove(w)
            if w in self._open_windows
            else None
        )
        if self._on_figure_created is not None:
            self._on_figure_created(win)
        win.show()
        win.raise_()
        win.activateWindow()
        return win

    def save_colorbar(self) -> Optional[Path]:
        """Build the colorbar figure and save it directly with transparent background."""
        try:
            spec = self.current_spec()
            fig = build_colorbar_figure(spec)
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Invalid Colorbar Settings",
                str(exc),
            )
            return None

        default_path = self._current_initial_dir() / spec.default_filename()
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Colorbar",
            str(default_path),
            _save_dialog_filter(spec.save_extension),
        )
        if not selected:
            return None
        dest = Path(selected)
        if not dest.suffix:
            dest = dest.with_suffix(spec.save_extension)
        try:
            return save_colorbar_figure(
                fig,
                dest,
                dpi=spec.resolution,
                transparent=True,
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Save Colorbar Failed",
                f"Could not save colorbar:\n{exc}",
            )
            return None

    def close_colorbar_windows(self) -> None:
        """Close all colorbar figure windows spawned by this dialog."""
        for win in list(self._open_windows):
            try:
                win.close()
            except RuntimeError:
                pass
        self._open_windows.clear()
