"""Live Fit Inspector mixin and Qt double-click filter for :class:`Polarimetry`."""

from __future__ import annotations

import math
import time
from typing import Any, List, Optional, Tuple

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backend_bases import MouseEvent
from PySide6.QtCore import QEvent, QObject, Qt

from pypolar.plotting.figures import (
    canvas_xy_to_pixel,
    extract_pixel_modulation,
)
from pypolar.theme import ORANGE
from pypolar.ui.fit_inspector import LiveFitInspectorDialog

_LIVE_CROSSHAIR_MIN_INTERVAL_S = 1.0 / 45.0


def _qt_event_to_axes_data(
    canvas: Any, ax: plt.Axes, event: Any
) -> Optional[Tuple[float, float]]:
    """Map a Qt ``QMouseEvent`` on ``canvas`` into ``(x, y)`` data coordinates on ``ax``."""
    try:
        pos = event.position() if hasattr(event, "position") else event.pos()
        if hasattr(canvas, "mouseEventCoords"):
            x_px, y_px = canvas.mouseEventCoords(pos)
        else:
            dpr = float(
                getattr(canvas, "device_pixel_ratio", 0.0)
                or (
                    canvas.devicePixelRatioF()
                    if hasattr(canvas, "devicePixelRatioF")
                    else 1.0
                )
                or 1.0
            )
            fig_h = float(canvas.figure.bbox.height)
            x_px = float(pos.x()) * dpr
            y_px = fig_h - float(pos.y()) * dpr
        if not ax.bbox.contains(x_px, y_px):
            return None
        x_data, y_data = ax.transData.inverted().transform((x_px, y_px))
        if not (np.isfinite(x_data) and np.isfinite(y_data)):
            return None
        return float(x_data), float(y_data)
    except Exception:
        return None


