"""Floating live-hover modulation curve inspector for Composite polarimetry maps."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Tuple

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pypolar.plotting.figures import PixelModulationData
from pypolar.plotting.toolbar import save_canvas_figure
from pypolar.theme import get_palette
from pypolar.ui.widgets import (
    IconRegistry,
    ToggleSwitch,
    apply_uniform_icon_spacing,
    install_close_shortcut,
)

_ALPHA_XLABEL = r"Polarization angle $\alpha$ ($^\circ$)"


class LiveFitInspectorDialog(QDialog):
    """Floating non-modal inspector updating ``I(alpha)`` vs. fit live on cursor hover."""

    closed = Signal()

    def __init__(
        self,
        icons: IconRegistry,
        *,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._icons = icons
        self._current_data: Optional[PixelModulationData] = None
        self._last_pixel: Optional[Tuple[int, int]] = None

        self.setWindowTitle("PyPOLAR Live Fit Inspector")
        install_close_shortcut(self)
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.resize(740, 620)
        self.setMinimumSize(600, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Top header: title + Residuals switch + Lock switch
        hdr = QHBoxLayout()
        hdr.setSpacing(10)

        self.coord_label = QLabel(
            "Hover any Composite figure to inspect I(\u03B1) vs. fit", self
        )
        self.coord_label.setObjectName("CardTitle")
        hdr.addWidget(self.coord_label, stretch=1)

        res_lbl = QLabel("Residuals", self)
        res_lbl.setObjectName("MutedLabel")
        hdr.addWidget(res_lbl)

        self.residuals_switch = ToggleSwitch(self)
        self.residuals_switch.setChecked(True)
        self.residuals_switch.setToolTip(
            "Show or hide the fit residuals panel with \u00B12\u221AI_fit bounds"
        )
        self.residuals_switch.toggled.connect(self._on_residuals_toggled)
        hdr.addWidget(self.residuals_switch)

        hdr.addSpacing(6)

        lock_lbl = QLabel("Lock", self)
        lock_lbl.setObjectName("MutedLabel")
        hdr.addWidget(lock_lbl)

        self.lock_switch = ToggleSwitch(self)
        self.lock_switch.setChecked(False)
        self.lock_switch.setToolTip(
            "Freeze the current pixel curve (double-click any pixel on a Composite figure to lock; single-click to unlock)"
        )
        self.lock_switch.toggled.connect(self._on_lock_toggled)
        hdr.addWidget(self.lock_switch)
        root.addLayout(hdr)

        # Compact parameter & goodness-of-fit readout strip
        self.metrics_label = QLabel(
            "Double-click a pixel on a Composite figure to lock (single-click to unlock).",
            self,
        )
        self.metrics_label.setObjectName("MutedLabel")
        self.metrics_label.setWordWrap(True)
        self.metrics_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        root.addWidget(self.metrics_label)

        # Pre-allocated Matplotlib canvas for fast hover updates (no axes rebuild)
        self._plot_frame = QFrame(self)
        self._plot_frame.setObjectName("LiveFitCanvasFrame")
        frame_layout = QVBoxLayout(self._plot_frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)

        self.figure = Figure(figsize=(7.0, 4.8))
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        frame_layout.addWidget(self.canvas)
        root.addWidget(self._plot_frame, stretch=1)

        self._ax_signal = self.figure.add_subplot(2, 1, 1)
        self._ax_resid = self.figure.add_subplot(2, 1, 2, sharex=self._ax_signal)

        (self._line_meas,) = self._ax_signal.plot(
            [], [], marker="o", markersize=4.5, linestyle="none", label="Measured"
        )
        (self._line_fit,) = self._ax_signal.plot(
            [], [], linestyle="-", linewidth=2.0, label="Fit"
        )
        (self._line_res,) = self._ax_resid.plot(
            [], [], marker="+", markersize=6.0, linestyle="none", label="Residuals"
        )
        (self._line_sig_hi,) = self._ax_resid.plot(
            [], [], linestyle="--", linewidth=1.3, label=r"$\pm 2\sqrt{I_{\mathrm{fit}}}$"
        )
        (self._line_sig_lo,) = self._ax_resid.plot(
            [], [], linestyle="--", linewidth=1.3
        )
        self._zero_line = self._ax_resid.axhline(0.0, linewidth=0.9, alpha=0.55)

        self.apply_theme_palette()
        self._update_axes_layout()

        # Bottom action bar
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.save_btn = QPushButton("Save", self)
        self.save_btn.setIcon(icons.get("save", size=18))
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setEnabled(False)
        self.save_btn.setToolTip("Save the current fit figure")
        self.save_btn.clicked.connect(self.save_figure)
        btn_row.addWidget(self.save_btn)

        btn_row.addStretch(1)

        close_btn = QPushButton("Close", self)
        close_btn.setIcon(icons.get("close", size=18))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

        apply_uniform_icon_spacing(self)

    @property
    def current_data(self) -> Optional[PixelModulationData]:
        """Most recently plotted :class:`PixelModulationData`, or ``None``."""
        return self._current_data

    @property
    def is_locked(self) -> bool:
        """Whether live hover updates are paused on the currently pinned pixel."""
        return self.lock_switch.isChecked()

    def apply_theme_palette(self) -> None:
        """Style the embedded Matplotlib figure to match the active Dark/Light theme."""
        p = get_palette()
        self.figure.set_facecolor(p.bg_card)
        for ax in (self._ax_signal, self._ax_resid):
            ax.set_facecolor(p.figure_bg)
            ax.tick_params(colors=p.text_secondary, labelsize=9.5)
            ax.xaxis.label.set_color(p.text_primary)
            ax.yaxis.label.set_color(p.text_primary)
            for spine in ax.spines.values():
                spine.set_edgecolor(p.border_color)
            ax.grid(True, color=p.border_color, alpha=0.35, linestyle=":")

        self._line_meas.set_color(p.blue[0])
        self._line_fit.set_color(p.orange[0])
        self._line_res.set_color(p.blue[0])
        self._line_sig_hi.set_color(p.orange[0])
        self._line_sig_lo.set_color(p.orange[0])
        self._zero_line.set_color(p.text_secondary)

        self._ax_signal.set_ylabel("Counts", fontsize=10.5)
        self._ax_resid.set_ylabel("Residuals", fontsize=10.5)
        self._ax_resid.set_xlabel(_ALPHA_XLABEL, fontsize=10.5)

        for ax, ncol in ((self._ax_signal, 2), (self._ax_resid, 2)):
            leg = ax.legend(
                loc="upper right",
                ncol=ncol,
                frameon=True,
                fontsize=8.5,
                facecolor=p.bg_card,
                edgecolor=p.border_color,
            )
            for text in leg.get_texts():
                text.set_color(p.text_primary)
        self.canvas.draw_idle()

    def _update_axes_layout(self) -> None:
        show_res = self.residuals_switch.isChecked()
        self._ax_resid.set_visible(show_res)
        if show_res:
            self._ax_signal.set_position([0.14, 0.50, 0.82, 0.44])
            self._ax_resid.set_position([0.14, 0.14, 0.82, 0.28])
            self._ax_signal.set_xlabel("")
            self._ax_signal.tick_params(labelbottom=False)
            self._ax_resid.set_xlabel(_ALPHA_XLABEL, fontsize=10.5)
        else:
            self._ax_signal.set_position([0.14, 0.15, 0.82, 0.79])
            self._ax_signal.set_xlabel(_ALPHA_XLABEL, fontsize=10.5)
            self._ax_signal.tick_params(labelbottom=True)
        self.canvas.draw_idle()

    def _on_residuals_toggled(self, _checked: bool) -> None:
        self._update_axes_layout()

    def _on_lock_toggled(self, locked: bool) -> None:
        if self._current_data is not None:
            self._refresh_header_labels(self._current_data, locked=locked)

    def toggle_lock(self) -> bool:
        """Toggle pixel lock state and return the new locked value."""
        new_state = not self.lock_switch.isChecked()
        self.lock_switch.setChecked(new_state)
        return new_state

    def _refresh_header_labels(
        self, data: PixelModulationData, *, locked: bool
    ) -> None:
        lock_tag = "   [LOCKED]" if locked else ""
        stem_prefix = f"{data.stem}  \u00B7  " if data.stem else ""
        self.coord_label.setText(
            f"{stem_prefix}Pixel ({data.x}, {data.y}){lock_tag}"
        )
        parts = [
            f"{sym} = {val:.2f}{unit}"
            for _name, sym, val, unit in data.var_values
            if np.isfinite(val)
        ]
        if np.isfinite(data.chi2):
            parts.append(f"\u03C7\u00B2 = {data.chi2:.2f}")
        if np.isfinite(data.r_squared):
            parts.append(f"R\u00B2 = {data.r_squared:.3f}")
        parts.append(f"I = {data.intensity_str}")
        self.metrics_label.setText("   \u00B7   ".join(parts))

    def update_pixel(
        self,
        data: Optional[PixelModulationData],
        *,
        cursor_xy: Optional[Tuple[int, int]] = None,
        force: bool = False,
    ) -> bool:
        """Update the live plot with ``data`` (no-op while locked unless ``force=True``)."""
        if self.lock_switch.isChecked() and not force:
            return False

        if data is None:
            already_empty = (
                self._current_data is None
                and cursor_xy is not None
                and cursor_xy == self._last_pixel
                and not force
            )
            if already_empty:
                return False
            self._current_data = None
            self._last_pixel = cursor_xy
            self.save_btn.setEnabled(False)
            if cursor_xy is not None:
                self.coord_label.setText(
                    f"Pixel ({cursor_xy[0]}, {cursor_xy[1]}) \u2014 NaN / no fit"
                )
            else:
                self.coord_label.setText("No valid pixel (NaN / masked)")
            self.metrics_label.setText(
                "No fit available at this pixel (NaN / masked)."
            )
            for line in (
                self._line_meas,
                self._line_fit,
                self._line_res,
                self._line_sig_hi,
                self._line_sig_lo,
            ):
                line.set_data([], [])
            self.canvas.draw_idle()
            return False

        pixel_key = (data.x, data.y)
        if not force and pixel_key == self._last_pixel and self._current_data is not None:
            return False

        self._last_pixel = pixel_key
        self._current_data = data
        self.save_btn.setEnabled(True)
        self._refresh_header_labels(data, locked=self.lock_switch.isChecked())

        # Sort by angle for clean monotonic line rendering regardless of CW / CCW
        order = np.argsort(data.angles_deg)
        x_vals = data.angles_deg[order]
        y_meas = data.signal[order]
        y_fit = data.signal_fit[order]
        y_res = data.residuals[order]
        y_sig = data.sigma_band[order]

        self._line_meas.set_data(x_vals, y_meas)
        self._line_fit.set_data(x_vals, y_fit)
        self._line_res.set_data(x_vals, y_res)
        self._line_sig_hi.set_data(x_vals, y_sig)
        self._line_sig_lo.set_data(x_vals, -y_sig)

        if x_vals.size >= 2:
            x_min, x_max = float(x_vals[0]), float(x_vals[-1])
            pad = max(1.0, 0.03 * (x_max - x_min))
            self._ax_signal.set_xlim(x_min - pad, x_max + pad)
        elif x_vals.size == 1:
            self._ax_signal.set_xlim(float(x_vals[0]) - 10.0, float(x_vals[0]) + 10.0)

        y_all = np.concatenate((y_meas, y_fit))
        y_finite = y_all[np.isfinite(y_all)]
        if y_finite.size:
            y_lo, y_hi = float(np.min(y_finite)), float(np.max(y_finite))
            y_span = max(1.0, y_hi - y_lo)
            self._ax_signal.set_ylim(y_lo - 0.10 * y_span, y_hi + 0.14 * y_span)
        else:
            self._ax_signal.set_ylim(0.0, 1.0)

        r_all = np.concatenate((y_res, y_sig)) if y_res.size else np.array([], dtype=float)
        r_finite = r_all[np.isfinite(r_all)]
        r_max = float(np.max(np.abs(r_finite))) if r_finite.size else 1.0
        r_lim = max(1.0, 1.18 * r_max)
        self._ax_resid.set_ylim(-r_lim, r_lim)

        self.canvas.draw_idle()
        return True

    def clear_display(self, message: Optional[str] = None) -> None:
        """Reset curves and readout when switching stacks or closing figures."""
        self._current_data = None
        self._last_pixel = None
        self.save_btn.setEnabled(False)
        self.lock_switch.setChecked(False)
        self.coord_label.setText(
            message or "Hover any Composite figure to inspect I(\u03B1) vs. fit"
        )
        self.metrics_label.setText(
            "Double-click a pixel on a Composite figure to lock (single-click to unlock)."
        )
        for line in (
            self._line_meas,
            self._line_fit,
            self._line_res,
            self._line_sig_hi,
            self._line_sig_lo,
        ):
            line.set_data([], [])
        self.canvas.draw_idle()

    def save_figure(self) -> Optional[Path]:
        """Save the embedded fit figure using the navigation toolbar save dialog."""
        default_ext = self.canvas.get_default_filetype()
        default_name: Optional[str] = None
        if self._current_data is not None:
            stem = self._current_data.stem or "fit"
            default_name = (
                f"{stem}_fit_x{self._current_data.x}_y{self._current_data.y}.{default_ext}"
            )
        return save_canvas_figure(
            self.canvas,
            self,
            title="Save Live Fit Figure",
            default_filename=default_name,
            savefig_kwargs={"facecolor": self.figure.get_facecolor()},
        )

    def closeEvent(self, event: Any) -> None:
        super().closeEvent(event)
        self.hide()
        self.closed.emit()
