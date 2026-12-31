"""Secondary PySide6 dialogs for cropping figures, 1PF calibration, and 4POLAR registration."""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import _pylab_helpers
from matplotlib.figure import Figure
from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pypolar.config import MIN_1PF_DARK_VALUE
from pypolar.core.analysis import (
    AnalysisParams,
    bin_field,
    compute_fields,
    compute_roi_map,
    compute_statistics_row,
)
from pypolar.core.calibration import (
    CALIBRATION_CSV_HEADER,
    NO_DISTORTION_DISK,
    Calibration,
    default_4polar_export_filename,
    format_calibration_data,
    get_lowest_std_psi,
    organize_per_disk,
    save_4polar_matrix,
)
from pypolar.core.math_utils import (
    axis_limits_to_crop_limits,
    clamp_crop_limits,
    crop_limits_to_axis_limits,
    rotate_points,
)
from pypolar.core.models import DataStack
from pypolar.io.readers import (
    has_mask_or_roi,
    load_mask_file,
    load_rois_for_stack,
    load_tiff_stack,
    read_csv,
)
from pypolar.io.writers import save_calibration_csv
from pypolar.plotting.figures import (
    apply_figure_theme,
    fit_axes_to_image,
    plot_calibration_results,
)
from pypolar.plotting.toolbar import PyPOLARCanvasWidget
from pypolar.theme import ORANGE, get_palette
from pypolar.ui.widgets import (
    IconRegistry,
    ToggleSwitch,
    apply_uniform_icon_spacing,
    install_close_shortcut,
    pad_icon_right,
    prompt_action,
)