class _LiveFitCanvasEventFilter(QObject):
    """Qt-level double-click filter on Matplotlib canvases for reliable locking on macOS/Qt6."""

    def __init__(
        self,
        ax: plt.Axes,
        canvas: Any,
        on_double_click: Any,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._ax = ax
        self._canvas = canvas
        self._on_double_click = on_double_click

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if (
            obj is self._canvas
            and event.type() == QEvent.Type.MouseButtonDblClick
            and getattr(event, "button", lambda: None)() == Qt.MouseButton.LeftButton
        ):
            coords = _qt_event_to_axes_data(self._canvas, self._ax, event)
            if coords is not None:
                self._on_double_click(self._ax, self._canvas, coords[0], coords[1])
        return False


class LiveFitMixin:
    """Mixin implementing the floating Live Fit Inspector hooks on ``Polarimetry``."""

    def _sync_live_inspector_toggle_state(self, active: bool) -> None:
        if hasattr(self, "live_inspector_btn"):
            self.live_inspector_btn.blockSignals(True)
            self.live_inspector_btn.setChecked(active)
            self.live_inspector_btn.blockSignals(False)
        if hasattr(self, "_act_live_fit"):
            self._act_live_fit.blockSignals(True)
            self._act_live_fit.setChecked(active)
            self._act_live_fit.blockSignals(False)

    def _detach_live_inspector_hooks(self) -> None:
        for canvas, cid in self._live_fit_cids:
            try:
                canvas.mpl_disconnect(cid)
            except Exception:
                pass
        self._live_fit_cids.clear()
        for canvas, ev_filter in self._live_fit_event_filters:
            try:
                canvas.removeEventFilter(ev_filter)
            except Exception:
                pass
            try:
                ev_filter.deleteLater()
            except RuntimeError:
                pass
        self._live_fit_event_filters.clear()
        for canvas, vline, hline in list(self._live_fit_crosshairs.values()):
            for line in (vline, hline):
                try:
                    line.remove()
                except Exception:
                    pass
            try:
                canvas.draw_idle()
            except Exception:
                pass
        self._live_fit_crosshairs.clear()
        self._live_fit_last_click = None
        self._live_fit_locked_at = 0.0
        self._live_fit_last_hover_px = None
        self._live_fit_last_redraw_at = 0.0

    def _prune_live_inspector_figure(self, fig: Any) -> None:
        """Remove Live Fit Inspector hooks and crosshair handles for a closed ``fig``."""
        canvas = getattr(fig, "canvas", None)
        remaining_cids: List[Tuple[Any, int]] = []
        for c, cid in self._live_fit_cids:
            if canvas is not None and c is canvas:
                try:
                    c.mpl_disconnect(cid)
                except Exception:
                    pass
            else:
                remaining_cids.append((c, cid))
        self._live_fit_cids = remaining_cids

        remaining_filters: List[Tuple[Any, QObject]] = []
        for c, ev_filter in self._live_fit_event_filters:
            if canvas is not None and c is canvas:
                try:
                    c.removeEventFilter(ev_filter)
                except Exception:
                    pass
                try:
                    ev_filter.deleteLater()
                except RuntimeError:
                    pass
            else:
                remaining_filters.append((c, ev_filter))
        self._live_fit_event_filters = remaining_filters

        fig_ax_ids = {id(ax) for ax in getattr(fig, "axes", ())}
        for ax_id in list(self._live_fit_crosshairs.keys()):
            c, vline, hline = self._live_fit_crosshairs[ax_id]
            if ax_id in fig_ax_ids or (canvas is not None and c is canvas):
                for line in (vline, hline):
                    try:
                        line.remove()
                    except Exception:
                        pass
                self._live_fit_crosshairs.pop(ax_id, None)
        if (
            self._live_fit_last_click is not None
            and self._live_fit_last_click[0] in fig_ax_ids
        ):
            self._live_fit_last_click = None
        if (
            self._live_fit_last_hover_px is not None
            and self._live_fit_last_hover_px[0] in fig_ax_ids
        ):
            self._live_fit_last_hover_px = None
        if (
            self._live_fit_inspector is not None
            and self._live_fit_inspector.isVisible()
        ):
            self._update_status_bar()

    def _update_live_inspector_crosshair(
        self,
        ax: plt.Axes,
        x: float,
        y: float,
        *,
        locked: bool = False,
    ) -> None:
        """Position and style the live inspector crosshair on ``ax`` (hiding others)."""
        target_id = id(ax)
        color = ORANGE[0] if locked else "w"
        lw = 1.3 if locked else 1.0
        alpha = 0.95 if locked else 0.85

        for ax_id, (canvas, vline, hline) in list(self._live_fit_crosshairs.items()):
            try:
                if ax_id == target_id:
                    vline.set_data([x, x], ax.get_ylim())
                    hline.set_data(ax.get_xlim(), [y, y])
                    for line in (vline, hline):
                        line.set_color(color)
                        line.set_linewidth(lw)
                        line.set_alpha(alpha)
                        line.set_visible(True)
                    canvas.draw_idle()
                elif vline.get_visible() or hline.get_visible():
                    vline.set_visible(False)
                    hline.set_visible(False)
                    canvas.draw_idle()
            except RuntimeError:
                self._live_fit_crosshairs.pop(ax_id, None)

    def _hide_live_inspector_crosshair(self, ax: plt.Axes) -> None:
        ax_id = id(ax)
        entry = self._live_fit_crosshairs.get(ax_id)
        if entry is None:
            return
        canvas, vline, hline = entry
        if vline.get_visible() or hline.get_visible():
            vline.set_visible(False)
            hline.set_visible(False)
            try:
                canvas.draw_idle()
            except RuntimeError:
                self._live_fit_crosshairs.pop(ax_id, None)

    def _on_live_inspector_lock_changed(self, locked: bool) -> None:
        if not locked:
            self._live_fit_last_hover_px = None
        color = ORANGE[0] if locked else "w"
        lw = 1.3 if locked else 1.0
        alpha = 0.95 if locked else 0.85
        for ax_id, (canvas, vline, hline) in list(self._live_fit_crosshairs.items()):
            if vline.get_visible() or hline.get_visible():
                for line in (vline, hline):
                    line.set_color(color)
                    line.set_linewidth(lw)
                    line.set_alpha(alpha)
                try:
                    canvas.draw_idle()
                except RuntimeError:
                    self._live_fit_crosshairs.pop(ax_id, None)

    def _attach_live_inspector_hooks(self) -> int:
        """Bind hover, leave, crosshair, and click-lock hooks on open Composite figures."""
        self._detach_live_inspector_hooks()
        hooked = 0
        for fig in self._all_output_figures():
            if getattr(fig, "type", None) != "Composite" or not fig.axes:
                continue
            if hasattr(self, "datastack") and not self._is_target_figure(fig):
                continue
            ax = fig.axes[0]
            canvas = getattr(fig, "canvas", None)
            if canvas is None:
                continue
            vline = mpl.lines.Line2D(
                [], [], lw=1.0, color="w", alpha=0.85, zorder=15, visible=False
            )
            hline = mpl.lines.Line2D(
                [], [], lw=1.0, color="w", alpha=0.85, zorder=15, visible=False
            )
            ax.add_line(vline)
            ax.add_line(hline)
            self._live_fit_crosshairs[id(ax)] = (canvas, vline, hline)

            cid_move = canvas.mpl_connect(
                "motion_notify_event",
                lambda ev, a=ax, c=canvas: self._on_live_inspector_motion(ev, a, c),
            )
            cid_click = canvas.mpl_connect(
                "button_press_event",
                lambda ev, a=ax, c=canvas: self._on_live_inspector_click(ev, a, c),
            )
            cid_leave = canvas.mpl_connect(
                "axes_leave_event",
                lambda ev, a=ax: self._on_live_inspector_leave(ev, a),
            )
            cid_close = canvas.mpl_connect(
                "close_event",
                lambda _ev, f=fig: self._prune_live_inspector_figure(f),
            )
            self._live_fit_cids.append((canvas, cid_move))
            self._live_fit_cids.append((canvas, cid_click))
            self._live_fit_cids.append((canvas, cid_leave))
            self._live_fit_cids.append((canvas, cid_close))
            if hasattr(canvas, "installEventFilter"):
                ev_filter = _LiveFitCanvasEventFilter(
                    ax,
                    canvas,
                    self._lock_live_inspector_at,
                    parent=self,  # type: ignore[arg-type]
                )
                canvas.installEventFilter(ev_filter)
                self._live_fit_event_filters.append((canvas, ev_filter))
            hooked += 1
        return hooked

    def _update_live_inspector_availability(self, method: str) -> None:
        """Enable Live Fit Inspector only when the active method is ``1PF``."""
        enabled = method == "1PF"
        if hasattr(self, "live_inspector_btn"):
            self.live_inspector_btn.setEnabled(enabled)
        if hasattr(self, "_act_live_fit"):
            self._act_live_fit.setEnabled(enabled)
        if not enabled:
            self.toggle_live_fit_inspector(False)

    def toggle_live_fit_inspector(self, checked: Optional[bool] = None) -> None:
        """Show or hide the floating Live Fit Inspector and bind Composite hover hooks."""
        currently_open = (
            self._live_fit_inspector is not None
            and self._live_fit_inspector.isVisible()
        )
        target_open = (not currently_open) if checked is None else bool(checked)
        if target_open and self.method_combo.currentText() != "1PF":
            self._sync_live_inspector_toggle_state(False)
            return
        if not target_open:
            self._detach_live_inspector_hooks()
            if self._live_fit_inspector is not None:
                self._live_fit_inspector.blockSignals(True)
                self._live_fit_inspector.close()
                self._live_fit_inspector.blockSignals(False)
            self._sync_live_inspector_toggle_state(False)
            self._update_status_bar()
            return

        if self._live_fit_inspector is None:
            self._live_fit_inspector = LiveFitInspectorDialog(
                self.icons,
                parent=self,  # type: ignore[arg-type]
            )
            self._live_fit_inspector.closed.connect(self._on_live_inspector_closed)
            self._live_fit_inspector.lock_switch.toggled.connect(
                self._on_live_inspector_lock_changed
            )

        self._live_fit_inspector.apply_theme_palette()
        hooked = self._attach_live_inspector_hooks()
        if hooked == 0:
            self._live_fit_inspector.clear_display(
                "Open a Composite figure (Run Analysis) and hover over it to inspect I(\u03B1) vs. fit"
            )
        self._live_fit_inspector.show()
        self._live_fit_inspector.raise_()
        self._sync_live_inspector_toggle_state(True)
        self._update_status_bar()

    def _on_live_inspector_closed(self) -> None:
        if self._live_fit_inspector is not None:
            self._live_fit_inspector.hide()
        self._detach_live_inspector_hooks()
        self._sync_live_inspector_toggle_state(False)
        self._update_status_bar()

    def _extract_hover_modulation(
        self, x_disp: float, y_disp: float
    ) -> Tuple[Tuple[int, int], Any]:
        fig_rot = float(self.figure_rotation_spin.value())
        ix, iy = canvas_xy_to_pixel(
            x_disp,
            y_disp,
            self.datastack.width,
            self.datastack.height,
            figure_rotation=fig_rot,
        )
        data = extract_pixel_modulation(
            self.datastack,
            ix,
            iy,
            polar_dir=self.polar_dir_value,
            offset_angle=float(self.offset_angle_spin.value()),
            figure_rotation=fig_rot,
        )
        return (ix, iy), data

    def _on_live_inspector_leave(self, event: Any, ax: plt.Axes) -> None:
        if (
            self._live_fit_inspector is None
            or not self._live_fit_inspector.isVisible()
            or self._live_fit_inspector.is_locked
            or getattr(event, "inaxes", None) not in (ax, None)
        ):
            return
        self._live_fit_last_hover_px = None
        self._hide_live_inspector_crosshair(ax)

    @staticmethod
    def _is_canvas_nav_mode_active(canvas: Any) -> bool:
        """Return ``True`` when the figure toolbar has Zoom or Pan active."""
        if canvas is None:
            return False
        toolbars = []
        tb = getattr(canvas, "toolbar", None)
        if tb is not None:
            toolbars.append(tb)
        mgr_tb = getattr(getattr(canvas, "manager", None), "toolbar", None)
        if mgr_tb is not None and mgr_tb is not tb:
            toolbars.append(mgr_tb)
        for toolbar in toolbars:
            mode = getattr(toolbar, "mode", None)
            if mode is not None:
                mode_name = getattr(mode, "name", None)
                if mode_name is not None:
                    if str(mode_name).upper() != "NONE":
                        return True
                elif isinstance(mode, str):
                    if mode.strip() and mode.strip().upper() != "NONE":
                        return True
                elif bool(mode):
                    return True
            actions = getattr(toolbar, "_actions", None) or {}
            for key in ("zoom", "pan"):
                act = actions.get(key)
                if act is not None and callable(getattr(act, "isChecked", None)):
                    try:
                        if act.isChecked():
                            return True
                    except RuntimeError:
                        pass
        return False

    def _lock_live_inspector_at(
        self, ax: plt.Axes, canvas: Any, x_disp: float, y_disp: float
    ) -> bool:
        """Lock the Live Fit Inspector onto ``(x_disp, y_disp)`` on ``ax`` if valid."""
        if (
            self._live_fit_inspector is None
            or not self._live_fit_inspector.isVisible()
            or self._cid1 is not None
            or not hasattr(self, "datastack")
            or self._is_canvas_nav_mode_active(canvas)
        ):
            return False
        cursor_xy, data = self._extract_hover_modulation(x_disp, y_disp)
        self._live_fit_last_click = None
        self._live_fit_last_hover_px = (id(ax), cursor_xy[0], cursor_xy[1])
        self._live_fit_last_redraw_at = time.monotonic()
        if data is None:
            self._live_fit_inspector.lock_switch.setChecked(False)
            self._live_fit_inspector.update_pixel(
                None, cursor_xy=cursor_xy, force=True
            )
            self._update_live_inspector_crosshair(ax, x_disp, y_disp, locked=False)
            return False
        self._live_fit_inspector.update_pixel(data, cursor_xy=cursor_xy, force=True)
        self._live_fit_inspector.lock_switch.setChecked(True)
        self._live_fit_locked_at = time.monotonic()
        self._update_live_inspector_crosshair(ax, x_disp, y_disp, locked=True)
        return True

    def _on_live_inspector_motion(
        self, event: MouseEvent, ax: plt.Axes, canvas: Any = None
    ) -> None:
        if (
            self._live_fit_inspector is None
            or not self._live_fit_inspector.isVisible()
            or self._live_fit_inspector.is_locked
            or self._cid1 is not None
            or not hasattr(self, "datastack")
            or event.inaxes != ax
            or event.xdata is None
            or event.ydata is None
        ):
            return
        target_canvas = (
            canvas
            if canvas is not None
            else getattr(getattr(ax, "figure", None), "canvas", None)
        )
        if self._is_canvas_nav_mode_active(target_canvas):
            self._live_fit_last_hover_px = None
            self._hide_live_inspector_crosshair(ax)
            return
        x_disp, y_disp = float(event.xdata), float(event.ydata)
        fig_rot = float(self.figure_rotation_spin.value())
        ix, iy = canvas_xy_to_pixel(
            x_disp,
            y_disp,
            self.datastack.width,
            self.datastack.height,
            figure_rotation=fig_rot,
        )
        hover_key = (id(ax), ix, iy)
        now = time.monotonic()
        same_pixel = hover_key == self._live_fit_last_hover_px
        if same_pixel:
            # Skip redundant modulation extraction and throttle sub-pixel crosshair redraws
            if (now - self._live_fit_last_redraw_at) < _LIVE_CROSSHAIR_MIN_INTERVAL_S:
                return
            self._live_fit_last_redraw_at = now
            self._update_live_inspector_crosshair(ax, x_disp, y_disp, locked=False)
            return

        self._live_fit_last_hover_px = hover_key
        self._live_fit_last_redraw_at = now
        self._update_live_inspector_crosshair(ax, x_disp, y_disp, locked=False)
        data = extract_pixel_modulation(
            self.datastack,
            ix,
            iy,
            polar_dir=self.polar_dir_value,
            offset_angle=float(self.offset_angle_spin.value()),
            figure_rotation=fig_rot,
        )
        self._live_fit_inspector.update_pixel(data, cursor_xy=(ix, iy))

    def _on_live_inspector_click(
        self, event: MouseEvent, ax: plt.Axes, canvas: Any
    ) -> None:
        if (
            self._live_fit_inspector is None
            or not self._live_fit_inspector.isVisible()
            or self._cid1 is not None
            or not hasattr(self, "datastack")
            or event.button != 1
            or event.inaxes != ax
            or event.xdata is None
            or event.ydata is None
        ):
            return
        if self._is_canvas_nav_mode_active(canvas):
            return
        now = time.monotonic()
        x_disp, y_disp = float(event.xdata), float(event.ydata)
        is_double_click = bool(getattr(event, "dblclick", False))
        if not is_double_click and self._live_fit_last_click is not None:
            last_ax_id, last_t, last_x, last_y = self._live_fit_last_click
            x0, x1 = ax.get_xlim()
            y0, y1 = ax.get_ylim()
            tol = max(6.0, 0.05 * max(abs(x1 - x0), abs(y1 - y0)))
            if (
                last_ax_id == id(ax)
                and (now - last_t) <= 1.0
                and math.hypot(x_disp - last_x, y_disp - last_y) <= tol
            ):
                is_double_click = True

        if is_double_click:
            self._lock_live_inspector_at(ax, canvas, x_disp, y_disp)
            return

        # Ignore a trailing press right after Qt double-click locked the inspector
        if (
            self._live_fit_inspector.is_locked
            and (now - self._live_fit_locked_at) < 0.35
        ):
            return

        self._live_fit_last_click = (id(ax), now, x_disp, y_disp)
        if self._live_fit_inspector.is_locked:
            cursor_xy, data = self._extract_hover_modulation(x_disp, y_disp)
            self._live_fit_last_hover_px = (id(ax), cursor_xy[0], cursor_xy[1])
            self._live_fit_last_redraw_at = now
            self._live_fit_inspector.lock_switch.setChecked(False)
            self._update_live_inspector_crosshair(ax, x_disp, y_disp, locked=False)
            self._live_fit_inspector.update_pixel(
                data, cursor_xy=cursor_xy, force=True
            )
