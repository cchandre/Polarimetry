"""Live output-figure controls, docking, and `.pyfig` opening mixin for :class:`Polarimetry`."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, List

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import _pylab_helpers
from mpl_toolkits.axes_grid1 import make_axes_locatable

from pypolar.core.models import COLORWHEEL_TOKEN, Variable, resolve_colormap
from pypolar.io.pyfig import build_figure_from_pyfig_spec, load_pyfig_payload
from pypolar.plotting.figures import (
    apply_figure_theme,
    apply_scale_bar,
    build_sticks_collection,
    update_histogram_bins_on_figures,
)
from pypolar.plotting.toolbar import PyPOLARCanvasWidget
from pypolar.theme import ORANGE, get_palette
from pypolar.ui.results_panel import UndockedFigureWindow
from pypolar.ui.widgets import prompt_action

logger = logging.getLogger(__name__)


class FigureActionsMixin:
    """Mixin implementing output figure docking, live visual toggles, and `.pyfig` loading."""

    def _on_figure_undocked(
        self, fig: Any, canvas_widget: PyPOLARCanvasWidget, title: str
    ) -> UndockedFigureWindow:
        """Host an undocked figure in a live standalone window tracked by PyPOLAR."""
        win = UndockedFigureWindow(
            fig,
            canvas_widget,
            title,
            icons=self.icons,
            on_redock=self._on_figure_redocked,
        )
        win.closed.connect(self._on_undocked_window_closed)
        win.activated.connect(self._on_undocked_window_activated)
        self._undocked_figure_windows.append(win)
        self._last_active_undocked_window = win
        win.show()
        win.raise_()
        win.activateWindow()
        self._update_status_bar(f"Undocked '{title}'")
        return win

    def _on_undocked_window_activated(self, win: UndockedFigureWindow) -> None:
        if win in self._undocked_figure_windows:
            self._last_active_undocked_window = win

    def _on_figure_redocked(self, win: UndockedFigureWindow) -> None:
        """Return an undocked figure and its live canvas back into the Figures tab."""
        if win in self._undocked_figure_windows:
            self._undocked_figure_windows.remove(win)
        if getattr(self, "_last_active_undocked_window", None) is win:
            self._last_active_undocked_window = (
                self._undocked_figure_windows[-1]
                if self._undocked_figure_windows
                else None
            )
        if not self.dock_figures_checkbox.isChecked():
            self.dock_figures_checkbox.setChecked(True)
        elif self.docked_figures_widget is None:
            self._sync_figures_tab(True)
        if self.docked_figures_widget is not None:
            self.docked_figures_widget.add_figure(
                win.figure, win.title, canvas_widget=win.canvas_widget
            )
            self.tabs.setCurrentWidget(self.docked_figures_widget)
        self._update_status_bar(f"Redocked '{win.title}'")

    def _on_undocked_window_closed(self, win: UndockedFigureWindow) -> None:
        if win in self._undocked_figure_windows:
            self._undocked_figure_windows.remove(win)
        if getattr(self, "_last_active_undocked_window", None) is win:
            self._last_active_undocked_window = (
                self._undocked_figure_windows[-1]
                if self._undocked_figure_windows
                else None
            )
        if getattr(win, "was_redocked", False):
            return
        self.figure_links.unregister_figure(win.figure)
        self._prune_live_inspector_figure(win.figure)

    def close_all_figures(self) -> None:
        self._detach_live_inspector_hooks()
        plt.close("all")
        if self.docked_figures_widget is not None:
            self.docked_figures_widget.clear_figures()
        for win in list(self._undocked_figure_windows):
            try:
                win.close()
            except RuntimeError:
                pass
        self._undocked_figure_windows.clear()
        self._last_active_undocked_window = None
        if self._colorbar_dialog is not None:
            self._colorbar_dialog.close_colorbar_windows()
        if self._live_fit_inspector is not None:
            self._live_fit_inspector.clear_display()
        self.figure_links.clear()

    def _all_output_figures(self) -> List[Any]:
        seen: set[int] = set()
        figs: List[Any] = []
        candidates: List[Any] = [
            mgr.canvas.figure
            for mgr in _pylab_helpers.Gcf.get_all_fig_managers()
            if getattr(mgr, "canvas", None) is not None
        ]
        if self.docked_figures_widget is not None:
            candidates.extend(self.docked_figures_widget.figures)
        candidates.extend(win.figure for win in self._undocked_figure_windows)
        for fig in candidates:
            fid = id(fig)
            if fid not in seen:
                seen.add(fid)
                figs.append(fig)
        return figs

    @staticmethod
    def _figure_title(fig: Any) -> str:
        docked_title = getattr(fig, "docked_title", None)
        if docked_title:
            return str(docked_title)
        mgr = getattr(getattr(fig, "canvas", None), "manager", None)
        return mgr.get_window_title() if mgr is not None else ""

    def _is_target_figure(self, fig: Any) -> bool:
        title = self._figure_title(fig)
        return (
            hasattr(self, "datastack") and self.datastack.stem in title
        ) or self.open_mode == "Open figure"

    def add_axes_on_all_figures(self) -> None:
        show_axes = self.add_axes_checkbox.isChecked()
        for fig in self._all_output_figures():
            if not getattr(fig, "axes", None):
                continue
            fig_type = getattr(fig, "type", None)
            if not self._is_target_figure(fig):
                continue
            if fig_type in ("Composite", "Sticks", "Intensity"):
                fig.axes[0].axis(show_axes)
                fig.canvas.draw_idle()
            elif fig_type == "Histogram":
                p = get_palette(self.theme_mode)
                fig.axes[0]._pypolar_show_axes = show_axes  # type: ignore[attr-defined]
                fig.axes[0].tick_params(
                    colors=p.text_primary,
                    labelcolor=p.text_primary if show_axes else p.figure_bg,
                )
                fig.canvas.draw_idle()
            spec = getattr(fig, "_pypolar_spec", None)
            if spec is not None:
                spec.options["show_axes"] = show_axes

    def colorbar_on_all_figures(self) -> None:
        show_cb = self.colorbar_checkbox.isChecked()
        for fig in self._all_output_figures():
            if not getattr(fig, "axes", None):
                continue
            fig_type = getattr(fig, "type", None)
            if fig_type not in ("Composite", "Sticks", "Intensity"):
                continue
            if not self._is_target_figure(fig):
                continue
            spec = getattr(fig, "_pypolar_spec", None)
            if show_cb:
                if len(fig.axes) < 2:
                    has_contours = hasattr(self, "edge_contours") or bool(
                        getattr(spec, "edge_contours", None)
                    )
                    if fig_type == "Composite" and len(fig.axes[0].images) >= 2:
                        cax = make_axes_locatable(fig.axes[0]).append_axes(
                            "right", size="7%", pad="2%"
                        )
                        fig.colorbar(fig.axes[0].images[1], cax=cax)
                    elif (
                        fig_type == "Sticks"
                        or (fig_type == "Intensity" and has_contours)
                    ) and fig.axes[0].collections:
                        cax = make_axes_locatable(fig.axes[0]).append_axes(
                            "right", size="7%", pad="2%"
                        )
                        fig.colorbar(fig.axes[0].collections[0], cax=cax)
                    apply_figure_theme(fig, self.theme_mode)
            elif len(fig.axes) >= 2:
                fig.axes[1].remove()
            if spec is not None:
                spec.options["show_colorbar"] = show_cb
            fig.canvas.draw_idle()

    def _on_scale_bar_toggled(self, checked: bool) -> None:
        self.scale_bar_length_spin.setEnabled(checked)
        self.scale_bar_loc_combo.setEnabled(checked)
        self.scale_bar_color_combo.setEnabled(checked)
        self.scale_bar_on_all_figures()
        if checked and self.pixel_size_spin.value() <= 0:
            self._update_status_bar(
                "Scale bar enabled — enter pixel size in px (nm) on the Intensity tab to display calibrated scale bars."
            )

    def _update_intensity_tab_scale_bar(self, *, redraw: bool = True) -> None:
        if not (hasattr(self, "intensity_axis") and hasattr(self, "scale_bar_checkbox")):
            return
        opts = self._current_plot_options()
        has_image = hasattr(self, "stack") or hasattr(self, "datastack")
        apply_scale_bar(
            self.intensity_axis,
            show=bool(opts.show_scale_bar and has_image),
            pixel_size_nm=opts.pixel_size_nm,
            length_um=opts.scale_bar_length_um,
            location=opts.scale_bar_location,
            color=opts.scale_bar_color,
        )
        if redraw and hasattr(self, "intensity_canvas_widget"):
            self.intensity_canvas_widget.canvas.draw_idle()

    def scale_bar_on_all_figures(self, *_args: Any) -> None:
        if not hasattr(self, "scale_bar_checkbox"):
            return
        opts = self._current_plot_options()
        self._update_intensity_tab_scale_bar(redraw=True)
        for fig in self._all_output_figures():
            fig_type = getattr(fig, "type", None)
            if fig_type not in ("Composite", "Sticks", "Intensity") or not fig.axes:
                continue
            if not self._is_target_figure(fig):
                continue
            spec = getattr(fig, "_pypolar_spec", None)
            px_nm = opts.pixel_size_nm
            if px_nm <= 0 and spec is not None:
                px_nm = float(spec.options.get("pixel_size_nm", 0.0) or 0.0)
            apply_scale_bar(
                fig.axes[0],
                show=opts.show_scale_bar,
                pixel_size_nm=px_nm,
                length_um=opts.scale_bar_length_um,
                location=opts.scale_bar_location,
                color=opts.scale_bar_color,
            )
            if spec is not None:
                spec.options["show_scale_bar"] = bool(opts.show_scale_bar)
                spec.options["pixel_size_nm"] = float(px_nm)
                spec.options["scale_bar_length_um"] = float(opts.scale_bar_length_um)
                spec.options["scale_bar_location"] = str(opts.scale_bar_location)
                spec.options["scale_bar_color"] = str(opts.scale_bar_color)
            fig.canvas.draw_idle()

    def _refresh_variable_swatches(self) -> None:
        cb_flag = self.colorblind_checkbox.isChecked()
        for swatch, pair in getattr(self, "variable_swatches", ()):
            swatch.set_colormap(pair[1] if cb_flag else pair[0])

    def colorblind_on_all_figures(self) -> None:
        cb_flag = self.colorblind_checkbox.isChecked()
        self._refresh_variable_swatches()
        for fig in self._all_output_figures():
            if not getattr(fig, "axes", None):
                continue
            title = self._figure_title(fig)
            fig_type = getattr(fig, "type", None)
            spec = getattr(fig, "_pypolar_spec", None)
            if self._is_target_figure(fig):
                var_name = getattr(fig, "var", "") or ""
                var = (
                    self.datastack.get_var(var_name)
                    if hasattr(self, "datastack") and self.datastack.stem in title
                    else None
                )
                if var is None and var_name:
                    var = Variable(var_name)
                cmap = var.get_colormap(cb_flag) if var is not None else None
                has_contours = hasattr(self, "edge_contours") or bool(
                    getattr(spec, "edge_contours", None)
                )
                if (
                    fig_type == "Composite"
                    and cmap is not None
                    and len(fig.axes[0].images) >= 2
                ):
                    fig.axes[0].images[1].set_cmap(cmap)
                elif (
                    fig_type == "Sticks"
                    or (fig_type == "Intensity" and has_contours)
                ) and fig.axes[0].collections:
                    target_cmap = (
                        cmap
                        if cmap is not None
                        else (resolve_colormap(COLORWHEEL_TOKEN) if cb_flag else "hsv")
                    )
                    for coll in fig.axes[0].collections:
                        coll.set_cmap(target_cmap)
                    first_coll = fig.axes[0].collections[0]
                    for ax_ in fig.canvas.figure.get_axes():
                        if hasattr(ax_, "_colorbar"):
                            ax_._colorbar.update_normal(first_coll)
                elif fig_type == "Histogram" and cmap is not None:
                    ax = fig.axes[0]
                    vmin, vmax = (
                        np.rad2deg(ax.get_xlim())
                        if ax.name == "polar"
                        else ax.get_xlim()
                    )
                    vmin_, vmax_ = (
                        (0.0, 180.0)
                        if var is not None and var.name.startswith("Rho")
                        else (vmin, vmax)
                    )
                    norm = mpl.colors.Normalize(vmin=vmin_, vmax=vmax_)
                    patches = ax.patches
                    bins = np.linspace(vmin, vmax, len(patches) + 1)
                    centers = (bins[:-1] + bins[1:]) / 2
                    for color, patch in zip(cmap(norm(centers)), patches):
                        patch.set_facecolor(color)
                if spec is not None:
                    spec.options["colorblind"] = bool(cb_flag)
            if title.startswith("Disk Cone") and len(fig.axes) >= 2:
                fig.axes[0].images[0].set_cmap(
                    resolve_colormap(COLORWHEEL_TOKEN) if cb_flag else "hsv"
                )
                fig.axes[1].images[0].set_cmap("viridis" if cb_flag else "jet")
            fig.canvas.draw_idle()

    def update_histogram_bins(self) -> None:
        ds = getattr(self, "datastack", None)
        if ds is not None or self.open_mode == "Open figure":
            update_histogram_bins_on_figures(
                ds,
                nbins=int(self.histo_nbins_spin.value()),
                colorblind=self.colorblind_checkbox.isChecked(),
                figures=self._all_output_figures(),
                include_standalone=(self.open_mode == "Open figure"),
            )

    def pixelsperstick_spinbox_callback(self) -> None:
        opts = self._current_plot_options()
        for fig in self._all_output_figures():
            if not getattr(fig, "axes", None):
                continue
            if getattr(fig, "type", None) != "Sticks":
                continue
            title = self._figure_title(fig)
            spec = getattr(fig, "_pypolar_spec", None)
            matches_live = hasattr(self, "datastack") and self.datastack.stem in title
            if matches_live:
                var = self.datastack.get_var(getattr(fig, "var", "") or "")
                if var is None or var.indx < 0 or var.indx >= len(self.variable_checks):
                    continue
                ds_for_sticks = self.datastack
                _, vmin, vmax = self.get_variable(var.indx)
                rot = opts.figure_rotation
            elif (
                self.open_mode == "Open figure"
                and spec is not None
                and spec.var_values is not None
            ):
                ds_for_sticks = spec.make_datastack()
                var = ds_for_sticks.get_var(spec.var_name or "")
                if var is None or not ds_for_sticks.vars:
                    continue
                vmin, vmax = spec.vmin, spec.vmax
                rot = float(spec.options.get("figure_rotation", 0.0))
            else:
                continue
            ax = fig.axes[0]
            for coll in list(ax.collections):
                coll.remove()
            sticks = build_sticks_collection(
                var,
                ds_for_sticks,
                step_x=opts.step_x,
                step_y=opts.step_y,
                rotation=rot,
                colorblind=opts.colorblind,
            )
            sticks.set_clim([vmin, vmax])
            ax.add_collection(sticks)
            if spec is not None:
                spec.options["step_x"] = int(opts.step_x)
                spec.options["step_y"] = int(opts.step_y)
                spec.options["colorblind"] = bool(opts.colorblind)
            fig.canvas.draw_idle()

    def _open_pyfig_file(self, file: Path) -> None:
        try:
            spec, legacy_fig = load_pyfig_payload(file)
        except Exception as exc:
            logger.warning("Failed to open saved figure %s: %s", file, exc)
            prompt_action(
                self,  # type: ignore[arg-type]
                f"Could not open figure '{file.name}':\n\n{exc}",
                ("OK",),
                title="Open Figure Failed",
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )
            return

        self.open_mode = "Open figure"
        self.last_opened_dir = file.parent
        self._set_open_combo_mode("Open figure")
        docked = self.dock_figures_checkbox.isChecked()

        if spec is not None:
            try:
                fig, title = build_figure_from_pyfig_spec(
                    spec,
                    docked=docked,
                    link_manager=self.figure_links,
                    theme_mode=self.theme_mode,
                )
            except Exception as exc:
                logger.warning("Failed to reconstruct figure %s: %s", file, exc)
                prompt_action(
                    self,  # type: ignore[arg-type]
                    f"Could not reconstruct figure '{file.name}':\n\n{exc}",
                    ("OK",),
                    title="Open Figure Failed",
                    pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
                )
                return

            if docked:
                self._sync_figures_tab(True)
                if self.docked_figures_widget is not None:
                    self.docked_figures_widget.add_figure(fig, title)
                    self.tabs.setCurrentWidget(self.docked_figures_widget)
            else:
                fig.show()
        else:
            fig = legacy_fig
            raw_title = getattr(fig, "docked_title", None)
            if raw_title:
                title = str(raw_title)
            else:
                parts = [
                    str(p)
                    for p in (getattr(fig, "var", None), getattr(fig, "type", None))
                    if p
                ]
                title = " ".join(parts) or file.stem
            fig.docked_title = title  # type: ignore[attr-defined]
            apply_figure_theme(fig, self.theme_mode)
            mgr = getattr(getattr(fig, "canvas", None), "manager", None)
            if docked and mgr is None:
                self._sync_figures_tab(True)
                if self.docked_figures_widget is not None:
                    self.docked_figures_widget.add_figure(fig, title)
                    self.tabs.setCurrentWidget(self.docked_figures_widget)
            elif mgr is not None:
                mgr.set_window_title(title)
                fig.show()
            else:
                canvas_widget = PyPOLARCanvasWidget(
                    fig,
                    tab_title=title,
                    hud_position="bottom-right",
                    include_layout_tools=True,
                )
                self._on_figure_undocked(fig, canvas_widget, title)

        if self.crop_window is not None:
            self.crop_window.sync_to_image_size(reset_values=True)
        self._record_recent_path(file)
        self._update_status_bar(f"Opened figure: {file.name}")