class CropManagerDialog(QDialog):
    """Dialog for cropping, resizing, resetting, and creating ROIs from open figures."""

    def __init__(self, app: Any, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent or app)
        self.app = app
        self.setWindowTitle("PyPOLAR Crop Manager")
        install_close_shortcut(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(12)
        title = QLabel("Define xlim and ylim", self)
        title.setObjectName("CardTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.crop_all_check = QCheckBox("Apply to all figures", self)
        self.crop_all_check.setToolTip(
            "Apply cropping to all figures instead of only those for the current stack"
        )
        header.addWidget(self.crop_all_check)
        layout.addLayout(header)

        self.spinboxes: List[QSpinBox] = []
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        self._xlim_label = QLabel("\u2B62 xlim", self)
        self._ylim_label = QLabel("\u2B63 ylim", self)
        for lbl in (self._xlim_label, self._ylim_label):
            lbl.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
            )
        grid.addWidget(self._xlim_label, 0, 0)
        grid.addWidget(self._ylim_label, 1, 0)

        positions = ((0, 1), (0, 2), (1, 1), (1, 2))
        placeholders = ("x min", "x max", "y min", "y max")
        for (row_i, col_i), tip in zip(positions, placeholders):
            sb = QSpinBox(self)
            sb.setProperty("compact", True)
            sb.setToolTip(tip)
            sb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sb.valueChanged.connect(self._on_crop_spin_changed)
            sb.editingFinished.connect(self.apply_crop_limits)
            grid.addWidget(sb, row_i, col_i)
            self.spinboxes.append(sb)
        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(2, 0)
        grid_row = QHBoxLayout()
        grid_row.setContentsMargins(0, 0, 0, 0)
        grid_row.addStretch(1)
        grid_row.addLayout(grid)
        grid_row.addStretch(1)
        layout.addLayout(grid_row)
        self.sync_to_image_size(reset_values=(self.app.crop_limits is None))

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        actions = (
            (
                "Get",
                "download",
                self.get_axes,
                "Click a reference figure, then click 'Get' to read its axis limits",
            ),
            (
                "Crop",
                "crop",
                self.crop_figures,
                "Crop figures using the displayed axis limits",
            ),
            (
                "Resize",
                "resize",
                self.resize_plt_windows,
                "Match all open figures to the active figure's window size\n"
                "(double-click a figure to define it as the active one)",
            ),
            (
                "Create ROI",
                "roi",
                self.create_roi_from_crop,
                "Create a rectangular ROI from the displayed axis limits",
            ),
            (
                "Reset",
                "reset",
                self.reset_figures,
                "Reset axis limits to the full image bounds",
            ),
        )
        for text, icon_stem, slot, tip in actions:
            btn = QPushButton(text, self)
            btn.setProperty("compact", True)
            btn.setIcon(self.app.icons.get(icon_stem, size=18))
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            btn_row.addWidget(btn)
        layout.addLayout(btn_row)
        apply_uniform_icon_spacing(self)
        self.adjustSize()

    @staticmethod
    def _zero_based_to_display_limits(
        x0: int, x1: int, y0: int, y1: int, width: int, height: int
    ) -> Tuple[int, int, int, int]:
        """Convert 0-based crop limits ``(x0, x1, y0, y1)`` to 1-based spinner values."""
        lo_x, hi_x, lo_y, hi_y = clamp_crop_limits(x0, x1, y0, y1, width, height)
        return (
            max(1, min(width, lo_x + 1)),
            max(1, min(width, hi_x)),
            max(1, min(height, lo_y + 1)),
            max(1, min(height, hi_y)),
        )

    @staticmethod
    def _display_to_zero_based_limits(
        x0: int, x1: int, y0: int, y1: int, width: int, height: int
    ) -> Tuple[int, int, int, int]:
        """Convert 1-based spinner limits ``(x0, x1, y0, y1)`` to 0-based slice limits."""
        lo_x, hi_x = sorted((int(x0), int(x1)))
        lo_y, hi_y = sorted((int(y0), int(y1)))
        return clamp_crop_limits(lo_x - 1, hi_x, lo_y - 1, hi_y, width, height)

    @staticmethod
    def _figure_image_size(
        fig: Any, fallback: Tuple[int, int] = (1, 1)
    ) -> Tuple[int, int]:
        width = getattr(fig, "width", None)
        height = getattr(fig, "height", None)
        if width and height:
            return max(1, int(width)), max(1, int(height))
        if getattr(fig, "axes", None) and fig.axes[0].images:
            shape = fig.axes[0].images[0].get_array().shape
            if len(shape) >= 2:
                return max(1, int(shape[1])), max(1, int(shape[0]))
        return max(1, int(fallback[0])), max(1, int(fallback[1]))

    def _image_size(self) -> Tuple[int, int]:
        if hasattr(self.app, "datastack"):
            return (
                max(1, int(self.app.datastack.width)),
                max(1, int(self.app.datastack.height)),
            )
        if self.app.open_mode == "Open figure":
            if hasattr(self.app, "_all_output_figures"):
                for fig in reversed(self.app._all_output_figures()):
                    if getattr(fig, "type", None) in (
                        "Composite",
                        "Sticks",
                        "Intensity",
                    ):
                        return self._figure_image_size(fig)
            if plt.get_fignums():
                return self._figure_image_size(plt.gcf())
        return (1, 1)

    def _set_spinbox_bounds_and_values(
        self,
        width: int,
        height: int,
        vals: Tuple[int, int, int, int],
    ) -> None:
        w = max(1, int(width))
        h = max(1, int(height))
        ranges = ((1, w), (1, w), (1, h), (1, h))
        for sb, (lo, hi), val in zip(self.spinboxes, ranges, vals):
            sb.blockSignals(True)
            sb.setRange(lo, hi)
            sb.setValue(max(lo, min(hi, int(val))))
            sb.blockSignals(False)

    def sync_to_image_size(self, reset_values: bool = True) -> None:
        """Update spinbox bounds (and optionally values) to match the current image size."""
        width, height = self._image_size()
        if reset_values or self.app.crop_limits is None:
            vals = (1, width, 1, height)
        else:
            vals = self._zero_based_to_display_limits(
                *self.app.crop_limits, width, height
            )
        self._set_spinbox_bounds_and_values(width, height, vals)

    def current_limits(self) -> Tuple[int, int, int, int]:
        return tuple(sb.value() for sb in self.spinboxes)  # type: ignore[return-value]

    def _initial_limits(self) -> List[int]:
        width, height = self._image_size()
        return [1, width, 1, height]

    def _resolve_reference_figure(self) -> Any:
        """Pick the most relevant active figure across undocked, pyplot, and docked views."""
        undocked_wins = list(getattr(self.app, "_undocked_figure_windows", ()) or ())
        last_undocked = getattr(self.app, "_last_active_undocked_window", None)

        # 1. Currently OS-focused pyplot figure window (if any)
        for mgr in _pylab_helpers.Gcf.get_all_fig_managers():
            win = getattr(mgr, "window", None)
            if win is not None:
                try:
                    if win.isActiveWindow():
                        return mgr.canvas.figure
                except RuntimeError:
                    pass

        # 2. Most recently activated undocked figure window
        if last_undocked is not None and last_undocked in undocked_wins:
            fig = getattr(last_undocked, "figure", None)
            if fig is not None:
                return fig

        # 3. Any currently OS-focused undocked window
        for win in undocked_wins:
            try:
                if win.isActiveWindow() and getattr(win, "figure", None) is not None:
                    return win.figure
            except RuntimeError:
                pass

        # 4. Active pyplot figure (if any)
        if plt.get_fignums():
            return plt.gcf()

        # 5. Most recently undocked window, then most recently added docked/output figure
        if undocked_wins:
            return undocked_wins[-1].figure
        if hasattr(self.app, "_all_output_figures"):
            for candidate in reversed(self.app._all_output_figures()):
                if (
                    getattr(candidate, "type", None)
                    in ("Sticks", "Composite", "Intensity")
                    and getattr(candidate, "axes", None)
                ):
                    return candidate
        return None

    def get_axes(self) -> None:
        initial_num = plt.gcf().number if plt.get_fignums() else None
        fig = self._resolve_reference_figure()
        if fig is None:
            return
        if getattr(fig, "type", None) in ("Sticks", "Composite", "Intensity") and fig.axes:
            ax = fig.axes[0]
            fig_w, fig_h = self._figure_image_size(fig, fallback=self._image_size())
            zero_vals = axis_limits_to_crop_limits(
                ax.get_xlim(), ax.get_ylim(), fig_w, fig_h
            )
            disp_vals = self._zero_based_to_display_limits(
                *zero_vals, fig_w, fig_h
            )
            self._set_spinbox_bounds_and_values(fig_w, fig_h, disp_vals)
            self.app.crop_limits = zero_vals
        else:
            prompt_action(
                self,
                "Select an active figure of type Composite, Sticks, or Intensity.",
                ("OK",),
                pixmap=self.app.icons.pixmap("crop", size=32),
            )
        if initial_num is not None:
            plt.figure(initial_num)

    def _on_crop_spin_changed(self, *_args: Any) -> None:
        """Apply crop limits live as spinners change when bounds form a valid non-empty range."""
        x0, x1, y0, y1 = self.current_limits()
        if x0 < x1 and y0 < y1:
            self.apply_crop_limits(normalize_spinners=False)

    def apply_crop_limits(self, *, normalize_spinners: bool = True) -> None:
        width, height = self._image_size()
        x0, x1, y0, y1 = self._display_to_zero_based_limits(
            *self.current_limits(), width, height
        )
        if normalize_spinners:
            disp_vals = self._zero_based_to_display_limits(x0, x1, y0, y1, width, height)
            self._set_spinbox_bounds_and_values(width, height, disp_vals)
        self.app.crop_limits = (x0, x1, y0, y1)
        figs = self.app._all_output_figures()
        if not figs:
            return
        initial_num = plt.gcf().number if plt.get_fignums() else None
        for fig in figs:
            title = self.app._figure_title(fig)
            matches_stack = (
                self.app.datastack.stem in title
                if hasattr(self.app, "datastack")
                else False
            )
            if (
                getattr(fig, "type", None) in ("Sticks", "Composite", "Intensity")
                and fig.axes
                and (
                    matches_stack
                    or self.app.open_mode == "Open figure"
                    or self.crop_all_check.isChecked()
                )
            ):
                fig_w, fig_h = self._figure_image_size(fig, fallback=(width, height))
                xlim, ylim = crop_limits_to_axis_limits(x0, x1, y0, y1, fig_w, fig_h)
                ax = fig.axes[0]
                ax.set_xlim(xlim)
                ax.set_ylim(ylim)
                ax.set_autoscale_on(False)
                fig.canvas.draw_idle()
        if hasattr(self.app, "scale_bar_on_all_figures"):
            self.app.scale_bar_on_all_figures()
        if initial_num is not None:
            plt.figure(initial_num)

    def crop_figures(self) -> None:
        self.apply_crop_limits()

    def resize_plt_windows(self) -> None:
        undocked_wins = list(getattr(self.app, "_undocked_figure_windows", ()) or ())
        pyplot_mgrs = list(_pylab_helpers.Gcf.get_all_fig_managers())
        if not pyplot_mgrs and not undocked_wins:
            return

        initial_num = plt.gcf().number if plt.get_fignums() else None
        active_win = None

        # 1. Prefer a currently OS-focused pyplot window, then most recently activated undocked window
        for mgr in pyplot_mgrs:
            win = getattr(mgr, "window", None)
            if win is not None:
                try:
                    if win.isActiveWindow():
                        active_win = win
                        break
                except RuntimeError:
                    pass

        if active_win is None:
            last_undocked = getattr(self.app, "_last_active_undocked_window", None)
            if last_undocked is not None and last_undocked in undocked_wins:
                active_win = last_undocked

        if active_win is None:
            for win in undocked_wins:
                try:
                    if win.isActiveWindow():
                        active_win = win
                        break
                except RuntimeError:
                    pass

        # 2. Fall back to active pyplot figure window, then newest undocked window
        if active_win is None and plt.get_fignums():
            active_mgr = getattr(getattr(plt.gcf(), "canvas", None), "manager", None)
            active_win = getattr(active_mgr, "window", None)
        if active_win is None and undocked_wins:
            active_win = undocked_wins[-1]
        if active_win is None:
            return

        active_size = active_win.size()
        has_ds = hasattr(self.app, "datastack")

        def _matches_target(title: str) -> bool:
            return (
                self.crop_all_check.isChecked()
                or (has_ds and self.app.datastack.stem in title)
                or self.app.open_mode == "Open figure"
            )

        for mgr in pyplot_mgrs:
            title = mgr.get_window_title()
            win = getattr(mgr, "window", None)
            if win is not None and _matches_target(title):
                win.resize(active_size)
                mgr.canvas.draw_idle()

        for win in undocked_wins:
            try:
                title = getattr(win, "title", "") or win.windowTitle()
                if _matches_target(title):
                    win.resize(active_size)
                    cw = getattr(win, "canvas_widget", None)
                    if cw is not None and getattr(cw, "canvas", None) is not None:
                        cw.canvas.draw_idle()
            except RuntimeError:
                pass

        if initial_num is not None:
            plt.figure(initial_num)

    def create_roi_from_crop(self) -> None:
        if not hasattr(self.app, "datastack"):
            return
        width, height = self._image_size()
        x0, x1, y0, y1 = self._display_to_zero_based_limits(
            *self.current_limits(), width, height
        )
        roix = np.asarray([x0, x1, x1, x0], dtype=float)
        roiy = np.asarray([y1, y1, y0, y0], dtype=float)
        fig_rot = self.app.figure_rotation_spin.value()
        if fig_rot != 0:
            center = np.array(
                [self.app.datastack.width / 2.0, self.app.datastack.height / 2.0]
            )
            vertices = rotate_points(
                np.column_stack((roix, roiy)), -fig_rot, center
            ).T
        else:
            vertices = np.asarray([roix, roiy])

        indx = (
            self.app.datastack.rois[-1]["indx"] + 1
            if self.app.datastack.rois
            else 1
        )
        new_roi = {
            "indx": indx,
            "label": (vertices[0][0], vertices[1][0]),
            "vertices": vertices,
            "shape": "Rectangle",
            "angle": float(-fig_rot),
            "ILow": self.app.ilow_input.text(),
            "label 1": "",
            "label 2": "",
            "label 3": "",
            "select": True,
        }
        if hasattr(self.app, "push_roi_undo_state"):
            self.app.push_roi_undo_state()
        self.app.datastack.rois.append(new_roi)
        self.app.ontab_intensity()
        self.app.ontab_thrsh()
        if self.app.roi_manager is not None:
            self.app.roi_manager.append_roi(new_roi)

    def reset_figures(self) -> None:
        if not (
            hasattr(self.app, "datastack") or self.app.open_mode == "Open figure"
        ):
            return
        self.sync_to_image_size(reset_values=True)
        self.app.crop_limits = None
        figs = self.app._all_output_figures()
        if not figs:
            return
        width, height = self._image_size()
        initial_num = plt.gcf().number if plt.get_fignums() else None
        for fig in figs:
            title = self.app._figure_title(fig)
            matches_stack = (
                self.app.datastack.stem in title
                if hasattr(self.app, "datastack")
                else False
            )
            if (
                getattr(fig, "type", None) in ("Sticks", "Composite", "Intensity")
                and fig.axes
                and (
                    matches_stack
                    or self.app.open_mode == "Open figure"
                    or self.crop_all_check.isChecked()
                )
            ):
                fig_w, fig_h = self._figure_image_size(fig, fallback=(width, height))
                fit_axes_to_image(fig.axes[0], fig_w, fig_h)
                fig.canvas.draw_idle()
        if hasattr(self.app, "scale_bar_on_all_figures"):
            self.app.scale_bar_on_all_figures()
        if initial_num is not None:
            plt.figure(initial_num)


class CalibrationWorker(QThread):
    """Background worker executing the 1PF disk-cone batch calibration without freezing UI."""

    progress = Signal(int, int, str)
    finished_ok = Signal(Path, list, list)
    failed = Signal(str)

    def __init__(
        self,
        disk_dir: Path,
        stack_dir: Path,
        base_params: AnalysisParams,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._disk_dir = disk_dir
        self._stack_dir = stack_dir
        self._base_params = base_params
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            self._run_impl()
        except Exception as exc:
            self.failed.emit(f"Calibration failed: {exc}")

    def _run_impl(self) -> None:
        disklist = sorted(self._disk_dir.glob("Disk*.mat"))
        stacklist = sorted(self._stack_dir.glob("*.tif*"))
        errors = []
        if not disklist:
            errors.append(f"ERROR: No disk .mat files found in '{self._disk_dir}'")
        if not stacklist:
            errors.append(f"ERROR: No stack .tif files found in '{self._stack_dir}'")
        if errors:
            self.failed.emit("\n".join(errors))
            return

        valid_stacks: List[Tuple[Path, str]] = []
        missing_msgs: List[str] = []
        for s_path in stacklist:
            if has_mask_or_roi(s_path):
                s_type = "Mask" if s_path.with_suffix(".png").exists() else "ROI"
                valid_stacks.append((s_path, s_type))
            else:
                missing_msgs.append(f"Missing mask or ROI for '{s_path.stem}'")

        if not valid_stacks:
            self.failed.emit(
                "ERROR: No stack had a matching mask (.png) or ROI (.pyroi/.roi/.zip)."
            )
            return

        if missing_msgs:
            self.progress.emit(0, len(disklist), "; ".join(missing_msgs))

        results: List[List[Any]] = []
        params = self._base_params
        total = len(disklist)

        for idx, disk_path in enumerate(disklist):
            if self._cancelled:
                self.failed.emit("Calibration cancelled by user.")
                return
            t0 = time.time()
            calib = Calibration(method="1PF", file_path=disk_path, interactive=False)
            run_params = AnalysisParams(
                method="1PF",
                polar_dir=params.polar_dir,
                offset_angle=params.offset_angle,
                dark=params.dark,
                removed_intensity=params.removed_intensity,
                bin_width=params.bin_width,
                bin_height=params.bin_height,
                stick_rotation=params.stick_rotation,
                figure_rotation=params.figure_rotation,
                reference_angle=params.reference_angle,
                ilow=params.ilow,
                calibration_name=calib.name,
            )

            for stack_path, stack_type in valid_stacks:
                if self._cancelled:
                    self.failed.emit("Calibration cancelled by user.")
                    return
                stack = load_tiff_stack(stack_path, default_dark=params.dark)
                stack.intensity = stack.get_intensity(
                    dark=params.dark, bin_size=(params.bin_width, params.bin_height)
                )
                ds = DataStack(stack)
                ds.method = "1PF"
                ds.dark = params.dark

                if stack_type == "Mask":
                    loaded_mask = load_mask_file(self._stack_dir, ds)
                    base_mask = (
                        loaded_mask
                        if loaded_mask is not None
                        else np.ones((ds.height, ds.width))
                    )
                    per_roi = False
                else:
                    base_mask = np.ones((ds.height, ds.width))
                    ds.rois = load_rois_for_stack(ds.folder, ds.name) or []
                    per_roi = True

                roi_map, mask = compute_roi_map(
                    ds, base_mask, default_ilow=params.ilow, per_roi=per_roi
                )
                field = np.maximum(
                    stack.values.astype(float)
                    - (params.dark + params.removed_intensity),
                    0.0,
                )
                field = bin_field(field, (params.bin_width, params.bin_height))
                global_mask = np.any(mask, axis=0) if mask.ndim == 3 else mask
                compute_fields(
                    field,
                    ds,
                    global_mask,
                    method="1PF",
                    polar_dir=params.polar_dir,
                    offset_angle=params.offset_angle,
                    calibration=calib,
                    rotation=params.stick_rotation,
                    for_calib=True,
                )
                if per_roi:
                    for roi in ds.rois:
                        if roi.get("select"):
                            row, _ = compute_statistics_row(
                                ds, roi_map, run_params, roi=roi, simplify=True
                            )
                            results.append(row)
                else:
                    row, _ = compute_statistics_row(
                        ds, roi_map, run_params, roi=None, simplify=True
                    )
                    results.append(row)

            elapsed = time.time() - t0
            self.progress.emit(
                idx + 1,
                total,
                f"Processed {idx + 1} / {total} disks ({elapsed:.1f}s per disk)",
            )

        timestamp = datetime.now().strftime("_%Y%m%d_%H%M")
        csv_path = self._stack_dir / f"calibration_results{timestamp}.csv"
        formatted_rows, header = format_calibration_data(
            results, CALIBRATION_CSV_HEADER
        )
        save_calibration_csv(csv_path, formatted_rows, header)
        self.finished_ok.emit(csv_path, formatted_rows, header)


class CalibrationDialog(QDialog):
    """Expert dialog for running and inspecting 1PF disk-cone calibrations."""

    def __init__(self, app: Any, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent or app)
        self.app = app
        self.calib_disk_data: Dict[str, Dict[str, Any]] = {}
        self._worker: Optional[CalibrationWorker] = None

        self.setWindowTitle("Calibration for 1PF")
        install_close_shortcut(self)
        self.setMinimumWidth(760)
        self.resize(780, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        folder_grid = QGridLayout()
        folder_grid.setHorizontalSpacing(10)
        folder_grid.setVerticalSpacing(10)

        self.disk_folder_edit = QLineEdit(self)
        self.disk_folder_edit.setPlaceholderText("Select disk cones folder...")
        disk_browse = QPushButton("Browse", self)
        disk_browse.setIcon(app.icons.get("folder_open", size=18))
        disk_browse.clicked.connect(lambda: self._browse(self.disk_folder_edit))
        folder_grid.addWidget(QLabel("Disk folder:", self), 0, 0)
        folder_grid.addWidget(self.disk_folder_edit, 0, 1)
        folder_grid.addWidget(disk_browse, 0, 2)

        self.stack_folder_edit = QLineEdit(self)
        self.stack_folder_edit.setPlaceholderText("Select calibration stacks folder...")
        stack_browse = QPushButton("Browse", self)
        stack_browse.setIcon(app.icons.get("folder_open", size=18))
        stack_browse.clicked.connect(lambda: self._browse(self.stack_folder_edit))
        folder_grid.addWidget(QLabel("Stack folder:", self), 1, 0)
        folder_grid.addWidget(self.stack_folder_edit, 1, 1)
        folder_grid.addWidget(stack_browse, 1, 2)
        layout.addLayout(folder_grid)

        self.status_label = QLabel("Ready to load data...", self)
        self.status_label.setObjectName("MutedLabel")
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.results_box = QPlainTextEdit(self)
        self.results_box.setReadOnly(True)
        self.results_box.setPlaceholderText("Ranked calibration disks will appear here...")
        layout.addWidget(self.results_box, stretch=1)

        controls = QHBoxLayout()
        controls.setSpacing(10)

        controls.addWidget(QLabel("Lowest N:", self))
        self.lowest_spin = QSpinBox(self)
        self.lowest_spin.setRange(1, 500)
        self.lowest_spin.setValue(20)
        self.lowest_spin.setMinimumWidth(116)
        self.lowest_spin.setEnabled(False)
        self.lowest_spin.valueChanged.connect(self._refresh_lowest_text)
        controls.addWidget(self.lowest_spin)

        controls.addStretch(1)

        self.btn_start = QPushButton("Start", self)
        self.btn_start.setIcon(app.icons.get("play", color="#FFFFFF", size=18))
        self.btn_start.setProperty("variant", "primary-inline")
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(self._on_start_or_cancel)
        controls.addWidget(self.btn_start)

        self.btn_load = QPushButton("Load CSV", self)
        self.btn_load.setIcon(app.icons.get("csv_file", size=18))
        self.btn_load.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load.clicked.connect(self.load_calibration)
        controls.addWidget(self.btn_load)

        self.btn_plot = QPushButton("Plot Lowest", self)
        self.btn_plot.setIcon(app.icons.get("plot_lowest", size=18))
        self.btn_plot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plot.setEnabled(False)
        self.btn_plot.clicked.connect(lambda: self._plot_results(show_all=False))
        controls.addWidget(self.btn_plot)

        self.btn_plot_all = QPushButton("Plot All", self)
        self.btn_plot_all.setIcon(app.icons.get("plot_all", size=18))
        self.btn_plot_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plot_all.setEnabled(False)
        self.btn_plot_all.clicked.connect(lambda: self._plot_results(show_all=True))
        controls.addWidget(self.btn_plot_all)

        layout.addLayout(controls)
        apply_uniform_icon_spacing(self)
        action_buttons = (
            self.btn_start,
            self.btn_load,
            self.btn_plot,
            self.btn_plot_all,
        )
        uniform_w = max(b.sizeHint().width() for b in action_buttons)
        uniform_h = max(b.sizeHint().height() for b in action_buttons)
        for btn in action_buttons:
            btn.setFixedSize(uniform_w, uniform_h)
        self._play_icon = self.btn_start.icon()
        pad_px = max(0, self.btn_start.iconSize().width() - 18)
        self._cancel_icon = pad_icon_right(
            app.icons.get("close", color="#FFFFFF", size=18),
            QSize(18, 18),
            pad_px,
        )

    def _browse(self, target_edit: QLineEdit) -> None:
        start_dir = str(self.app.initial_dir())
        selected = QFileDialog.getExistingDirectory(self, "Select Folder", start_dir)
        if selected:
            target_edit.setText(selected)
            self.app.last_opened_dir = Path(selected)

    def _worker_is_running(self) -> bool:
        if self._worker is None:
            return False
        try:
            return bool(self._worker.isRunning())
        except RuntimeError:
            self._worker = None
            return False

    def _on_start_or_cancel(self) -> None:
        if self._worker_is_running():
            assert self._worker is not None
            self._worker.cancel()
            self.btn_start.setEnabled(False)
            self.btn_start.setText("Cancelling...")
            self.status_label.setText("Cancelling...")
            return
        self.start_calibration()

    def start_calibration(self) -> None:
        disk_text = self.disk_folder_edit.text().strip()
        stack_text = self.stack_folder_edit.text().strip()
        if not disk_text or not Path(disk_text).is_dir():
            self.status_label.setText("ERROR: Please select a valid disk folder.")
            return
        if not stack_text or not Path(stack_text).is_dir():
            self.status_label.setText("ERROR: Please select a valid stack folder.")
            return
        disk_dir = Path(disk_text)
        stack_dir = Path(stack_text)
        self.app.method_combo.setCurrentText("1PF")
        base_params = self.app.current_analysis_params()
        if base_params.dark < MIN_1PF_DARK_VALUE:
            base_params = replace(base_params, dark=float(MIN_1PF_DARK_VALUE))

        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.status_label.setText("Starting calibration...")
        self.btn_start.setEnabled(True)
        self.btn_start.setText("Cancel")
        self.btn_start.setIcon(self._cancel_icon)
        self.btn_load.setEnabled(False)
        self.btn_plot.setEnabled(False)
        self.btn_plot_all.setEnabled(False)
        self.lowest_spin.setEnabled(False)

        worker = CalibrationWorker(disk_dir, stack_dir, base_params, self)
        self._worker = worker
        worker.progress.connect(self._on_progress)
        worker.finished_ok.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda w=worker: self._on_worker_cleanup(w))
        worker.start()

    def _on_worker_cleanup(self, worker: CalibrationWorker) -> None:
        if self._worker is worker:
            self._worker = None
        try:
            worker.deleteLater()
        except RuntimeError:
            pass

    def _on_progress(self, current: int, total: int, message: str) -> None:
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(current)
        self.status_label.setText(message)

    def _on_finished(
        self, csv_path: Path, rows: List[List[Any]], header: List[str]
    ) -> None:
        self._worker = None
        self.btn_start.setEnabled(True)
        self.btn_start.setText("Start")
        self.btn_start.setIcon(self._play_icon)
        self.btn_load.setEnabled(True)
        self.status_label.setText(f"Saved results to '{csv_path.name}'")
        self.calib_disk_data = organize_per_disk(rows, header)
        self._enable_results_controls()

    def _on_failed(self, error_msg: str) -> None:
        self._worker = None
        self.btn_start.setEnabled(True)
        self.btn_start.setText("Start")
        self.btn_start.setIcon(self._play_icon)
        self.btn_load.setEnabled(True)
        if self.calib_disk_data:
            self.btn_plot.setEnabled(True)
            self.btn_plot_all.setEnabled(True)
            self.lowest_spin.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.status_label.setText(error_msg)

    def load_calibration(self) -> None:
        stack_text = self.stack_folder_edit.text().strip()
        start_dir = (
            stack_text
            if stack_text and Path(stack_text).is_dir()
            else str(self.app.initial_dir())
        )
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select Calibration Data File",
            start_dir,
            "CSV files (*.csv);;All files (*.*)",
        )
        if not selected:
            return
        try:
            header, rows = read_csv(Path(selected))
            self.calib_disk_data = organize_per_disk(rows, header)
        except Exception as exc:
            self.status_label.setText(f"Could not load calibration CSV: {exc}")
            return
        self.status_label.setText(f"Loaded calibration data from '{Path(selected).name}'")
        self._enable_results_controls()

    def _enable_results_controls(self) -> None:
        if not self.calib_disk_data:
            return
        max_idx = max(int(d["index"]) for d in self.calib_disk_data.values())
        self.lowest_spin.setRange(1, max(1, max_idx))
        self.lowest_spin.setValue(min(20, max_idx))
        self.lowest_spin.setEnabled(True)
        self.btn_plot.setEnabled(True)
        self.btn_plot_all.setEnabled(True)
        self._refresh_lowest_text()

    def _refresh_lowest_text(self) -> None:
        if not self.calib_disk_data:
            return
        lowest_disks, no_dist = get_lowest_std_psi(
            self.calib_disk_data, self.lowest_spin.value()
        )
        lines: List[str] = []
        if no_dist is not None:
            lines.append(
                f"# {no_dist['index']}*\tStd \u03C8 = {no_dist['std_psi']:.2f}\t{NO_DISTORTION_DISK}"
            )
        for name, details in lowest_disks.items():
            lines.append(
                f"# {details['index']}\tStd \u03C8 = {details['std_psi']:.2f}\t{name}"
            )
        self.results_box.setPlainText("\n".join(lines))

    def _plot_results(self, *, show_all: bool) -> None:
        disks = (
            self.calib_disk_data
            if show_all
            else get_lowest_std_psi(self.calib_disk_data, self.lowest_spin.value())[0]
        )
        plot_calibration_results(disks, show_detailed=not show_all)

    def closeEvent(self, event: Any) -> None:
        if self._worker_is_running():
            worker = self._worker
            assert worker is not None
            worker.cancel()
            worker.wait()
        self._worker = None
        super().closeEvent(event)


class RegistrationParamsDialog(QDialog):
    """Dialog prompting for SIFT ``contrastThreshold`` and ``sigma`` parameters."""

    def __init__(
        self,
        contrast_threshold: float,
        sigma: float,
        parent: Optional[QWidget] = None,
        *,
        icons: Optional[IconRegistry] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("4POLAR Registration Parameters")
        install_close_shortcut(self)
        self.setModal(True)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        header = QLabel("Enter new SIFT parameters for registration", self)
        header.setObjectName("CardTitle")
        layout.addWidget(header)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.contrast_spin = QDoubleSpinBox(self)
        self.contrast_spin.setRange(0.001, 1.0)
        self.contrast_spin.setDecimals(4)
        self.contrast_spin.setSingleStep(0.01)
        self.contrast_spin.setValue(contrast_threshold)
        self.contrast_spin.setToolTip(
            "Contrast threshold used to filter out weak features in low-contrast regions."
        )

        self.sigma_spin = QDoubleSpinBox(self)
        self.sigma_spin.setRange(0.1, 10.0)
        self.sigma_spin.setDecimals(2)
        self.sigma_spin.setSingleStep(0.1)
        self.sigma_spin.setValue(sigma)
        self.sigma_spin.setToolTip(
            "Gaussian sigma applied to the input image at octave #0."
        )

        form.addRow("Contrast threshold:", self.contrast_spin)
        form.addRow("Sigma:", self.sigma_spin)
        layout.addLayout(form)

        self.refine_check = QCheckBox(
            "Refine homographies for max Pearson && Manders", self
        )
        self.refine_check.setChecked(True)
        self.refine_check.setToolTip(
            "After SIFT + RANSAC, perform sub-pixel homography refinement "
            "directly maximizing Manders and Pearson coefficients."
        )
        layout.addWidget(self.refine_check)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        perform_btn = QPushButton("Perform", self)
        perform_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        perform_btn.clicked.connect(self.accept)
        if icons is not None:
            cancel_btn.setIcon(icons.get("close", size=18))
            perform_btn.setIcon(icons.get("play", size=18))
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(perform_btn)
        layout.addLayout(btn_row)
        if icons is not None:
            apply_uniform_icon_spacing(self)

    def values(self) -> Tuple[float, float, bool]:
        return (
            float(self.contrast_spin.value()),
            float(self.sigma_spin.value()),
            self.refine_check.isChecked(),
        )


class RegistrationQualityDialog(QDialog):
    """Unified interactive 4POLAR registration quality viewer with Zoom/Pan and action bar."""

    _BUTTON_ICON_MAP: Dict[str, str] = {
        "Validate": "check_circle",
        "Save": "save",
        "Optimize": "query_stats",
        "Change": "build",
        "Cancel": "close",
        "OK": "check_circle",
    }

    def __init__(
        self,
        *,
        beads_stem: str,
        message: str,
        overlay_images: Optional[Sequence[np.ndarray]] = None,
        manders: Optional[Sequence[float]] = None,
        pearson: Optional[Sequence[float]] = None,
        contrast_threshold: float = 0.04,
        sigma: float = 1.6,
        button_labels: Sequence[str] = (
            "Validate",
            "Save",
            "Optimize",
            "Change",
            "Cancel",
        ),
        disabled_labels: Sequence[str] = (),
        primary_label: str = "Validate",
        title: Optional[str] = None,
        icons: Optional[IconRegistry] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        _ = primary_label  # kept for backwards-compatible signature
        default_title = (
            f"Registration Quality — {beads_stem}"
            if overlay_images
            else f"Registration Failed — {beads_stem}"
        )
        self.setWindowTitle(title or default_title)
        install_close_shortcut(self)
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.selected_label: Optional[str] = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        p = get_palette()
        self.canvas_widget: Optional[PyPOLARCanvasWidget] = None
        self._figure: Optional[Figure] = None
        if overlay_images:
            self.resize(880, 740)
            fig = Figure(figsize=(7.5, 6.2), facecolor=p.figure_bg)
            self._figure = fig
            axs = fig.subplots(2, 2, sharex=True, sharey=True)
            if manders is not None and pearson is not None:
                fig.suptitle(
                    f"Min Manders = {float(np.amin(manders)):.3f}   |   "
                    f"Min Pearson = {float(np.amin(pearson)):.3f}   "
                    f"(contrast = {contrast_threshold:.3f}, sigma = {sigma:.2f})",
                    color=p.text_primary,
                    fontsize=10.5,
                    y=0.98,
                )
            titles = ("UL", "UR", "LL", "LR")
            for im, title, ax in zip(overlay_images, titles, axs.ravel()):
                ax.set_facecolor(p.figure_bg)
                h = ax.imshow(im)
                fit_axes_to_image(ax, im.shape[1], im.shape[0])
                h.format_cursor_data = lambda _val: ""
                ax.set_title(title, color=p.text_primary, fontsize=11, pad=6)
                ax.set_axis_off()
                ax.format_coord = lambda x, y: f"(x={x:.0f}, y={y:.0f})"
            fig.subplots_adjust(
                left=0.02, right=0.98, bottom=0.02, top=0.90, wspace=0.06, hspace=0.12
            )
            self.canvas_widget = PyPOLARCanvasWidget(
                fig, parent=self, tab_title=f"Registration: {beads_stem}"
            )
            outer.addWidget(self.canvas_widget, stretch=1)
        else:
            self.setMinimumWidth(540)

        # Bottom control panel (metrics + action buttons)
        self._footer = QFrame(self)
        self._footer.setObjectName("RegQualityFooter")
        self._footer.setStyleSheet(
            f"QFrame#RegQualityFooter {{ background-color: {p.bg_card}; "
            f"border-top: 1px solid {p.border_color}; }}"
        )
        footer = self._footer
        foot_layout = QVBoxLayout(footer)
        foot_layout.setContentsMargins(18, 12, 18, 14)
        foot_layout.setSpacing(10)

        msg_lbl = QLabel(message.strip(), footer)
        msg_lbl.setWordWrap(True)
        msg_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        msg_lbl.setStyleSheet("border: none; background: transparent;")
        foot_layout.addWidget(msg_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        disabled_set = set(disabled_labels)
        for label in button_labels:
            btn = QPushButton(label, footer)
            btn.setMinimumWidth(88)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if icons is not None:
                stem = self._BUTTON_ICON_MAP.get(label)
                if stem:
                    btn.setIcon(icons.get(stem, size=18))
            if label in disabled_set:
                btn.setEnabled(False)
            btn.clicked.connect(lambda _checked=False, lbl=label: self._choose(lbl))
            btn_row.addWidget(btn)
        btn_row.addStretch(1)
        foot_layout.addLayout(btn_row)
        outer.addWidget(footer)
        if icons is not None:
            apply_uniform_icon_spacing(self)

    def apply_theme_palette(self) -> None:
        """Re-theme the embedded registration canvas and footer when switching Dark/Light."""
        p = get_palette()
        self._footer.setStyleSheet(
            f"QFrame#RegQualityFooter {{ background-color: {p.bg_card}; "
            f"border-top: 1px solid {p.border_color}; }}"
        )
        if self._figure is not None:
            apply_figure_theme(self._figure)

    def _choose(self, label: str) -> None:
        self.selected_label = label
        self.accept()


class CalibrationMatrixDialog(QDialog):
    """Modal dialog for viewing, editing, diagnosing, loading, and exporting 4POLAR calibration matrices."""

    ROW_LABELS: Tuple[str, ...] = (
        "I\u2080 (0\u00B0)",
        "I\u2089\u2080 (90\u00B0)",
        "I\u2084\u2085 (45\u00B0)",
        "I\u2081\u2083\u2085 (135\u00B0)",
    )
    ILL_CONDITIONED_THRESHOLD: float = 100.0

    def __init__(
        self,
        app: Any,
        method: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent or app)
        self.app = app
        self.method = method
        self.dim = 3 if "3D" in method else 2
        self.ncols = self.dim + 1
        self._col_headers: Tuple[str, ...] = (
            ("x\u00B2", "y\u00B2", "z\u00B2", "xy")
            if self.dim == 3
            else ("x\u00B2", "y\u00B2", "xy")
        )
        self._matrix_name = (
            app.CD.name.strip()
            if hasattr(app, "CD") and getattr(app.CD, "name", "").strip()
            else f"Calib_th_{self.dim}D"
        )
        self._loaded_file_path: Optional[Path] = None
        self._k_matrix: np.ndarray = np.zeros((4, self.ncols), dtype=np.float64)
        self._populating = False
        self._condition_number: float = float("nan")

        self.setWindowTitle(f"4POLAR {self.dim}D Calibration Matrix")
        install_close_shortcut(self)
        self.setMinimumWidth(590)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # Header row: dataset name + Show K+ toggle + Editable toggle
        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        self.title_label = QLabel("", self)
        self.title_label.setObjectName("CardTitle")
        header_row.addWidget(self.title_label, stretch=1)

        pinv_lbl = QLabel("Show K\u207A", self)
        pinv_lbl.setObjectName("MutedLabel")
        header_row.addWidget(pinv_lbl)

        self.show_pinv_switch = ToggleSwitch(self)
        self.show_pinv_switch.setChecked(False)
        self.show_pinv_switch.setToolTip(
            "Inspect the read-only Moore-Penrose pseudo-inverse K\u207A used during analysis"
        )
        self.show_pinv_switch.toggled.connect(self._on_show_pinv_toggled)
        header_row.addWidget(self.show_pinv_switch)

        header_row.addSpacing(8)

        edit_lbl = QLabel("Editable", self)
        edit_lbl.setObjectName("MutedLabel")
        header_row.addWidget(edit_lbl)

        self.editable_switch = ToggleSwitch(self)
        self.editable_switch.setChecked(False)
        self.editable_switch.setToolTip(
            "Toggle whether calibration matrix coefficients can be edited"
        )
        self.editable_switch.toggled.connect(self._apply_editable_state)
        header_row.addWidget(self.editable_switch)
        layout.addLayout(header_row)

        # Matrix table (4 x 3 for 2D, 4 x 4 for 3D; or ncols x 4 when viewing K+)
        self.table = QTableWidget(4, self.ncols, self)
        self.table.setHorizontalHeaderLabels(list(self._col_headers))
        self.table.setVerticalHeaderLabels(list(self.ROW_LABELS))
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Fixed
        )
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setFixedHeight(34 * 4 + 40)
        self.table.itemChanged.connect(self._on_table_item_changed)
        layout.addWidget(self.table)

        # Live numerical diagnostics readout (condition number kappa(K))
        self.diag_label = QLabel("", self)
        self.diag_label.setObjectName("MutedLabel")
        layout.addWidget(self.diag_label)

        self.status_label = QLabel(
            f"Click Save to apply these coefficients to the active {method} calibration.",
            self,
        )
        self.status_label.setObjectName("MutedLabel")
        layout.addWidget(self.status_label)

        # Action buttons: Save, Load, Export, Cancel (uniform standard style + orange icons)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_save = QPushButton("Save", self)
        self.btn_save.setIcon(app.icons.get("save", size=18))
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setToolTip(
            f"Apply these calibration coefficients to the active {method} session"
        )
        self.btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(self.btn_save)

        self.btn_load = QPushButton("Load", self)
        self.btn_load.setIcon(app.icons.get("download_file", size=18))
        self.btn_load.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load.setToolTip(
            f"Load a 4POLAR {self.dim}D calibration matrix (.txt) from disk"
        )
        self.btn_load.clicked.connect(self._on_load)
        btn_row.addWidget(self.btn_load)

        self.btn_export = QPushButton("Export", self)
        self.btn_export.setIcon(app.icons.get("open_in_new", size=18))
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.setToolTip(
            f"Export calibration matrix to a .txt file (default: {default_4polar_export_filename(self.dim)})"
        )
        self.btn_export.clicked.connect(self._on_export)
        btn_row.addWidget(self.btn_export)

        btn_row.addStretch(1)

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setIcon(app.icons.get("close", size=18))
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setToolTip("Close without modifying active calibration data")
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        layout.addLayout(btn_row)
        apply_uniform_icon_spacing(self)

        # Populate with active calibration matrix (or theoretical default)
        initial = getattr(getattr(app, "CD", None), "Kmat", None)
        if initial is None or np.asarray(initial).shape != (4, self.ncols):
            fallback = Calibration(method, interactive=False)
            initial = (
                fallback.Kmat
                if fallback.Kmat is not None
                else np.zeros((4, self.ncols), dtype=np.float64)
            )
            self._matrix_name = fallback.name.strip() or self._matrix_name
        self.set_matrix(np.asarray(initial, dtype=np.float64), name=self._matrix_name)
        self._apply_editable_state(self.editable_switch.isChecked())

    @property
    def condition_number(self) -> float:
        """Latest computed 2-norm condition number ``kappa(K)``."""
        return self._condition_number

    @staticmethod
    def _format_cell(val: float) -> str:
        if abs(val) < 1e-12:
            return "0"
        if abs(val - round(val, 4)) < 1e-9:
            return f"{val:.4f}"
        return f"{val:.6g}"

    def _update_title_label(self) -> None:
        if self.show_pinv_switch.isChecked():
            self.title_label.setText(
                f"{self._matrix_name} \u2014 K\u207A   ({self.ncols} \u00D7 4)"
            )
        else:
            self.title_label.setText(
                f"{self._matrix_name}   (4 \u00D7 {self.ncols})"
            )

    def _update_diagnostics(self, matrix: Optional[np.ndarray]) -> None:
        danger_color = get_palette().danger_text
        if matrix is None:
            self._condition_number = float("nan")
            self.diag_label.setStyleSheet(
                f"color: {danger_color}; font-weight: 600;"
            )
            self.diag_label.setText(
                "Condition number \u03BA(K): invalid cell entry \u2014 enter finite numbers."
            )
            return
        try:
            cond = float(np.linalg.cond(matrix))
        except np.linalg.LinAlgError:
            cond = float("inf")
        self._condition_number = cond
        if not np.isfinite(cond) or cond > 1e12:
            self.diag_label.setStyleSheet(
                f"color: {danger_color}; font-weight: 600;"
            )
            self.diag_label.setText(
                "Condition number \u03BA(K) = \u221E  \u2014  singular matrix (cannot invert reliably)."
            )
        elif cond > self.ILL_CONDITIONED_THRESHOLD:
            self.diag_label.setStyleSheet(f"color: {ORANGE[0]}; font-weight: 600;")
            self.diag_label.setText(
                f"Condition number \u03BA(K) = {cond:.2f}  \u2014  ill-conditioned (check calibration coefficients)."
            )
        else:
            self.diag_label.setStyleSheet("")
            self.diag_label.setText(
                f"Condition number \u03BA(K) = {cond:.2f}  (well-conditioned)"
            )

    def _populate_table(
        self,
        matrix: np.ndarray,
        *,
        row_labels: Sequence[str],
        col_labels: Sequence[str],
        editable: bool,
    ) -> None:
        nrows, ncols = matrix.shape
        self._populating = True
        try:
            self.table.setRowCount(nrows)
            self.table.setColumnCount(ncols)
            self.table.setVerticalHeaderLabels(list(row_labels))
            self.table.setHorizontalHeaderLabels(list(col_labels))
            self.table.setFixedHeight(34 * nrows + 40)
            for r in range(nrows):
                for c in range(ncols):
                    item = QTableWidgetItem(self._format_cell(float(matrix[r, c])))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    if editable:
                        flags |= Qt.ItemFlag.ItemIsEditable
                    item.setFlags(flags)
                    self.table.setItem(r, c, item)
        finally:
            self._populating = False

    def set_matrix(self, matrix: np.ndarray, *, name: Optional[str] = None) -> None:
        """Populate the table with ``matrix`` of shape ``(4, ncols)``."""
        arr = np.asarray(matrix, dtype=np.float64)
        if arr.shape != (4, self.ncols):
            raise ValueError(
                f"Expected shape (4, {self.ncols}), got {arr.shape}"
            )
        self._k_matrix = arr.copy()
        if name is not None:
            self._matrix_name = name
        if self.show_pinv_switch.isChecked():
            self.show_pinv_switch.blockSignals(True)
            self.show_pinv_switch.setChecked(False)
            self.show_pinv_switch.blockSignals(False)
            self.editable_switch.setEnabled(True)
        self._update_title_label()
        self._populate_table(
            self._k_matrix,
            row_labels=self.ROW_LABELS,
            col_labels=self._col_headers,
            editable=self.editable_switch.isChecked(),
        )
        self._apply_editable_state(self.editable_switch.isChecked())
        self._update_diagnostics(self._k_matrix)

    def _on_table_item_changed(self, _item: QTableWidgetItem) -> None:
        if self._populating or self.show_pinv_switch.isChecked():
            return
        try:
            mat = self._read_table_k_matrix()
        except ValueError:
            self._update_diagnostics(None)
            return
        self._k_matrix = mat
        self._loaded_file_path = None
        self._update_diagnostics(mat)

    def _on_show_pinv_toggled(self, show_pinv: bool) -> None:
        if show_pinv:
            try:
                k_mat = self._read_table_k_matrix()
                pinv_mat = np.linalg.pinv(k_mat)
            except Exception as exc:
                self.show_pinv_switch.blockSignals(True)
                self.show_pinv_switch.setChecked(False)
                self.show_pinv_switch.blockSignals(False)
                prompt_action(
                    self,
                    f"Cannot compute pseudo-inverse K\u207A:\n{exc}",
                    ("OK",),
                    title="Invalid Calibration Matrix",
                    pixmap=self.app.icons.pixmap("matrix", size=32),
                )
                return
            self._k_matrix = k_mat
            self.editable_switch.setEnabled(False)
            self._update_title_label()
            self._populate_table(
                pinv_mat,
                row_labels=self._col_headers,
                col_labels=self.ROW_LABELS,
                editable=False,
            )
            self._apply_editable_state(False)
            self._update_diagnostics(self._k_matrix)
            self.status_label.setText(
                "Viewing read-only pseudo-inverse K\u207A (toggle off to edit K)."
            )
        else:
            self.editable_switch.setEnabled(True)
            self._update_title_label()
            self._populate_table(
                self._k_matrix,
                row_labels=self.ROW_LABELS,
                col_labels=self._col_headers,
                editable=self.editable_switch.isChecked(),
            )
            self._apply_editable_state(self.editable_switch.isChecked())
            self._update_diagnostics(self._k_matrix)
            self.status_label.setText(
                f"Click Save to apply these coefficients to the active {self.method} calibration."
            )

    def _apply_editable_state(self, editable: bool) -> None:
        effective = bool(editable) and not self.show_pinv_switch.isChecked()
        self.table.setEditTriggers(
            (
                QAbstractItemView.EditTrigger.DoubleClicked
                | QAbstractItemView.EditTrigger.SelectedClicked
                | QAbstractItemView.EditTrigger.EditKeyPressed
                | QAbstractItemView.EditTrigger.AnyKeyPressed
            )
            if effective
            else QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self._populating = True
        try:
            for r in range(self.table.rowCount()):
                for c in range(self.table.columnCount()):
                    item = self.table.item(r, c)
                    if item is None:
                        continue
                    flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    if effective:
                        flags |= Qt.ItemFlag.ItemIsEditable
                    item.setFlags(flags)
        finally:
            self._populating = False

    def _read_table_k_matrix(self) -> np.ndarray:
        arr = np.zeros((4, self.ncols), dtype=np.float64)
        for r in range(4):
            for c in range(self.ncols):
                item = self.table.item(r, c)
                raw = item.text().strip() if item is not None else ""
                try:
                    val = float(raw.replace(",", "."))
                except ValueError as exc:
                    raise ValueError(
                        f"Invalid numeric value {raw!r} at row {r + 1}, column {c + 1}."
                    ) from exc
                if not np.isfinite(val):
                    raise ValueError(
                        f"Non-finite value at row {r + 1}, column {c + 1}."
                    )
                arr[r, c] = val
        return arr

    def read_matrix(self) -> np.ndarray:
        """Parse and validate the calibration matrix ``K`` into a ``(4, ncols)`` float array."""
        if self.show_pinv_switch.isChecked():
            return self._k_matrix.copy()
        mat = self._read_table_k_matrix()
        self._k_matrix = mat
        return mat

    def _on_load(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            f"Load 4POLAR {self.dim}D Calibration Matrix",
            str(self.app.initial_dir()),
            "TXT files (*.txt);;All files (*.*)",
        )
        if not selected:
            return
        path = Path(selected)
        try:
            raw = np.genfromtxt(str(path), dtype=np.float64)
            if raw.shape != (4, self.ncols) or not np.all(np.isfinite(raw)):
                raise ValueError(
                    f"Expected a 4 \u00D7 {self.ncols} finite numeric matrix for {self.method}, "
                    f"got shape {raw.shape}."
                )
        except Exception as exc:
            prompt_action(
                self,
                f"Could not load calibration matrix:\n{exc}",
                ("OK",),
                title="Load Calibration Matrix Failed",
                pixmap=self.app.icons.pixmap("matrix", size=32),
            )
            return
        self._loaded_file_path = path
        self.app.last_opened_dir = path.parent
        self.set_matrix(raw, name=path.stem)
        self.status_label.setText(f"Loaded '{path.name}' — click Save to apply.")

    def _on_export(self) -> None:
        try:
            mat = self.read_matrix()
        except ValueError as exc:
            prompt_action(
                self,
                str(exc),
                ("OK",),
                title="Invalid Matrix Value",
                pixmap=self.app.icons.pixmap("matrix", size=32),
            )
            return
        default_name = default_4polar_export_filename(self.dim)
        default_path = str(self.app.initial_dir() / default_name)
        selected, _ = QFileDialog.getSaveFileName(
            self,
            f"Export 4POLAR {self.dim}D Calibration Matrix",
            default_path,
            "TXT files (*.txt)",
        )
        if not selected:
            return
        try:
            saved = save_4polar_matrix(mat, Path(selected))
        except Exception as exc:
            prompt_action(
                self,
                f"Could not export calibration matrix:\n{exc}",
                ("OK",),
                title="Export Failed",
                pixmap=self.app.icons.pixmap("matrix", size=32),
            )
            return
        self._loaded_file_path = saved
        self._matrix_name = saved.stem
        self._update_title_label()
        self.app.last_opened_dir = saved.parent
        self.status_label.setText(f"Exported calibration matrix to '{saved.name}'.")
        if hasattr(self.app, "_update_status_bar"):
            self.app._update_status_bar(f"Exported calibration matrix to {saved.name}")

    def _on_save(self) -> None:
        try:
            mat = self.read_matrix()
            self.app.CD.set_4polar_matrix(mat, self.dim, name=self._matrix_name)
        except Exception as exc:
            prompt_action(
                self,
                f"Could not apply calibration matrix:\n{exc}",
                ("OK",),
                title="Invalid Calibration Matrix",
                pixmap=self.app.icons.pixmap("matrix", size=32),
            )
            return
        if self._loaded_file_path is not None:
            self.app.custom_calibration_path = str(self._loaded_file_path)
        self.app._update_calib_name_display()
        if hasattr(self.app, "_update_status_bar"):
            self.app._update_status_bar(
                f"Updated {self.method} calibration matrix ({self._matrix_name})"
            )
        self.accept()
