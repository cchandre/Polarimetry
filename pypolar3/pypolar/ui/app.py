"""Main PySide6 desktop application for PyPOLAR."""

from __future__ import annotations

import copy
import logging
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import matplotlib as mpl
from matplotlib import _pylab_helpers
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backend_bases import MouseEvent
from matplotlib.figure import Figure
from mpl_toolkits.axes_grid1 import make_axes_locatable
from PySide6.QtCore import QEvent, QLocale, QObject, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import (
    QActionGroup,
    QCursor,
    QDoubleValidator,
    QGuiApplication,
    QMouseEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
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
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from scipy.ndimage import rotate

from pypolar.config import (
    CONTACT_EMAIL,
    DEFAULT_FIGSIZE_INCHES,
    DEFAULT_SIFT_CONTRAST_THRESHOLD,
    DEFAULT_SIFT_SIGMA,
    DEFAULT_WINDOW_ASPECT,
    DEFAULT_WINDOW_SIZE,
    ICONS_DIR,
    MIN_1PF_DARK_VALUE,
    POLARIMETRY_METHODS,
    SIDEBAR_WIDTH,
    TOOL_RAIL_WIDTH,
    URL_CITE,
    URL_FRESNEL,
    URL_GITHUB,
    URL_PUBLICATIONS,
    URL_WIKI,
    __version__,
    __version_date__,
)
from pypolar.core.analysis import (
    AnalysisParams,
    bin_field,
    build_summary_rows,
    compute_contour_orientation_map,
    compute_fields,
    compute_roi_map,
    compute_statistics_row,
    get_slice_roi,
    smooth_contours,
)
from pypolar.core.batch import (
    BatchJobConfig,
    ProcessedStackResult,
    clone_preloaded_inputs,
    validate_batch_matching_files,
)
from pypolar.core.calibration import Calibration
from pypolar.core.presets import AnalysisPreset, load_preset, save_preset
from pypolar.core.math_utils import (
    adjust,
    convex_hull_roi,
    duplicate_roi,
    find_roi_at_point,
    find_roi_interactive_handle,
    fit_ellipse_roi,
    fit_rectangle_roi,
    infer_roi_shape,
    make_ellipse_vertices,
    make_rectangle_vertices,
    move_polygon_vertex,
    resize_box_roi_vertices,
    roi_center,
    roi_oriented_box,
    roi_top_right_corner,
    rotate_points,
    rotate_roi,
    rotate_roi_vertices,
    translate_roi,
)
from pypolar.core.models import (
    COLORWHEEL_TOKEN,
    ROI,
    DataStack,
    Stack,
    Variable,
    resolve_colormap,
)
from pypolar.core.registration import (
    AlignmentResult,
    build_4polar_order_map,
    compute_quadrant_alignment,
    extract_bead_quadrants,
    find_whitelight_file,
    format_registration_error,
    slice_4polar_stack,
)
from pypolar.core.thresholding import compute_auto_threshold
from pypolar.io.pyfig import build_figure_from_pyfig_spec, load_pyfig_payload
from pypolar.io.readers import (
    classify_dropped_paths,
    list_tiff_files,
    load_and_validate_mask_file,
    load_mask_file,
    load_mask_from_file,
    load_registration,
    load_rois_for_stack,
    load_rois_from_file,
    load_tiff_stack,
)
from pypolar.io.writers import (
    append_stats_excel,
    merge_csv_files,
    merge_mat_files,
    save_figure,
    save_mask_png,
    save_registration,
    save_rois_imagej,
    save_stack_csv,
    save_stack_gif,
    save_stack_mat,
)
from pypolar.plotting.figures import (
    SCALE_BAR_COLORS,
    SCALE_BAR_LOCATIONS,
    PlotOptions,
    add_roi_patches,
    apply_figure_theme,
    apply_matplotlib_theme,
    apply_scale_bar,
    build_sticks_collection,
    canvas_xy_to_pixel,
    extract_pixel_modulation,
    fit_axes_to_image,
    plot_composite,
    plot_histogram,
    plot_individual_fit,
    plot_intensity,
    plot_sticks,
    update_histogram_bins_on_figures,
)
from pypolar.plotting.links import FigureLinkManager
from pypolar.plotting.toolbar import (
    PyPOLARCanvasWidget,
    install_pypolar_matplotlib_toolbar,
)
from pypolar.theme import (
    BLUE,
    DEFAULT_FONTNAME,
    ORANGE,
    TEXT_ON_ACCENT,
    TEXT_PRIMARY,
    active_theme_mode,
    apply_theme,
    detect_desktop_theme_mode,
    get_palette,
    normalize_theme_mode,
)
from pypolar.ui.colorbar_dialog import ColorbarDialog
from pypolar.ui.fit_inspector import LiveFitInspectorDialog
from pypolar.ui.dialogs import (
    CalibrationDialog,
    CalibrationMatrixDialog,
    CropManagerDialog,
    RegistrationParamsDialog,
    RegistrationQualityDialog,
)
from pypolar.ui.platform_integration import (
    collect_system_info,
    configure_windows_app_id,
    format_citation_text,
    format_shortcut,
    format_system_info,
    load_bundled_fonts,
    open_pdf_guide,
    open_web,
    rebuild_recent_menu,
    register_file_associations,
    send_bug_report_email,
    setup_menubar,
    show_update_dialog,
)
from pypolar.ui.results_panel import (
    DockedFiguresWidget,
    SummaryTableWidget,
    UndockedFigureWindow,
)
from pypolar.ui.roi_dialogs import (
    EnlargeROIDialog,
    RotateROIDialog,
    ScaleROIDialog,
    SpecifyROIDialog,
    TranslateROIDialog,
)
from pypolar.ui.roi_manager import ROIManager
from pypolar.ui.settings import (
    AppSettings,
    SettingsStore,
    prune_missing_paths,
    update_recent_paths,
)
from pypolar.ui.widgets import (
    ICON_TEXT_GAP_PX,
    CardFrame,
    ColormapSwatch,
    FlowLayout,
    IconRegistry,
    IconToolButton,
    SectionLabel,
    SidebarToggleWedge,
    ToggleSwitch,
    apply_uniform_icon_spacing,
    install_close_shortcut,
    install_hover_icon,
    prompt_action,
)
from pypolar.ui.workers import (
    BatchAnalysisWorker,
    RegistrationOptimizeWorker,
)

logger = logging.getLogger(__name__)


def _configure_matplotlib() -> None:
    """Configure Matplotlib to use QtAgg with PyPOLAR defaults."""
    mpl.use("QtAgg")
    install_pypolar_matplotlib_toolbar()
    plt.rcParams["font.size"] = 13
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["image.origin"] = "upper"
    plt.rcParams["figure.max_open_warning"] = 100
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["savefig.bbox"] = "tight"
    plt.rcParams["savefig.dpi"] = 100
    plt.ion()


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


class _ClampedDoubleValidator(QDoubleValidator):
    """C-locale ``QDoubleValidator`` that clamps out-of-range input on ``fixup``."""

    def __init__(
        self,
        bottom: float,
        top: float,
        default: float,
        decimals: int = 4,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(bottom, top, decimals, parent)
        self.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.setLocale(QLocale.c())
        self._default = float(default)

    def fixup(self, text: str) -> str:
        raw = (text or "").strip().replace(",", ".")
        try:
            val = float(raw)
            if not math.isfinite(val):
                val = self._default
        except ValueError:
            val = self._default
        clamped = max(self.bottom(), min(self.top(), val))
        return f"{clamped:g}"


class _DropOverlay(QFrame):
    """Translucent drop-zone overlay displayed over the workspace during file drag."""

    def __init__(self, icons: IconRegistry, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            f"""
            QFrame {{
                background-color: rgba(21, 24, 28, 210);
                border: 2px dashed {ORANGE[0]};
                border-radius: 12px;
            }}
            QLabel {{
                background: transparent;
                border: none;
            }}
            """
        )
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        icon_lbl = QLabel(self)
        icon_lbl.setPixmap(icons.pixmap("download_file", color=ORANGE[0], size=48))
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_lbl)

        title = QLabel("Drop files or folder to open", self)
        title.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-size: 18px; font-weight: 700;"
        )
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        subtitle = QLabel(
            "Supports .tif / .tiff stacks, folders, .pyfig figures, ROIs (.pyroi/.roi/.zip), .png masks, .pyreg, and .json parameters",
            self,
        )
        subtitle.setStyleSheet("color: #9EA6B5; font-size: 13px;")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)
        self.hide()


class _HScrollStrip(QScrollArea):
    """Single-row horizontal scroll area with optional hidden scrollbar and mouse scrolling."""

    def __init__(
        self, parent: Optional[QWidget] = None, *, show_scrollbar: bool = True
    ) -> None:
        super().__init__(parent)
        self._show_scrollbar = bool(show_scrollbar)
        self._drag_origin_x: Optional[int] = None
        self._drag_start_val: int = 0
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if self._show_scrollbar
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.viewport().setAutoFillBackground(False)
        self.horizontalScrollBar().rangeChanged.connect(
            lambda _min, _max: self.updateGeometry()
        )
        if parent is not None:
            parent.installEventFilter(self)

    def _desired_height(self) -> int:
        inner = self.widget()
        if inner is not None:
            h = max(inner.sizeHint().height(), inner.minimumHeight())
            if inner.maximumHeight() < 16777215:
                h = min(h, inner.maximumHeight())
        else:
            h = 28
        hbar = self.horizontalScrollBar()
        if self._show_scrollbar and hbar.maximum() > 0:
            h += max(10, hbar.sizeHint().height())
        return max(24, h)

    def sizeHint(self) -> QSize:
        inner = self.widget()
        w = inner.sizeHint().width() if inner is not None else 200
        return QSize(w, self._desired_height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self._desired_height())

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)  # type: ignore[arg-type]
            return event.isAccepted()
        return super().event(event)

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)  # type: ignore[arg-type]
            return event.isAccepted()
        return super().viewportEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parent() and event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)  # type: ignore[arg-type]
            return event.isAccepted()
        return super().eventFilter(watched, event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        hbar = self.horizontalScrollBar()
        if hbar.maximum() <= 0:
            event.ignore()
            return
        px = event.pixelDelta()
        ang = event.angleDelta()
        if px.x() != 0:
            delta = px.x()
        elif ang.x() != 0:
            step = max(36, hbar.singleStep() * 2)
            delta = int(round((ang.x() / 120.0) * step))
        elif px.y() != 0:
            delta = px.y()
        elif ang.y() != 0:
            step = max(36, hbar.singleStep() * 2)
            delta = int(round((ang.y() / 120.0) * step))
        else:
            event.ignore()
            return
        if delta == 0:
            total = px.x() + ang.x() + px.y() + ang.y()
            delta = 1 if total > 0 else -1
        hbar.setValue(max(hbar.minimum(), min(hbar.maximum(), hbar.value() - delta)))
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        hbar = self.horizontalScrollBar()
        if (
            event.button() == Qt.MouseButton.LeftButton
            and hbar.maximum() > 0
        ):
            self._drag_origin_x = int(event.position().x())
            self._drag_start_val = hbar.value()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_origin_x is not None:
            hbar = self.horizontalScrollBar()
            dx = int(event.position().x()) - self._drag_origin_x
            hbar.setValue(
                max(hbar.minimum(), min(hbar.maximum(), self._drag_start_val - dx))
            )
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_origin_x is not None:
            self._drag_origin_x = None
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


def _wrap_vertical_scroll(
    parent: QWidget,
    content_object_name: str,
    *,
    margins: Tuple[int, int, int, int],
    spacing: int,
) -> Tuple[QScrollArea, QWidget, QVBoxLayout]:
    """Create a frameless vertical-only QScrollArea inside ``parent``."""
    outer = QVBoxLayout(parent)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)

    scroll = QScrollArea(parent)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setMinimumHeight(0)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    scroll.viewport().setAutoFillBackground(False)

    content = QWidget(scroll)
    content.setObjectName(content_object_name)
    content.setStyleSheet(f"QWidget#{content_object_name} {{ background: transparent; }}")
    layout = QVBoxLayout(content)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)

    scroll.setWidget(content)
    outer.addWidget(scroll)
    return scroll, content, layout


class Polarimetry(QMainWindow):
    """Main PyPOLAR PySide6 window for polarization-resolved microscopy analysis."""

    __version__ = __version__
    __version_date__ = __version_date__

    def __init__(
        self,
        *,
        font_family: str = DEFAULT_FONTNAME,
        initial_theme_mode: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("PyPOLAR")
        self.setMinimumSize(520, 380)
        self.resize(*self._compute_initial_window_size())
        self.setAcceptDrops(True)

        self.icons = IconRegistry(ICONS_DIR)
        self.figsize = DEFAULT_FIGSIZE_INCHES

        # Application state
        self.settings_store = SettingsStore()
        self.recent_paths: List[str] = []
        self.open_mode: str = "Open file"
        self.filelist: List[Path] = []
        self.last_opened_dir: Path = Path.home()
        self.calculated_dark: float = 0.0
        self.removed_intensity: float = 0.0
        self.beads_name: str = ""
        self.contrastThreshold: float = DEFAULT_SIFT_CONTRAST_THRESHOLD
        self.sigma: float = DEFAULT_SIFT_SIGMA
        self.dict_polar = build_4polar_order_map()
        self.polar_dir_value: str = "clockwise"
        self.thrsh_colormap: str = "hot"
        self.crop_limits: Optional[Tuple[int, int, int, int]] = None
        self.registration: Dict[str, Any] = {}
        self.registration_path: str = ""
        self.custom_calibration_path: str = ""
        self._seg_mask: Optional[np.ndarray] = None
        self.maskfolder: Optional[Path] = None
        self.maskfile: Optional[Path] = None
        self.roifolder: Optional[Path] = None
        self.roifile: Optional[Path] = None
        self.figure_links = FigureLinkManager(enabled=True)
        self._workspace_zoom_links = FigureLinkManager(enabled=True)
        self.roi_manager: Optional[ROIManager] = None
        self.crop_window: Optional[CropManagerDialog] = None
        self.calib_window: Optional[CalibrationDialog] = None
        self._reg_quality_dialog: Optional[RegistrationQualityDialog] = None
        self._colorbar_dialog: Optional[ColorbarDialog] = None
        self._undocked_figure_windows: List[UndockedFigureWindow] = []
        self._live_fit_inspector: Optional[LiveFitInspectorDialog] = None
        self._live_fit_cids: List[Tuple[Any, int]] = []
        self._live_fit_event_filters: List[Tuple[Any, QObject]] = []
        self._live_fit_crosshairs: Dict[int, Tuple[Any, Any, Any]] = {}
        self._live_fit_last_click: Optional[Tuple[int, float, float, float]] = None
        self._live_fit_locked_at: float = 0.0
        self._bg_watermark: Optional[np.ndarray] = None
        self.theme_mode: str = active_theme_mode()
        self._font_family: str = font_family
        self._initial_theme_mode: Optional[str] = initial_theme_mode
        self._last_analysis_option: str = "Thresholding"
        self._last_calib_label: str = ""
        self._edge_tab_widget: Optional[QWidget] = None
        self._edge_undocked_window: Optional[QMainWindow] = None
        self._edge_dock_btn: Optional[IconToolButton] = None
        self._edge_close_btn: Optional[IconToolButton] = None
        self._analysis_worker: Optional[BatchAnalysisWorker] = None
        self._reg_worker: Optional[RegistrationOptimizeWorker] = None
        self._batch_errors: List[str] = []
        self._batch_is_folder: bool = False
        self._cid1: Optional[int] = None
        self._cid2: Optional[int] = None
        self._cid3: Optional[int] = None
        self._cid_key: Optional[int] = None
        self._cid_scroll: Optional[int] = None
        self._crosshair_canvas: Optional[Any] = None
        self._crosshair_lines: List[Any] = []
        self._adding_roi: bool = False
        self.roi_shape: str = "Polygon / Freeform"
        self._roi_shape_actions: Dict[str, List[Any]] = {}
        self._roi_draw_angle: float = 0.0
        self._roi_preview_line: Optional[Any] = None
        self._roi_last_cursor: Optional[Tuple[float, float]] = None
        self._roi_hover_key: Optional[Tuple[Any, ...]] = None
        self._roi_hover_ax: Optional[Any] = None
        self._roi_hover_canvas: Optional[Any] = None
        self._roi_hover_artists: List[Any] = []
        self._direct_drag_idx: Optional[int] = None
        self._direct_drag_mode: Optional[str] = None  # "center", "rotate", "resize", "vertex"
        self._direct_drag_ax: Optional[Any] = None
        self._direct_drag_canvas: Optional[Any] = None
        self._direct_drag_orig_verts: Optional[np.ndarray] = None
        self._direct_drag_orig_label: Optional[Tuple[float, float]] = None
        self._direct_drag_orig_roi: Optional[Dict[str, Any]] = None
        self._direct_drag_center: Optional[Tuple[float, float]] = None
        self._direct_drag_corner: Optional[Tuple[float, float]] = None
        self._direct_drag_local: Optional[Tuple[int, int]] = None
        self._direct_drag_vertex_idx: Optional[int] = None
        self._direct_drag_start_xy: Tuple[float, float] = (0.0, 0.0)
        self._direct_drag_start_angle: float = 0.0
        self._direct_drag_delta_xy: Tuple[float, float] = (0.0, 0.0)
        self._direct_drag_delta_deg: float = 0.0
        self._direct_drag_result_verts: Optional[np.ndarray] = None
        self._direct_drag_result_label: Optional[Tuple[float, float]] = None
        self._direct_drag_result_angle: Optional[float] = None
        self._direct_drag_artists: List[Any] = []
        self._computing_angle: bool = False
        self._roi_undo_stack: List[List[Dict[str, Any]]] = []
        self._roi_redo_stack: List[List[Dict[str, Any]]] = []
        self._roi_history_limit: int = 50
        self._highlighted_roi_indx: Optional[int] = None

        register_file_associations(self)
        setup_menubar(self)
        self._build_ui()
        self._build_status_bar()
        self.startup()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        background = self._load_background_image()
        self.sidebar = self._build_sidebar()
        root_layout.addWidget(self.sidebar)

        self.mini_sidebar = self._build_mini_sidebar()
        self.mini_sidebar.setVisible(False)
        root_layout.addWidget(self.mini_sidebar)

        # Slim edge rail hosting the collapsible sidebar toggle wedge
        wedge_rail = QWidget(central)
        wedge_rail.setObjectName("SidebarWedgeRail")
        wedge_rail.setFixedWidth(14)
        wedge_layout = QVBoxLayout(wedge_rail)
        wedge_layout.setContentsMargins(0, 0, 0, 0)
        wedge_layout.setSpacing(0)
        wedge_layout.addStretch(1)
        self.sidebar_toggle_btn = SidebarToggleWedge(wedge_rail)
        self.sidebar_toggle_btn.clicked.connect(lambda _c=False: self.toggle_sidebar())
        wedge_layout.addWidget(self.sidebar_toggle_btn)
        wedge_layout.addStretch(1)
        self._update_sidebar_toggle_ui(True)
        root_layout.addWidget(wedge_rail)

        self.tabs = QTabWidget(central)
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setMinimumSize(0, 0)
        self.tabs.addTab(self._build_intensity_tab(background), "Intensity")
        self.tabs.addTab(
            self._build_thresholding_tab(background), "Thresholding / Mask"
        )
        self.summary_table_widget: Optional[SummaryTableWidget] = None
        self.docked_figures_widget: Optional[DockedFiguresWidget] = None
        self.tabs.addTab(self._build_options_tab(), "Options")
        self.tabs.addTab(self._build_advanced_tab(), "Advanced")
        self.tabs.addTab(self._build_about_tab(), "About")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.currentChanged.connect(self._update_tab_bar_accent)

        # Compact one-click Dark / Light theme toggle in the top-right corner of the tab bar
        corner = QWidget(self.tabs)
        corner.setObjectName("TabCornerWidget")
        corner.setStyleSheet("QWidget#TabCornerWidget { background: transparent; }")
        corner_layout = QHBoxLayout(corner)
        corner_layout.setContentsMargins(0, 2, 10, 2)
        corner_layout.setSpacing(0)
        self.theme_toggle_btn = QPushButton(corner)
        self.theme_toggle_btn.setObjectName("ThemeToggleButton")
        self.theme_toggle_btn.setProperty("variant", "ghost-icon")
        self.theme_toggle_btn.setFixedSize(28, 28)
        self.theme_toggle_btn.setIconSize(QSize(16, 16))
        self.theme_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_toggle_btn.clicked.connect(self.toggle_theme_mode)
        self._update_theme_toggle_button()
        corner_layout.addWidget(
            self.theme_toggle_btn, alignment=Qt.AlignmentFlag.AlignVCenter
        )
        self.tabs.setCornerWidget(corner, Qt.Corner.TopRightCorner)

        root_layout.addWidget(self.tabs, stretch=1)

        self._drop_overlay = _DropOverlay(self.icons, self.tabs)
        self._couple_workspace_canvases()
        apply_uniform_icon_spacing(self)

    _DEFAULT_READY_STATUS: str = (
        "Ready — select a method, open, or drag & drop a TIFF file or folder."
    )

    def _build_status_bar(self) -> None:
        sb = self.statusBar()
        self.status_label = QLabel(self._DEFAULT_READY_STATUS, self)
        self.status_label.setMinimumWidth(0)
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        sb.addWidget(self.status_label, stretch=1)

        self._status_reset_timer = QTimer(self)
        self._status_reset_timer.setSingleShot(True)
        self._status_reset_timer.timeout.connect(self._update_status_bar)

        self.batch_progress = QProgressBar(self)
        self.batch_progress.setFixedWidth(180)
        self.batch_progress.setVisible(False)
        sb.addPermanentWidget(self.batch_progress)

        self.cancel_batch_button = QPushButton("Cancel", self)
        self.cancel_batch_button.setProperty("variant", "danger")
        self.cancel_batch_button.setFixedHeight(22)
        self.cancel_batch_button.setStyleSheet(
            "QPushButton { padding: 1px 10px; min-height: 18px; max-height: 18px; "
            "font-size: 11px; border-radius: 4px; }"
        )
        self.cancel_batch_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_batch_button.setToolTip("Cancel the running analysis batch")
        self.cancel_batch_button.setVisible(False)
        self.cancel_batch_button.clicked.connect(self.cancel_analysis)
        sb.addPermanentWidget(self.cancel_batch_button)

        # At-a-glance status bar HUD pills
        self.hud_method_pill = QLabel("1PF", self)
        self.hud_method_pill.setObjectName("StatusPillAccent")
        self.hud_method_pill.setToolTip("Active polarimetry method")
        sb.addPermanentWidget(self.hud_method_pill)

        self.hud_size_pill = QLabel("", self)
        self.hud_size_pill.setObjectName("StatusPill")
        self.hud_size_pill.setToolTip("Loaded stack dimensions (width × height × slices)")
        self.hud_size_pill.setVisible(False)
        sb.addPermanentWidget(self.hud_size_pill)

        self.hud_dark_pill = QLabel("Dark 0", self)
        self.hud_dark_pill.setObjectName("StatusPill")
        self.hud_dark_pill.setToolTip("Dark signal value subtracted from intensity")
        sb.addPermanentWidget(self.hud_dark_pill)

        self.hud_offset_pill = QLabel("Offset 0\u00B0", self)
        self.hud_offset_pill.setObjectName("StatusPill")
        self.hud_offset_pill.setToolTip("Polarization offset angle (degrees)")
        sb.addPermanentWidget(self.hud_offset_pill)

        self.hud_polar_pill = QLabel(self)
        self.hud_polar_pill.setObjectName("StatusPill")
        self.hud_polar_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb.addPermanentWidget(self.hud_polar_pill)

        self.hud_polar4_pill = QLabel("", self)
        self.hud_polar4_pill.setObjectName("StatusPill")
        self.hud_polar4_pill.setToolTip("4POLAR quadrant order (0\u00B0, 90\u00B0, 45\u00B0, 135\u00B0)")
        self.hud_polar4_pill.setVisible(False)
        sb.addPermanentWidget(self.hud_polar4_pill)

        self.hud_bin_pill = QLabel("", self)
        self.hud_bin_pill.setObjectName("StatusPill")
        self.hud_bin_pill.setToolTip("Active spatial binning")
        self.hud_bin_pill.setVisible(False)
        sb.addPermanentWidget(self.hud_bin_pill)

    def _load_background_image(self) -> Optional[np.ndarray]:
        bg_path = ICONS_DIR / "blur_circular-512.png"
        self._bg_watermark = plt.imread(bg_path) if bg_path.exists() else None
        return self._bg_watermark

    def _render_empty_canvas(
        self,
        ax: plt.Axes,
        fig: Figure,
        canvas_widget: PyPOLARCanvasWidget,
    ) -> None:
        """Render the circular watermark and subtle empty-state prompt on an idle canvas."""
        p = get_palette(self.theme_mode)
        fig.set_facecolor(p.plot_bg)
        ax.clear()
        ax.set_axis_off()
        if self._bg_watermark is not None:
            ax.imshow(
                self._bg_watermark,
                cmap="gray",
                interpolation="bicubic",
                alpha=0.06 if p.mode == "light" else 0.08,
            )
            fit_axes_to_image(
                ax, self._bg_watermark.shape[1], self._bg_watermark.shape[0]
            )
        ax.text(
            0.5,
            0.09,
            "Drag and drop a TIFF file or folder here, or use Open Data menu",
            transform=ax.transAxes,
            ha="center",
            va="center",
            color=p.text_secondary,
            fontsize=11,
            fontweight="normal",
            alpha=0.88,
        )
        canvas_widget.canvas.draw_idle()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame(self)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        sidebar.setMinimumHeight(0)

        self._sidebar_scroll, self._sidebar_content, layout = _wrap_vertical_scroll(
            sidebar,
            "SidebarScrollContent",
            margins=(12, 6, 12, 14),
            spacing=9,
        )
        content = self._sidebar_content

        # Brand header
        brand_btn = QPushButton(content)
        brand_btn.setObjectName("SidebarBrandButton")
        self._sidebar_brand_btn = brand_btn
        brand_btn.setProperty("variant", "ghost")
        brand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        brand_btn.setToolTip(
            "Workflow:\n"
            "• Select a polarimetry method\n"
            "• Open a .tif/.tiff stack, folder, or .pyfig figure\n"
            "• Choose Thresholding, Mask, or ROI mode\n"
            "• Optionally draw ROIs and click Run Analysis"
        )
        brand_btn.clicked.connect(self.toggle_about_tab)

        brand_row = QHBoxLayout(brand_btn)
        brand_row.setContentsMargins(2, 0, 2, 2)
        brand_row.setSpacing(4)
        logo_lbl = QLabel(brand_btn)
        logo_lbl.setFixedSize(24, 24)
        logo_lbl.setPixmap(self.icons.pixmap("blur_circular", color=ORANGE[0], size=24))
        brand_row.addWidget(logo_lbl)
        title_lbl = QLabel("PyPOLAR", brand_btn)
        title_lbl.setObjectName("BrandTitle")
        title_lbl.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
        )
        self._brand_title_label = title_lbl
        brand_row.addWidget(title_lbl)
        brand_row.addStretch(1)
        ver_badge = QLabel(f"v{self.__version__}", brand_btn)
        ver_badge.setObjectName("VersionBadge")
        ver_badge.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
        )
        self._version_badge_label = ver_badge
        brand_row.addWidget(ver_badge)
        brand_btn.setFixedHeight(36)
        layout.addWidget(brand_btn)

        # Workflow section
        layout.addWidget(SectionLabel("Workflow", content))

        def _add_labeled_combo(lbl: QLabel, combo: QComboBox) -> None:
            pair = QVBoxLayout()
            pair.setContentsMargins(0, 0, 0, 0)
            pair.setSpacing(3)
            pair.addWidget(lbl)
            pair.addWidget(combo)
            layout.addLayout(pair)

        method_lbl = QLabel("Polarimetry Method", content)
        method_lbl.setObjectName("MutedLabel")
        self._sidebar_method_lbl = method_lbl

        self.method_combo = QComboBox(content)
        self.method_combo.setIconSize(QSize(18, 18))
        microscope_icon = self.icons.get("microscope", size=18)
        for method_name in POLARIMETRY_METHODS:
            self.method_combo.addItem(microscope_icon, method_name)
        self.method_combo.setToolTip(
            "1PF: one-photon fluorescence\n"
            "CARS: coherent anti-Stokes Raman scattering\n"
            "SRS: stimulated Raman scattering\n"
            "SHG: second-harmonic generation\n"
            "2PF: two-photon fluorescence\n"
            "4POLAR 2D / 3D: 4-channel polarization fluorescence"
        )
        self.method_combo.currentTextChanged.connect(self.method_dropdown_callback)
        _add_labeled_combo(method_lbl, self.method_combo)

        # Data source selector (styled identically to Polarimetry Method & Analysis Mode)
        open_lbl = QLabel("Open Data", content)
        open_lbl.setObjectName("MutedLabel")
        self._sidebar_open_lbl = open_lbl

        self.open_combo = QComboBox(content)
        self.open_combo.setIconSize(QSize(18, 18))
        self.open_combo.addItem(
            self.icons.get("photo_fill", size=18), "Open File...", "Open file"
        )
        self.open_combo.addItem(
            self.icons.get("folder_open", size=18), "Open Folder...", "Open folder"
        )
        self.open_combo.addItem(
            self.icons.get("imagesmode", size=18), "Open Figure...", "Open figure"
        )
        self.open_combo.setToolTip(
            "Open a TIFF stack file, a folder of TIFF stacks, or a saved .pyfig figure"
        )
        self.open_combo.activated.connect(self._on_open_combo_activated)
        _add_labeled_combo(open_lbl, self.open_combo)

        mode_lbl = QLabel("Analysis Mode", content)
        mode_lbl.setObjectName("MutedLabel")
        self._sidebar_mode_lbl = mode_lbl

        self.option_combo = QComboBox(content)
        self.option_combo.setIconSize(QSize(18, 18))
        for icon_stem, label in (
            ("threshold", "Thresholding"),
            ("mask", "Mask"),
            ("roi", "ROI"),
        ):
            self.option_combo.addItem(self.icons.get(icon_stem, size=18), label)
        self.option_combo.setEnabled(False)
        self.option_combo.setToolTip(
            "Select intensity thresholding, segmentation mask (.png), "
            "or pre-saved ROI files for single or batch analysis"
        )
        self.option_combo.activated.connect(self._on_option_activated)
        _add_labeled_combo(mode_lbl, self.option_combo)

        # Regions of interest section
        layout.addWidget(SectionLabel("Regions of interest", content))

        roi_split = QFrame(content)
        self._sidebar_roi_split = roi_split
        roi_split.setObjectName("SplitButtonGroup")
        roi_split_layout = QHBoxLayout(roi_split)
        roi_split_layout.setContentsMargins(0, 0, 0, 0)
        roi_split_layout.setSpacing(0)

        self.add_roi_button = QPushButton("Add ROI", roi_split)
        self.add_roi_button.setIcon(
            self.icons.get(
                "roi", size=18, active_color=TEXT_ON_ACCENT
            )
        )
        self.add_roi_button.setIconSize(QSize(18, 18))
        self.add_roi_button.setCheckable(True)
        self.add_roi_button.setProperty("variant", "split-left")
        self.add_roi_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_add_roi_tooltip()
        self.add_roi_button.clicked.connect(self.add_roi_callback)
        self.add_roi_button.toggled.connect(self._sync_mini_add_roi_state)
        roi_split_layout.addWidget(self.add_roi_button, stretch=1)

        split_divider = QFrame(roi_split)
        split_divider.setObjectName("SplitDivider")
        split_divider.setFrameShape(QFrame.Shape.VLine)
        roi_split_layout.addWidget(split_divider)

        self.roi_options_button = QPushButton(roi_split)
        self.roi_options_button.setIcon(self.icons.get("gear", size=18))
        self.roi_options_button.setIconSize(QSize(18, 18))
        self.roi_options_button.setFixedWidth(36)
        self.roi_options_button.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding
        )
        self.roi_options_button.setProperty("variant", "split-right")
        self.roi_options_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.roi_options_button.setToolTip(
            "ROI Options:\n"
            "\u2022 Choose ROI Shape (Polygon / Freeform, Rectangle, Ellipse)\n"
            "\u2022 Specify, Rotate, Translate, Scale, Enlarge / Shrink\n"
            "\u2022 Fit Rectangle, Fit Ellipse, Convex Hull, Duplicate\n"
            "\u2022 Hover an ROI center to move it, or its top-right corner to rotate it\n"
            "\u2022 Right-click any ROI on Intensity or Thresholding / Mask tab for quick options"
        )

        roi_opt_menu = QMenu(self.roi_options_button)
        self._populate_roi_shape_submenu(roi_opt_menu)
        roi_opt_menu.addAction(
            self.icons.get("build", size=16), "Specify...", self.roi_specify_callback
        )
        roi_opt_menu.addSeparator()
        roi_opt_menu.addAction(
            self.icons.get("clockwise", size=16),
            "Rotate...",
            self.roi_rotate_dialog_callback,
        )
        roi_opt_menu.addAction(
            self.icons.get("pan", size=16),
            "Translate...",
            self.roi_translate_dialog_callback,
        )
        roi_opt_menu.addAction(
            self.icons.get("crop", size=16),
            "Scale...",
            self.roi_scale_dialog_callback,
        )
        roi_opt_menu.addAction(
            self.icons.get("zoom", size=16),
            "Enlarge / Shrink...",
            self.roi_enlarge_dialog_callback,
        )
        roi_opt_menu.addSeparator()
        roi_opt_menu.addAction(
            self.icons.get("roi", size=16),
            "Fit Rectangle",
            self.roi_fit_rectangle_callback,
        )
        roi_opt_menu.addAction(
            self.icons.get("roi", size=16),
            "Fit Ellipse",
            self.roi_fit_ellipse_callback,
        )
        roi_opt_menu.addAction(
            self.icons.get("mask", size=16),
            "Convex Hull",
            self.roi_convex_hull_callback,
        )
        roi_opt_menu.addSeparator()
        roi_opt_menu.addAction(
            self.icons.get("copy_table", size=16),
            "Duplicate ROI(s)",
            self.roi_duplicate_callback,
        )
        roi_opt_menu.addAction(
            "Select All ROIs", lambda: self.roi_set_all_selected(True)
        )
        roi_opt_menu.addAction(
            "Select None", lambda: self.roi_set_all_selected(False)
        )
        roi_opt_menu.addAction(
            self.icons.get("open_in_new", size=16),
            "Export ImageJ (.zip / .roi)...",
            self.roi_export_imagej_callback,
        )
        roi_opt_menu.addAction(
            self.icons.get("delete_forever", size=16),
            "Delete All ROIs",
            self.roi_delete_all_callback,
        )
        self._roi_options_menu = roi_opt_menu
        self.roi_options_button.clicked.connect(
            lambda _checked=False: self._roi_options_menu.exec(
                roi_split.mapToGlobal(QPoint(0, roi_split.height()))
            )
        )
        roi_split_layout.addWidget(self.roi_options_button)
        layout.addWidget(roi_split)

        roi_mgr_btn = QPushButton("ROI Manager", content)
        self._sidebar_roi_mgr_btn = roi_mgr_btn
        roi_mgr_btn.setIcon(self.icons.get("format_list", size=18))
        roi_mgr_btn.setIconSize(QSize(18, 18))
        roi_mgr_btn.setProperty("variant", "sidebar")
        roi_mgr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        roi_mgr_btn.setToolTip(
            f"Open tabular ROI Manager to edit, save, load, or delete ROIs ({format_shortcut('Ctrl+M')})"
        )
        roi_mgr_btn.clicked.connect(self.roimanager_callback)
        layout.addWidget(roi_mgr_btn)

        # Figures section
        layout.addWidget(SectionLabel("Figures", content))

        crop_mgr_btn = QPushButton("Crop Manager", content)
        self._sidebar_crop_mgr_btn = crop_mgr_btn
        crop_mgr_btn.setIcon(self.icons.get("crop", size=18))
        crop_mgr_btn.setIconSize(QSize(18, 18))
        crop_mgr_btn.setProperty("variant", "sidebar")
        crop_mgr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        crop_mgr_btn.setToolTip(
            "Open Crop Manager to crop, resize, reset, or create ROIs from figures"
        )
        crop_mgr_btn.clicked.connect(self.crop_figures_callback)
        layout.addWidget(crop_mgr_btn)

        # Compact minimum gap between Figures and Actions that still stretches on tall windows
        fig_to_actions = QVBoxLayout()
        fig_to_actions.setContentsMargins(0, 0, 0, 0)
        fig_to_actions.setSpacing(0)
        fig_to_actions.addStretch(1)
        self._sidebar_actions_lbl = SectionLabel("Actions", content)
        fig_to_actions.addWidget(self._sidebar_actions_lbl)
        layout.addLayout(fig_to_actions, stretch=1)

        self.analysis_button = QPushButton("Run Analysis", content)
        self.analysis_button.setIcon(
            self.icons.get("play", color="#FFFFFF", size=18)
        )
        self.analysis_button.setIconSize(QSize(18, 18))
        self.analysis_button.setProperty("variant", "primary")
        self.analysis_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.analysis_button.setToolTip(
            f"Perform polarimetry analysis on active file or folder ({format_shortcut('Ctrl+R')})"
        )
        self.analysis_button.clicked.connect(self.analysis_callback)
        layout.addWidget(self.analysis_button)

        close_figs_btn = QPushButton("Close Figures", content)
        self._sidebar_close_figs_btn = close_figs_btn
        close_figs_btn.setProperty("variant", "danger")
        p_init = get_palette(self.theme_mode)
        install_hover_icon(
            close_figs_btn,
            self.icons.get("close", color=p_init.danger_text, size=18),
            self.icons.get("close", color="#FFFFFF", size=18),
        )
        close_figs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_figs_btn.setToolTip(
            f"Close all open Matplotlib figures ({format_shortcut('Ctrl+Shift+W')})"
        )
        close_figs_btn.clicked.connect(self.close_all_figures)
        layout.addWidget(close_figs_btn)

        return sidebar

    def _make_mini_gap(self, parent: QWidget, default_height: int) -> QWidget:
        """Create a transparent vertical spacer container for the compact mini sidebar."""
        gap = QWidget(parent)
        gap.setStyleSheet("background: transparent;")
        gap.setFixedHeight(max(0, default_height))
        return gap

    def _build_mini_sidebar(self) -> QFrame:
        """Compact single-column icon rail aligned vertically with the full left sidebar."""
        rail = QFrame(self)
        rail.setObjectName("MiniSidebar")
        rail.setFixedWidth(68)
        rail.setMinimumHeight(0)

        (
            self._mini_sidebar_scroll,
            self._mini_sidebar_content,
            layout,
        ) = _wrap_vertical_scroll(
            rail,
            "MiniSidebarScrollContent",
            margins=(0, 6, 0, 14),
            spacing=0,
        )
        content = self._mini_sidebar_content

        # 1. PyPOLAR Logo (aligned with brand header)
        self.mini_logo_btn = IconToolButton(
            self.icons.get("blur_circular", color=ORANGE[0], size=28),
            tooltip=f"PyPOLAR v{self.__version__} — click to open About tab",
            parent=content,
            variant="ghost-icon",
            size=36,
        )
        self.mini_logo_btn.setIconSize(QSize(28, 28))
        self.mini_logo_btn.clicked.connect(self.toggle_about_tab)
        layout.addWidget(self.mini_logo_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Gap matching Workflow header + Polarimetry Method label
        self._mini_gap_brand_to_method = self._make_mini_gap(content, 52)
        layout.addWidget(self._mini_gap_brand_to_method)

        # 2. Polarimetry Method
        self.mini_method_btn = IconToolButton(
            self.icons.get("microscope", size=18),
            tooltip=f"Polarimetry Method: {self.method_combo.currentText()}",
            parent=content,
            variant="tool",
            size=32,
        )
        self.mini_method_btn.setFixedSize(42, 32)
        self.mini_method_btn.setIconSize(QSize(18, 18))
        self.mini_method_btn.clicked.connect(self._open_mini_method_menu)
        layout.addWidget(
            self.mini_method_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        self._mini_gap_method_to_open = self._make_mini_gap(content, 28)
        layout.addWidget(self._mini_gap_method_to_open)

        # 3. Open Data
        self.mini_open_btn = IconToolButton(
            self.icons.get("folder_open", size=18),
            tooltip="Open Data — File, Folder, or Figure",
            parent=content,
            variant="tool",
            size=32,
        )
        self.mini_open_btn.setFixedSize(42, 32)
        self.mini_open_btn.setIconSize(QSize(18, 18))
        self.mini_open_btn.clicked.connect(self._open_mini_data_menu)
        layout.addWidget(
            self.mini_open_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        self._mini_gap_open_to_mode = self._make_mini_gap(content, 28)
        layout.addWidget(self._mini_gap_open_to_mode)

        # 4. Analysis Mode
        self.mini_mode_btn = IconToolButton(
            self.icons.get("threshold", size=18),
            tooltip=f"Analysis Mode: {self.option_combo.currentText()}",
            parent=content,
            variant="tool",
            size=32,
        )
        self.mini_mode_btn.setFixedSize(42, 32)
        self.mini_mode_btn.setIconSize(QSize(18, 18))
        self.mini_mode_btn.setEnabled(self.option_combo.isEnabled())
        self.mini_mode_btn.clicked.connect(self._open_mini_mode_menu)
        layout.addWidget(
            self.mini_mode_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        self.method_combo.currentTextChanged.connect(
            lambda _text="": self._sync_mini_workflow_buttons()
        )
        self.option_combo.currentTextChanged.connect(
            lambda _text="": self._sync_mini_workflow_buttons()
        )

        class _OptionComboSyncFilter(QObject):
            def __init__(self, owner: "Polarimetry") -> None:
                super().__init__(owner)
                self._owner = owner

            def eventFilter(self, obj: QObject, event: QEvent) -> bool:
                if event.type() == QEvent.Type.EnabledChange:
                    self._owner._sync_mini_workflow_buttons()
                return False

        self._option_combo_sync_filter = _OptionComboSyncFilter(self)
        self.option_combo.installEventFilter(self._option_combo_sync_filter)
        self._sync_mini_workflow_buttons()

        # Gap matching Regions of interest header
        self._mini_gap_mode_to_roi = self._make_mini_gap(content, 36)
        layout.addWidget(self._mini_gap_mode_to_roi)

        # 5. Add ROI
        self.mini_add_roi_btn = IconToolButton(
            self.icons.get("roi", size=18, active_color=TEXT_ON_ACCENT),
            tooltip=self.add_roi_button.toolTip(),
            parent=content,
            checkable=True,
            variant="tool",
            size=32,
        )
        self.mini_add_roi_btn.setFixedSize(42, 32)
        self.mini_add_roi_btn.setIconSize(QSize(18, 18))
        self.mini_add_roi_btn.clicked.connect(
            lambda _c=False: self.add_roi_button.click()
        )
        layout.addWidget(
            self.mini_add_roi_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        self._mini_gap_between_rois = QWidget(content)
        self._mini_gap_between_rois.setStyleSheet("background: transparent;")
        self._mini_gap_between_rois.setFixedHeight(10)
        layout.addWidget(self._mini_gap_between_rois)

        # 3. ROI Manager
        self.mini_roi_mgr_btn = IconToolButton(
            self.icons.get("format_list", size=18),
            tooltip=f"ROI Manager ({format_shortcut('Ctrl+M')})",
            parent=content,
            variant="tool",
            size=32,
        )
        self.mini_roi_mgr_btn.setFixedSize(42, 32)
        self.mini_roi_mgr_btn.setIconSize(QSize(18, 18))
        self.mini_roi_mgr_btn.clicked.connect(self.roimanager_callback)
        layout.addWidget(
            self.mini_roi_mgr_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        # Gap matching Figures section header
        self._mini_gap_figures = self._make_mini_gap(content, 36)
        layout.addWidget(self._mini_gap_figures)

        # 4. Crop Manager
        self.mini_crop_mgr_btn = IconToolButton(
            self.icons.get("crop", size=18),
            tooltip="Crop Manager — crop, resize, reset, or create ROIs from figures",
            parent=content,
            variant="tool",
            size=32,
        )
        self.mini_crop_mgr_btn.setFixedSize(42, 32)
        self.mini_crop_mgr_btn.setIconSize(QSize(18, 18))
        self.mini_crop_mgr_btn.clicked.connect(self.crop_figures_callback)
        layout.addWidget(
            self.mini_crop_mgr_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        layout.addStretch(1)

        # 5. Run Analysis (same size as other compact sidebar buttons, aligned at bottom)
        self.mini_analysis_btn = IconToolButton(
            self.icons.get("play", color="#FFFFFF", size=18),
            tooltip=f"Run Analysis ({format_shortcut('Ctrl+R')})",
            parent=content,
            variant="tool-primary",
            size=32,
        )
        self.mini_analysis_btn.setObjectName("MiniAnalysisButton")
        self.mini_analysis_btn.setFixedSize(42, 32)
        self.mini_analysis_btn.setIconSize(QSize(18, 18))
        self.mini_analysis_btn.clicked.connect(self.analysis_callback)
        layout.addWidget(
            self.mini_analysis_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        self._mini_gap_between_actions = QWidget(content)
        self._mini_gap_between_actions.setStyleSheet("background: transparent;")
        self._mini_gap_between_actions.setFixedHeight(10)
        layout.addWidget(self._mini_gap_between_actions)

        # 6. Close Figures (same size as other compact sidebar buttons, aligned at bottom)
        p_mini = get_palette(self.theme_mode)
        self.mini_close_figs_btn = IconToolButton(
            self.icons.get("close", color=p_mini.danger_text, size=18),
            tooltip=f"Close Figures ({format_shortcut('Ctrl+Shift+W')})",
            parent=content,
            variant="tool-danger",
            size=32,
        )
        self.mini_close_figs_btn.setFixedSize(42, 32)
        install_hover_icon(
            self.mini_close_figs_btn,
            self.icons.get("close", color=p_mini.danger_text, size=18),
            self.icons.get("close", color="#FFFFFF", size=18),
        )
        self.mini_close_figs_btn.clicked.connect(self.close_all_figures)
        layout.addWidget(
            self.mini_close_figs_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        return rail

    def _sync_mini_sidebar_alignment(self) -> None:
        """Match compact mini-sidebar icon y-positions and heights to the full sidebar."""
        if not (hasattr(self, "sidebar") and hasattr(self, "mini_sidebar")):
            return
        sb_content = getattr(self, "_sidebar_content", self.sidebar)
        sb_layout = sb_content.layout()
        if sb_layout is not None:
            sb_layout.activate()

        brand = self._sidebar_brand_btn
        method_cmb = self.method_combo
        open_cmb = self.open_combo
        mode_cmb = self.option_combo
        roi_split = self._sidebar_roi_split
        roi_mgr = self._sidebar_roi_mgr_btn
        crop_mgr = self._sidebar_crop_mgr_btn
        analysis = self.analysis_button
        close_figs = self._sidebar_close_figs_btn

        def _h(widget: QWidget, fallback: int) -> int:
            h = widget.height()
            if h <= 0:
                h = widget.sizeHint().height()
            return max(24, h or fallback)

        brand_h = _h(brand, 36)
        method_h = _h(method_cmb, 32)
        open_h = _h(open_cmb, 32)
        mode_h = _h(mode_cmb, 32)
        roi_h = _h(roi_split, 32)
        roi_mgr_h = _h(roi_mgr, 32)
        crop_h = _h(crop_mgr, 32)
        analysis_h = _h(analysis, roi_mgr_h)
        close_h = _h(close_figs, roi_mgr_h)

        self.mini_logo_btn.setFixedSize(44, brand_h)
        self.mini_method_btn.setFixedSize(42, method_h)
        self.mini_open_btn.setFixedSize(42, open_h)
        self.mini_mode_btn.setFixedSize(42, mode_h)
        self.mini_add_roi_btn.setFixedSize(42, roi_h)
        self.mini_roi_mgr_btn.setFixedSize(42, roi_mgr_h)
        self.mini_crop_mgr_btn.setFixedSize(42, crop_h)
        self.mini_analysis_btn.setFixedSize(42, analysis_h)
        self.mini_close_figs_btn.setFixedSize(42, close_h)

        # Only override spacer heights when full sidebar has been laid out with real y coords
        if roi_split.y() > brand.y() + brand_h:
            gap_brand_method = max(0, method_cmb.y() - (brand.y() + brand_h))
            gap_method_open = max(0, open_cmb.y() - (method_cmb.y() + method_h))
            gap_open_mode = max(0, mode_cmb.y() - (open_cmb.y() + open_h))
            gap_mode_roi = max(0, roi_split.y() - (mode_cmb.y() + mode_h))
            gap_rois = max(0, roi_mgr.y() - (roi_split.y() + roi_h))
            gap2 = max(0, crop_mgr.y() - (roi_mgr.y() + roi_mgr_h))
            gap_actions = max(0, close_figs.y() - (analysis.y() + analysis_h))

            self._mini_gap_brand_to_method.setFixedHeight(gap_brand_method)
            self._mini_gap_method_to_open.setFixedHeight(gap_method_open)
            self._mini_gap_open_to_mode.setFixedHeight(gap_open_mode)
            self._mini_gap_mode_to_roi.setFixedHeight(gap_mode_roi)
            self._mini_gap_between_rois.setFixedHeight(gap_rois)
            self._mini_gap_figures.setFixedHeight(gap2)
            self._mini_gap_between_actions.setFixedHeight(gap_actions)

    def _sync_mini_workflow_buttons(self) -> None:
        """Keep compact mini-sidebar workflow icons, tooltips, and enabled states synced."""
        if hasattr(self, "mini_method_btn"):
            cur_method = self.method_combo.currentText()
            self.mini_method_btn.setToolTip(
                f"Polarimetry Method: {cur_method}\n(Click to switch method)"
            )
        if hasattr(self, "mini_mode_btn"):
            cur_mode = self.option_combo.currentText()
            icon_map = {
                "Thresholding": "threshold",
                "Mask": "mask",
                "ROI": "roi",
            }
            stem = icon_map.get(cur_mode, "threshold")
            self.mini_mode_btn.setIcon(self.icons.get(stem, size=18))
            self.mini_mode_btn.setEnabled(self.option_combo.isEnabled())
            self.mini_mode_btn.setToolTip(
                f"Analysis Mode: {cur_mode}\n(Click to switch mode)"
            )

    def _open_mini_method_menu(self) -> None:
        menu = QMenu(self.mini_method_btn)
        microscope_icon = self.icons.get("microscope", size=16)
        current = self.method_combo.currentText()
        for method_name in POLARIMETRY_METHODS:
            act = menu.addAction(microscope_icon, method_name)
            act.setCheckable(True)
            act.setChecked(method_name == current)
            act.triggered.connect(
                lambda _c=False, m=method_name: self.method_combo.setCurrentText(m)
            )
        menu.exec(
            self.mini_method_btn.mapToGlobal(
                QPoint(self.mini_method_btn.width() + 4, 0)
            )
        )

    def _open_mini_data_menu(self) -> None:
        menu = QMenu(self.mini_open_btn)
        items = (
            (0, "photo_fill", "Open File..."),
            (1, "folder_open", "Open Folder..."),
            (2, "imagesmode", "Open Figure..."),
        )
        for idx, stem, label in items:
            act = menu.addAction(self.icons.get(stem, size=16), label)

            def _trigger(_c: bool = False, i: int = idx) -> None:
                self.open_combo.setCurrentIndex(i)
                self._on_open_combo_activated(i)

            act.triggered.connect(_trigger)
        menu.exec(
            self.mini_open_btn.mapToGlobal(
                QPoint(self.mini_open_btn.width() + 4, 0)
            )
        )

    def _open_mini_mode_menu(self) -> None:
        if not self.option_combo.isEnabled():
            return
        menu = QMenu(self.mini_mode_btn)
        current = self.option_combo.currentText()
        items = (
            (0, "threshold", "Thresholding"),
            (1, "mask", "Mask"),
            (2, "roi", "ROI"),
        )
        for idx, stem, label in items:
            act = menu.addAction(self.icons.get(stem, size=16), label)
            act.setCheckable(True)
            act.setChecked(label == current)

            def _trigger(_c: bool = False, i: int = idx) -> None:
                self.option_combo.setCurrentIndex(i)
                self._on_option_activated(i)

            act.triggered.connect(_trigger)
        menu.exec(
            self.mini_mode_btn.mapToGlobal(
                QPoint(self.mini_mode_btn.width() + 4, 0)
            )
        )

    def _sync_mini_add_roi_state(self, checked: bool) -> None:
        if hasattr(self, "mini_add_roi_btn"):
            self.mini_add_roi_btn.blockSignals(True)
            self.mini_add_roi_btn.setChecked(checked)
            self.mini_add_roi_btn.blockSignals(False)

    def _build_intensity_tab(self, background: Optional[np.ndarray]) -> QWidget:
        tab = QWidget(self)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.intensity_fig = Figure(facecolor=get_palette(self.theme_mode).plot_bg)
        self.intensity_axis = self.intensity_fig.add_axes([0, 0, 1, 1])
        self.intensity_axis.set_axis_off()
        self.intensity_canvas_widget = PyPOLARCanvasWidget(
            self.intensity_fig, parent=tab, tab_title="Intensity"
        )
        self._render_empty_canvas(
            self.intensity_axis, self.intensity_fig, self.intensity_canvas_widget
        )
        self._bind_roi_canvas_events(self.intensity_canvas_widget, self.intensity_axis)
        body.addWidget(self.intensity_canvas_widget, stretch=1)

        # Right tool rail (vertically scrollable on compact window heights)
        rail = QFrame(tab)
        rail.setObjectName("ToolRail")
        rail.setFixedWidth(TOOL_RAIL_WIDTH)
        rail.setMinimumHeight(0)
        _int_rail_scroll, rail_content, rail_layout = _wrap_vertical_scroll(
            rail,
            "ToolRailScrollContent",
            margins=(8, 14, 8, 14),
            spacing=10,
        )
        rail_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        contrast_btn = IconToolButton(
            self.icons.get("contrast"),
            tooltip=(
                "Toggle contrast (0.5 / 1.0).\n"
                "The chosen contrast will be the one used for the intensity images in figures.\n"
                "Used for display only; does not affect analysis."
            ),
            parent=rail_content,
        )
        self.contrast_intensity_button = contrast_btn
        contrast_btn.clicked.connect(self.contrast_intensity_button_callback)
        rail_layout.addWidget(contrast_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.contrast_intensity_slider = QSlider(Qt.Orientation.Vertical, rail_content)
        self.contrast_intensity_slider.setRange(1, 100)
        self.contrast_intensity_slider.setValue(100)
        self.contrast_intensity_slider.setFixedSize(24, 140)
        self.contrast_intensity_slider.setMaximumSize(24, 140)
        self.contrast_intensity_slider.valueChanged.connect(
            self.contrast_intensity_slider_callback
        )
        rail_layout.addWidget(
            self.contrast_intensity_slider, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        rail_layout.addSpacing(4)
        rail_layout.addWidget(
            self._make_rail_divider(rail_content), alignment=Qt.AlignmentFlag.AlignHCenter
        )
        rail_layout.addSpacing(4)

        self.compute_angle_button = IconToolButton(
            self.icons.get("square", active_color=TEXT_ON_ACCENT),
            tooltip=(
                "Measure segment angle and length:\n"
                "Left-click start and end points on the intensity image.\n"
                "The angle is computed counter-clockwise from the horizontal axis."
            ),
            parent=rail_content,
            checkable=True,
        )
        self.compute_angle_button.clicked.connect(self.compute_angle)
        rail_layout.addWidget(
            self.compute_angle_button, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        px_lbl = QLabel("px (nm)", rail_content)
        px_lbl.setObjectName("MutedLabel")
        px_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rail_layout.addWidget(px_lbl)

        self.pixel_size_spin = QSpinBox(rail_content)
        self.pixel_size_spin.setRange(0, 10000)
        self.pixel_size_spin.setValue(0)
        self.pixel_size_spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.pixel_size_spin.setProperty("nobuttons", True)
        self.pixel_size_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pixel_size_spin.setFixedWidth(46)
        self.pixel_size_spin.setToolTip(
            "Pixel size in nanometers (0 = pixels only; used for ruler and calibrated scale bars)"
        )
        self.pixel_size_spin.valueChanged.connect(self.scale_bar_on_all_figures)
        rail_layout.addWidget(
            self.pixel_size_spin, alignment=Qt.AlignmentFlag.AlignHCenter
        )
        rail_layout.addStretch(1)
        body.addWidget(rail)
        outer.addLayout(body, stretch=1)

        # Bottom control bar (horizontally scrollable when window is narrowed)
        bar = QFrame(tab)
        bar.setObjectName("ControlBar")
        self._intensity_control_bar = bar
        bar_outer = QVBoxLayout(bar)
        bar_outer.setContentsMargins(16, 10, 16, 10)
        bar_outer.setSpacing(0)

        bar_strip = _HScrollStrip(bar, show_scrollbar=False)
        self._intensity_bar_strip = bar_strip
        bar_row_widget = QWidget(bar_strip)
        bar_row_widget.setObjectName("ControlBarScrollContent")
        bar_row_widget.setFixedHeight(32)
        bar_row_widget.setStyleSheet(
            "QWidget#ControlBarScrollContent { background: transparent; }"
        )
        bar_layout = QHBoxLayout(bar_row_widget)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        bar_layout.setSpacing(14)

        self.filename_label = QLabel("No file loaded", bar_row_widget)
        self.filename_label.setObjectName("FilenameLabel")
        self.filename_label.setToolTip("Name of the stack currently loaded")
        self.filename_label.setStyleSheet(
            "QLabel#FilenameLabel { font-weight: 700; background: transparent; }"
        )
        bar_layout.addWidget(self.filename_label, stretch=1)

        stack_lbl = QLabel("Stack Slice:", bar_row_widget)
        stack_lbl.setObjectName("MutedLabel")
        bar_layout.addWidget(stack_lbl)

        self.stack_slider = QSlider(Qt.Orientation.Horizontal, bar_row_widget)
        self.stack_slider.setProperty("responsive", True)
        self.stack_slider.setRange(0, 18)
        self.stack_slider.setValue(0)
        self.stack_slider.setFixedHeight(24)
        self.stack_slider.setMinimumWidth(80)
        self.stack_slider.setMaximumWidth(360)
        self.stack_slider.setEnabled(False)
        self.stack_slider.setToolTip(
            "Leftmost position (T) shows total intensity; drag to inspect individual slices"
        )
        self.stack_slider.valueChanged.connect(self.stack_slider_callback)
        bar_layout.addWidget(self.stack_slider)

        self.stack_slider_label = QLabel("T", bar_row_widget)
        self.stack_slider_label.setFixedWidth(36)
        self.stack_slider_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack_slider_label.setStyleSheet(
            f"color: {ORANGE[0]}; font-weight: 700; background: transparent;"
        )
        bar_layout.addWidget(self.stack_slider_label)
        bar_strip.setWidget(bar_row_widget)
        bar_outer.addWidget(bar_strip)
        outer.addWidget(bar)
        return tab

    def _build_thresholding_tab(self, background: Optional[np.ndarray]) -> QWidget:
        tab = QWidget(self)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.thrsh_fig = Figure(facecolor=get_palette(self.theme_mode).plot_bg)
        self.thrsh_axis = self.thrsh_fig.add_axes([0, 0, 1, 1])
        self.thrsh_axis.set_axis_off()
        self.thrsh_canvas_widget = PyPOLARCanvasWidget(
            self.thrsh_fig, parent=tab, tab_title="Thresholding / Mask"
        )
        self._render_empty_canvas(
            self.thrsh_axis, self.thrsh_fig, self.thrsh_canvas_widget
        )
        self._bind_roi_canvas_events(self.thrsh_canvas_widget, self.thrsh_axis)
        body.addWidget(self.thrsh_canvas_widget, stretch=1)

        # Right tool rail (vertically scrollable on compact window heights)
        rail = QFrame(tab)
        rail.setObjectName("ToolRail")
        rail.setFixedWidth(TOOL_RAIL_WIDTH)
        rail.setMinimumHeight(0)
        _thr_rail_scroll, rail_content, rail_layout = _wrap_vertical_scroll(
            rail,
            "ToolRailScrollContent",
            margins=(8, 14, 8, 14),
            spacing=8,
        )
        rail_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        contrast_btn = IconToolButton(
            self.icons.get("contrast"),
            tooltip=(
                "Toggle contrast (0.5 / 1.0) on thresholded display.\n"
                "Does not affect analysis."
            ),
            parent=rail_content,
        )
        self.contrast_thrsh_button = contrast_btn
        contrast_btn.clicked.connect(self.contrast_thrsh_button_callback)
        rail_layout.addWidget(contrast_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.contrast_thrsh_slider = QSlider(Qt.Orientation.Vertical, rail_content)
        self.contrast_thrsh_slider.setRange(1, 100)
        self.contrast_thrsh_slider.setValue(100)
        self.contrast_thrsh_slider.setFixedSize(24, 130)
        self.contrast_thrsh_slider.setMaximumSize(24, 130)
        self.contrast_thrsh_slider.valueChanged.connect(
            self.contrast_thrsh_slider_callback
        )
        rail_layout.addWidget(
            self.contrast_thrsh_slider, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        rail_layout.addSpacing(2)
        rail_layout.addWidget(
            self._make_rail_divider(rail_content), alignment=Qt.AlignmentFlag.AlignHCenter
        )
        rail_layout.addSpacing(2)

        cmap_btn = IconToolButton(
            self.icons.get("colorize"),
            tooltip="Toggle thresholding colormap ('hot' or 'gray')",
            parent=rail_content,
        )
        cmap_btn.clicked.connect(self.change_colormap)
        rail_layout.addWidget(cmap_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.no_background_button = IconToolButton(
            self.icons.get("photo_fill", active_color=TEXT_ON_ACCENT),
            tooltip="Toggle dark/black canvas background for visibility",
            parent=rail_content,
            checkable=True,
        )
        self.no_background_button.toggled.connect(self.no_background)
        rail_layout.addWidget(
            self.no_background_button, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        rail_layout.addSpacing(2)
        rail_layout.addWidget(
            self._make_rail_divider(rail_content), alignment=Qt.AlignmentFlag.AlignHCenter
        )
        rail_layout.addSpacing(2)

        export_btn = IconToolButton(
            self.icons.get("open_in_new"),
            tooltip="Export mask as .png (respects 'per ROI' when checked)",
            parent=rail_content,
        )
        export_btn.clicked.connect(self.export_mask)
        rail_layout.addWidget(export_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.edge_button = IconToolButton(
            self.icons.get("multiline_chart", active_color="#FFFFFF"),
            tooltip=(
                "Detect edges of the thresholded image and compute orientations "
                "relative to contours"
            ),
            parent=rail_content,
            checkable=True,
            variant="tool-blue",
        )
        self.edge_button.clicked.connect(self.edge_button_callback)
        rail_layout.addWidget(
            self.edge_button, alignment=Qt.AlignmentFlag.AlignHCenter
        )
        rail_layout.addStretch(1)
        body.addWidget(rail)
        outer.addLayout(body, stretch=1)

        # Bottom control bar (Ilow slider + numeric entry + Transparency slider)
        bar = QFrame(tab)
        bar.setObjectName("ControlBar")
        self._thrsh_control_bar = bar
        bar_outer = QVBoxLayout(bar)
        bar_outer.setContentsMargins(16, 10, 16, 10)
        bar_outer.setSpacing(0)

        bar_strip = _HScrollStrip(bar, show_scrollbar=False)
        self._thrsh_bar_strip = bar_strip
        bar_row_widget = QWidget(bar_strip)
        bar_row_widget.setObjectName("ControlBarScrollContent")
        bar_row_widget.setFixedHeight(32)
        bar_row_widget.setStyleSheet(
            "QWidget#ControlBarScrollContent { background: transparent; }"
        )
        bar_layout = QHBoxLayout(bar_row_widget)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        bar_layout.setSpacing(12)

        ilow_tip = (
            "Intensity threshold below which pixels are masked.\n"
            "Use the slider or enter the value manually."
        )
        ilow_lbl = QLabel("Ilow:", bar_row_widget)
        ilow_lbl.setObjectName("MutedLabel")
        ilow_lbl.setToolTip(ilow_tip)
        bar_layout.addWidget(ilow_lbl)

        self.ilow_slider = QSlider(Qt.Orientation.Horizontal, bar_row_widget)
        self.ilow_slider.setProperty("responsive", True)
        self.ilow_slider.setRange(0, 1000)
        self.ilow_slider.setValue(0)
        self.ilow_slider.setFixedHeight(24)
        self.ilow_slider.setMinimumWidth(76)
        self.ilow_slider.setMaximumWidth(360)
        self.ilow_slider.setToolTip(ilow_tip)
        self.ilow_slider.valueChanged.connect(self.ilow_slider_callback)
        bar_layout.addWidget(self.ilow_slider)

        self.ilow_input = QLineEdit("0", bar_row_widget)
        self.ilow_input.setFixedSize(86, 32)
        self.ilow_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ilow_input.setToolTip(
            "Use the slider or enter the value manually (press Enter to apply)"
        )
        self.ilow_input.returnPressed.connect(self.ilow2slider_callback)
        bar_layout.addWidget(self.ilow_input)

        bar_layout.addStretch(1)

        trans_lbl = QLabel("Transparency:", bar_row_widget)
        trans_lbl.setObjectName("MutedLabel")
        bar_layout.addWidget(trans_lbl)

        self.transparency_slider = QSlider(Qt.Orientation.Horizontal, bar_row_widget)
        self.transparency_slider.setProperty("responsive", True)
        self.transparency_slider.setRange(0, 100)
        self.transparency_slider.setValue(0)
        self.transparency_slider.setFixedHeight(24)
        self.transparency_slider.setMinimumWidth(64)
        self.transparency_slider.setMaximumWidth(280)
        self.transparency_slider.setToolTip("Adjust visibility of below-threshold background pixels")
        self.transparency_slider.valueChanged.connect(
            self.transparency_slider_callback
        )
        bar_layout.addWidget(self.transparency_slider)

        self.transparency_value_label = QLabel("0%", bar_row_widget)
        self.transparency_value_label.setFixedWidth(38)
        self.transparency_value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.transparency_value_label.setObjectName("MutedLabel")
        bar_layout.addWidget(self.transparency_value_label)

        bar_strip.setWidget(bar_row_widget)
        bar_outer.addWidget(bar_strip)
        outer.addWidget(bar)
        self._update_thrsh_slider_widths()
        return tab

    def _update_thrsh_slider_widths(self) -> None:
        """Adjust Intensity and Thresholding / Mask bottom slider lengths to main window width."""
        side_w = (
            self.sidebar.width()
            if hasattr(self, "sidebar") and not self.sidebar.isHidden()
            else (self.mini_sidebar.width() if hasattr(self, "mini_sidebar") else 68)
        )
        avail_w = max(220, self.width() - side_w - 48)
        if hasattr(self, "stack_slider"):
            stack_w = max(80, min(360, int(round((avail_w - 220) * 0.42))))
            if self.stack_slider.width() != stack_w:
                self.stack_slider.setFixedWidth(stack_w)
        if hasattr(self, "ilow_slider") and hasattr(self, "transparency_slider"):
            budget = int(round((avail_w - 320) * 0.85))
            ilow_w = max(76, min(360, int(round(budget * 0.56))))
            trans_w = max(64, min(280, int(round(budget * 0.44))))
            if self.ilow_slider.width() != ilow_w:
                self.ilow_slider.setFixedWidth(ilow_w)
            if self.transparency_slider.width() != trans_w:
                self.transparency_slider.setFixedWidth(trans_w)

    def _build_scrollable_grid_tab(self) -> Tuple[QScrollArea, QGridLayout]:
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        container = QWidget(scroll)
        grid = QGridLayout(container)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        scroll.setWidget(container)
        return scroll, grid

    def _build_options_tab(self) -> QWidget:
        scroll, grid = self._build_scrollable_grid_tab()

        # 1. Figures card
        self.reset_tables_btn = IconToolButton(
            self.icons.get("reset", size=18),
            "Reset Tables — clear all selections in Figures, Variables, and Export tables",
            variant="ghost-icon",
            size=26,
        )
        self.reset_tables_btn.setIconSize(QSize(18, 18))
        self.reset_tables_btn.clicked.connect(self.initialize_tables)
        fig_card = CardFrame("Figures", header_widget=self.reset_tables_btn)
        fig_grid = QGridLayout()
        fig_grid.setHorizontalSpacing(20)
        fig_grid.setVerticalSpacing(10)

        lbl_show = QLabel("Show")
        lbl_show.setObjectName("MutedLabel")
        lbl_save = QLabel("Save")
        lbl_save.setObjectName("MutedLabel")
        fig_grid.addWidget(lbl_show, 0, 1, Qt.AlignmentFlag.AlignCenter)
        fig_grid.addWidget(lbl_save, 0, 2, Qt.AlignmentFlag.AlignCenter)

        fig_labels = ("Composite", "Sticks", "Histogram", "Intensity")
        self.show_checks: List[QCheckBox] = []
        self.save_checks: List[QCheckBox] = []
        for idx, name in enumerate(fig_labels, start=1):
            fig_grid.addWidget(QLabel(name), idx, 0)
            cb_show = QCheckBox()
            cb_save = QCheckBox()
            cb_save.stateChanged.connect(self.click_save_output)
            fig_grid.addWidget(cb_show, idx, 1, Qt.AlignmentFlag.AlignCenter)
            fig_grid.addWidget(cb_save, idx, 2, Qt.AlignmentFlag.AlignCenter)
            self.show_checks.append(cb_show)
            self.save_checks.append(cb_save)
        fig_grid.setColumnStretch(0, 0)
        fig_grid.setColumnStretch(3, 1)
        self.figure_grid = fig_grid
        fig_card.body_layout.addLayout(fig_grid)
        fig_card.body_layout.addStretch(1)
        grid.addWidget(fig_card, 0, 0)

        # 2. Variables card (dynamically populated per method)
        self.variable_bounds_switch = ToggleSwitch()
        self.variable_bounds_switch.setToolTip("Unlock custom Min / Max bounds for variables")
        self.variable_bounds_switch.toggled.connect(self._on_variable_bounds_toggled)
        self.variables_card = CardFrame(
            "Variables", header_widget=self.variable_bounds_switch
        )
        self.variable_grid = QGridLayout()
        self.variable_grid.setHorizontalSpacing(10)
        self.variable_grid.setVerticalSpacing(8)
        self.variables_card.body_layout.addLayout(self.variable_grid)
        self.variables_card.body_layout.addStretch(1)
        grid.addWidget(self.variables_card, 0, 1)

        # 3. Preferences for Figures card
        pref_card = CardFrame("Preferences for Figures")
        self.add_axes_checkbox = QCheckBox("Axes on figures")
        self.add_axes_checkbox.setChecked(True)
        self.add_axes_checkbox.toggled.connect(self.add_axes_on_all_figures)
        pref_card.body_layout.addWidget(self.add_axes_checkbox)

        self.colorbar_checkbox = QCheckBox("Colorbar on figures")
        self.colorbar_checkbox.setChecked(True)
        self.colorbar_checkbox.toggled.connect(self.colorbar_on_all_figures)
        pref_card.body_layout.addWidget(self.colorbar_checkbox)

        self.colorblind_checkbox = QCheckBox("Colorblind-friendly colormaps")
        self.colorblind_checkbox.toggled.connect(self.colorblind_on_all_figures)
        pref_card.body_layout.addWidget(self.colorblind_checkbox)

        self.link_figures_checkbox = QCheckBox("Synchronize zoom / pan across figures")
        self.link_figures_checkbox.setChecked(True)
        self.link_figures_checkbox.setToolTip(
            "Synchronize zoom and pan across Intensity, Composite, and Sticks figures for the same stack"
        )
        self.link_figures_checkbox.toggled.connect(self.figure_links.set_enabled)
        pref_card.body_layout.addWidget(self.link_figures_checkbox)

        pref_form = QFormLayout()
        pref_form.setSpacing(10)
        self.stick_x_spin = QSpinBox()
        self.stick_x_spin.setRange(1, 20)
        self.stick_x_spin.setValue(1)
        self.stick_x_spin.setToolTip("Horizontal pixel spacing between sticks")
        self.stick_x_spin.valueChanged.connect(self.pixelsperstick_spinbox_callback)

        self.stick_y_spin = QSpinBox()
        self.stick_y_spin.setRange(1, 20)
        self.stick_y_spin.setValue(1)
        self.stick_y_spin.setToolTip("Vertical pixel spacing between sticks")
        self.stick_y_spin.valueChanged.connect(self.pixelsperstick_spinbox_callback)

        self.histo_nbins_spin = QSpinBox()
        self.histo_nbins_spin.setRange(10, 90)
        self.histo_nbins_spin.setSingleStep(5)
        self.histo_nbins_spin.setValue(60)
        self.histo_nbins_spin.setToolTip("Number of bins used in histograms")
        self.histo_nbins_spin.valueChanged.connect(self.update_histogram_bins)

        pref_form.addRow("Stick spacing X:", self.stick_x_spin)
        pref_form.addRow("Stick spacing Y:", self.stick_y_spin)
        pref_form.addRow("Histogram bins:", self.histo_nbins_spin)
        pref_form.setHorizontalSpacing(10)
        pref_form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        pref_form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        pref_card.body_layout.addLayout(pref_form)

        scale_bar_divider = QFrame()
        scale_bar_divider.setObjectName("CardDivider")
        scale_bar_divider.setFrameShape(QFrame.Shape.HLine)
        pref_card.body_layout.addWidget(scale_bar_divider)

        self.scale_bar_checkbox = QCheckBox("Scale bar on figures")
        self.scale_bar_checkbox.setChecked(False)
        self.scale_bar_checkbox.setToolTip(
            "Draw a calibrated scale bar on the Intensity tab and Intensity, Composite, and Sticks figures\n"
            "(uses pixel size in px (nm) from the Intensity tab)"
        )
        self.scale_bar_checkbox.toggled.connect(self._on_scale_bar_toggled)
        pref_card.body_layout.addWidget(self.scale_bar_checkbox)

        scale_bar_form = QFormLayout()
        scale_bar_form.setSpacing(10)
        self.scale_bar_length_spin = QDoubleSpinBox()
        self.scale_bar_length_spin.setRange(0.0, 10000.0)
        self.scale_bar_length_spin.setDecimals(2)
        self.scale_bar_length_spin.setSingleStep(1.0)
        self.scale_bar_length_spin.setValue(0.0)
        self.scale_bar_length_spin.setSpecialValueText("Auto")
        self.scale_bar_length_spin.setEnabled(False)
        self.scale_bar_length_spin.setToolTip(
            "Scale bar physical length in \u00b5m (Auto picks a clean ~20% width length)"
        )
        self.scale_bar_length_spin.valueChanged.connect(self.scale_bar_on_all_figures)

        self.scale_bar_loc_combo = QComboBox()
        self.scale_bar_loc_combo.addItems(
            [loc.capitalize() for loc in SCALE_BAR_LOCATIONS]
        )
        self.scale_bar_loc_combo.setEnabled(False)
        self.scale_bar_loc_combo.setToolTip("Corner where the calibrated scale bar is placed")
        self.scale_bar_loc_combo.currentTextChanged.connect(self.scale_bar_on_all_figures)

        self.scale_bar_color_combo = QComboBox()
        self.scale_bar_color_combo.setEditable(True)
        self.scale_bar_color_combo.addItems(
            [c.capitalize() for c in SCALE_BAR_COLORS]
        )
        self.scale_bar_color_combo.setEnabled(False)
        self.scale_bar_color_combo.setToolTip(
            "Scale bar and label color (preset name or any Matplotlib color/hex)"
        )
        self.scale_bar_color_combo.currentTextChanged.connect(self.scale_bar_on_all_figures)

        for spin in (
            self.stick_x_spin,
            self.stick_y_spin,
            self.histo_nbins_spin,
            self.scale_bar_length_spin,
        ):
            spin.setProperty("compact", True)
            spin.setMinimumWidth(116)
            spin.setMaximumWidth(124)
        for combo in (self.scale_bar_loc_combo, self.scale_bar_color_combo):
            combo.setMinimumWidth(124)
            combo.setMaximumWidth(136)

        scale_bar_form.addRow("Length (\u00b5m):", self.scale_bar_length_spin)
        scale_bar_form.addRow("Corner:", self.scale_bar_loc_combo)
        scale_bar_form.addRow("Color:", self.scale_bar_color_combo)
        scale_bar_form.setHorizontalSpacing(10)
        scale_bar_form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        scale_bar_form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        pref_labels = [
            form.itemAt(r, QFormLayout.ItemRole.LabelRole).widget()
            for form in (pref_form, scale_bar_form)
            for r in range(form.rowCount())
            if form.itemAt(r, QFormLayout.ItemRole.LabelRole) is not None
        ]
        if pref_labels:
            max_w = max(lbl.sizeHint().width() for lbl in pref_labels) + 4
            for lbl in pref_labels:
                lbl.setFixedWidth(max_w)
        pref_card.body_layout.addLayout(scale_bar_form)
        pref_card.body_layout.addStretch(1)
        grid.addWidget(pref_card, 1, 0, 2, 1)

        # 4. Export card
        self.per_roi_check = QCheckBox("Per ROI")
        self.per_roi_check.setToolTip(
            "Show and save data and histograms separately for each selected ROI"
        )
        self.per_roi_check.toggled.connect(self.per_roi_callback)
        export_card = CardFrame("Export", header_widget=self.per_roi_check)
        export_form = QFormLayout()
        export_form.setSpacing(10)
        export_form.setHorizontalSpacing(10)
        export_form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.figure_ext_combo = QComboBox()
        self.figure_ext_combo.addItems(
            [".pdf", ".png", ".jpeg", ".tif", ".tif (ImageJ)", ".pyfig"]
        )
        self.figure_ext_combo.setMinimumWidth(140)
        self.figure_ext_combo.setMaximumWidth(160)
        self.figure_ext_combo.setEnabled(False)
        self.figure_ext_combo.setToolTip("File format for saved figures")
        export_form.addRow("Figure format:", self.figure_ext_combo)
        export_card.body_layout.addLayout(export_form)

        ext_labels = (
            "Data (.csv)",
            "Data (.mat)",
            "Mean values (.xlsx)",
            "Movie (.gif)",
        )
        self.extension_checks: List[QCheckBox] = []
        ext_grid = QGridLayout()
        ext_grid.setVerticalSpacing(8)
        for idx, text in enumerate(ext_labels):
            cb = QCheckBox(text)
            ext_grid.addWidget(cb, idx // 2, idx % 2)
            self.extension_checks.append(cb)
        export_card.body_layout.addLayout(ext_grid)

        export_divider = QFrame()
        export_divider.setObjectName("CardDivider")
        export_divider.setFrameShape(QFrame.Shape.HLine)
        export_card.body_layout.addWidget(export_divider)

        self.dock_results_checkbox = QCheckBox("Dock results in Results tab")
        self.dock_results_checkbox.setChecked(False)
        self.dock_results_checkbox.setToolTip(
            "Display per-ROI and per-stack summary statistics inside a Results tab"
        )
        self.dock_results_checkbox.toggled.connect(self._sync_results_tab)
        export_card.body_layout.addWidget(self.dock_results_checkbox)

        self.dock_figures_checkbox = QCheckBox("Dock figures in Figures tab")
        self.dock_figures_checkbox.setChecked(False)
        self.dock_figures_checkbox.setToolTip(
            "Display generated figures inside the main window's Figures tab instead of separate windows"
        )
        self.dock_figures_checkbox.toggled.connect(self._sync_figures_tab)
        export_card.body_layout.addWidget(self.dock_figures_checkbox)

        export_card.body_layout.addStretch(1)
        grid.addWidget(export_card, 1, 1)

        # 5. Tools card (responsive wrapping layout avoids horizontal scrolling at min window width)
        tools_card = CardFrame("Tools")
        tools_top_flow = FlowLayout(h_spacing=8, v_spacing=8)
        tools_bottom_flow = FlowLayout(h_spacing=8, v_spacing=8)

        self.live_inspector_btn = QPushButton("Live Fit Inspector")
        self.live_inspector_btn.setIcon(self.icons.get("live_fit", size=18))
        self.live_inspector_btn.setCheckable(True)
        self.live_inspector_btn.setProperty("variant", "card-action")
        self.live_inspector_btn.setToolTip(
            f"Toggle floating Live Fit Inspector updating I(\u03B1) vs. fit on hover "
            f"over Composite figures ({format_shortcut('Ctrl+I')})"
        )
        self.live_inspector_btn.clicked.connect(self.toggle_live_fit_inspector)

        merge_btn = QPushButton("Merge Data")
        self.merge_data_btn = merge_btn
        merge_btn.setIcon(self.icons.get("merge", size=18))
        merge_btn.setProperty("variant", "card-action")
        merge_btn.setToolTip(
            "To concatenate data, select the type of data (csv or mat) in Export table, "
            "then click this button to select the folder containing the data files.\n"
            "To concatenate histograms, click additionally Show or/and Save Histogram in Figures table, "
            "and choose the variables in the Variables table."
        )
        merge_btn.clicked.connect(self.merge_histos)

        palette_btn = QPushButton("Colorbars")
        palette_btn.setIcon(self.icons.get("palette", size=18))
        palette_btn.setProperty("variant", "card-action")
        palette_btn.setToolTip(
            "Open the Colorbar Generator window to customize and export PyPOLAR colorbars"
        )
        palette_btn.clicked.connect(self.open_colorbar_generator)

        save_preset_btn = QPushButton("Save Parameters")
        save_preset_btn.setIcon(self.icons.get("save", size=18))
        save_preset_btn.setProperty("variant", "card-action")
        save_preset_btn.setToolTip(
            "Save current analysis parameters (method, dark, binning, calibration, threshold, exports) to JSON"
        )
        save_preset_btn.clicked.connect(self.save_preset_dialog)

        load_preset_btn = QPushButton("Load Parameters")
        load_preset_btn.setIcon(self.icons.get("folder_open", size=18))
        load_preset_btn.setProperty("variant", "card-action")
        load_preset_btn.setToolTip("Load saved JSON analysis parameters")
        load_preset_btn.clicked.connect(self.load_preset_dialog)

        tools_divider = QFrame()
        tools_divider.setObjectName("CardDivider")
        tools_divider.setFrameShape(QFrame.Shape.HLine)

        for btn in (
            self.live_inspector_btn,
            merge_btn,
            palette_btn,
            save_preset_btn,
            load_preset_btn,
        ):
            btn.setMaximumWidth(196)
            btn.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
            )

        tools_top_flow.addWidget(self.live_inspector_btn)
        tools_top_flow.addWidget(merge_btn)
        tools_top_flow.addWidget(palette_btn)
        tools_bottom_flow.addWidget(save_preset_btn)
        tools_bottom_flow.addWidget(load_preset_btn)
        tools_card.body_layout.addLayout(tools_top_flow)
        tools_card.body_layout.addWidget(tools_divider)
        tools_card.body_layout.addLayout(tools_bottom_flow)
        tools_card.body_layout.addStretch(1)

        grid.addWidget(tools_card, 2, 1)
        grid.setRowStretch(3, 1)
        return scroll

    def _build_advanced_tab(self) -> QWidget:
        scroll, grid = self._build_scrollable_grid_tab()

        # (0, 0) Dark
        self.dark_switch = ToggleSwitch()
        self.dark_switch.setToolTip("Enable manual dark signal override")
        self.dark_switch.toggled.connect(self.dark_switch_callback)
        dark_card = CardFrame("Dark Signal", header_widget=self.dark_switch)
        dark_form = QFormLayout()
        dark_form.setSpacing(10)
        self.dark_input = QLineEdit("0")
        self.dark_input.setEnabled(False)
        self.dark_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dark_input.setMinimumWidth(90)
        self.dark_input.setMaximumWidth(104)
        self.dark_input.setToolTip(
            "For 1PF use a dark value greater than 480"
        )
        self.dark_input.returnPressed.connect(self.intensity_callback)
        self.dark_input.textChanged.connect(lambda _t: self._refresh_status_hud())
        dark_form.addRow("Used dark value:", self.dark_input)
        dark_card.body_layout.addLayout(dark_form)
        self.calculated_dark_label = QLabel("Calculated dark value = 0")
        self.calculated_dark_label.setObjectName("MutedLabel")
        dark_card.body_layout.addWidget(self.calculated_dark_label)
        dark_card.body_layout.addStretch(1)
        grid.addWidget(dark_card, 0, 0)

        # (0, 1) Binning
        bin_card = CardFrame("Spatial Binning")
        bin_form = QFormLayout()
        bin_form.setSpacing(10)
        self.bin_w_spin = QSpinBox()
        self.bin_w_spin.setRange(1, 20)
        self.bin_w_spin.setValue(1)
        self.bin_w_spin.valueChanged.connect(self.intensity_callback)
        self.bin_h_spin = QSpinBox()
        self.bin_h_spin.setRange(1, 20)
        self.bin_h_spin.setValue(1)
        self.bin_h_spin.valueChanged.connect(self.intensity_callback)
        bin_form.addRow("Bin width (px):", self.bin_w_spin)
        bin_form.addRow("Bin height (px):", self.bin_h_spin)
        bin_card.body_layout.addLayout(bin_form)
        bin_card.body_layout.addStretch(1)
        grid.addWidget(bin_card, 0, 1)

        # (1, 0) Polarization
        self.offset_switch = ToggleSwitch()
        self.offset_switch.setToolTip("Unlock manual polarization offset angle")
        self.offset_switch.toggled.connect(self.offset_angle_switch_callback)
        polar_card = CardFrame("Polarization", header_widget=self.offset_switch)
        polar_form = QFormLayout()
        polar_form.setSpacing(10)
        self.offset_angle_spin = QDoubleSpinBox()
        self.offset_angle_spin.setRange(-360.0, 360.0)
        self.offset_angle_spin.setDecimals(2)
        self.offset_angle_spin.setValue(0.0)
        self.offset_angle_spin.setEnabled(False)
        self.offset_angle_spin.valueChanged.connect(lambda _v: self._refresh_status_hud())
        polar_form.addRow("Offset angle (\u00B0):", self.offset_angle_spin)
        polar_card.body_layout.addLayout(polar_form)

        self.polarization_button = QPushButton("Direction: Clockwise")
        self.polarization_button.setIcon(self.icons.get("clockwise", size=18))
        self.polarization_button.setMaximumWidth(240)
        self.polarization_button.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.polarization_button.setToolTip("Toggle incident polarization rotation direction")
        self.polarization_button.clicked.connect(self.change_polarization_direction)
        polar_card.body_layout.addWidget(
            self.polarization_button, alignment=Qt.AlignmentFlag.AlignHCenter
        )
        polar_card.body_layout.addStretch(1)
        grid.addWidget(polar_card, 1, 0)

        # (1, 1) Rotation
        rot_card = CardFrame("Rotation & Reference Angle")
        rot_form = QFormLayout()
        rot_form.setSpacing(10)

        self.stick_rotation_spin = QDoubleSpinBox()
        self.stick_rotation_spin.setRange(-360.0, 360.0)
        self.stick_rotation_spin.setDecimals(1)
        self.stick_rotation_spin.setToolTip(
            "Positive value for counter-clockwise rotation, negative value for clockwise rotation"
        )
        self.stick_rotation_spin.valueChanged.connect(self.rotation_callback)

        self.figure_rotation_spin = QDoubleSpinBox()
        self.figure_rotation_spin.setRange(-360.0, 360.0)
        self.figure_rotation_spin.setDecimals(1)
        self.figure_rotation_spin.setToolTip(
            "Positive value for counter-clockwise rotation, negative value for clockwise rotation"
        )
        self.figure_rotation_spin.valueChanged.connect(self.rotation1_callback)

        self.reference_angle_spin = QDoubleSpinBox()
        self.reference_angle_spin.setRange(-360.0, 360.0)
        self.reference_angle_spin.setDecimals(1)
        self.reference_angle_spin.setToolTip(
            "Normalize \u03C1 with respect to this angle. "
            "If combined with figure rotation, reference angle is defined in the rotated figure"
        )
        self.reference_angle_spin.valueChanged.connect(self.rotation_callback)

        rot_form.addRow("Stick (\u00B0):", self.stick_rotation_spin)
        rot_form.addRow("Figure (\u00B0):", self.figure_rotation_spin)
        rot_form.addRow("Reference angle (\u00B0):", self.reference_angle_spin)
        rot_card.body_layout.addLayout(rot_form)
        rot_card.body_layout.addStretch(1)
        grid.addWidget(rot_card, 1, 1)

        # (2, 0) Disk cone / Calibration data
        self.calib_card = CardFrame("Disk Cone / Calibration Data")
        calib_row = QHBoxLayout()
        calib_row.setSpacing(8)
        self.calib_combo = QComboBox()
        self.calib_combo.setToolTip("Select disk cone or calibration matrix")
        self.calib_combo.activated.connect(self._on_calib_activated)
        calib_row.addWidget(self.calib_combo, stretch=1)

        self.view_disk_btn = IconToolButton(
            self.icons.get("photo"),
            tooltip="Display the selected 1PF disk cone maps",
            size=34,
        )
        self.view_disk_btn.clicked.connect(self.diskcone_display)
        calib_row.addWidget(self.view_disk_btn)

        self.wizard_btn = IconToolButton(
            self.icons.get("construction"),
            tooltip="Expert: launch 1PF disk-cone calibration procedure",
            size=34,
        )
        self.wizard_btn.clicked.connect(self.calibration_procedure_callback)
        calib_row.addWidget(self.wizard_btn)

        self.edit_calib_matrix_btn = IconToolButton(
            self.icons.get("matrix"),
            tooltip="View, edit, load, or export the 4POLAR calibration matrix",
            size=34,
        )
        self.edit_calib_matrix_btn.clicked.connect(self.open_4polar_matrix_dialog)
        self.edit_calib_matrix_btn.setVisible(False)
        calib_row.addWidget(self.edit_calib_matrix_btn)
        self.calib_card.body_layout.addLayout(calib_row)

        self.calib_name_box = QLineEdit()
        self.calib_name_box.setReadOnly(True)
        self.calib_name_box.setToolTip("Active calibration dataset name")
        self.calib_card.body_layout.addWidget(self.calib_name_box)

        self.polar4_form = QFormLayout()
        self.polar4_label = QLabel("4POLAR order:")
        self.polar_combo = QComboBox()
        self.polar_combo.addItems(list(self.dict_polar.keys()))
        self.polar_combo.setEnabled(False)
        self.polar_combo.setToolTip(
            "4POLAR quadrant polarization order (UL, UR, LR, LL)"
        )
        self.polar_combo.currentTextChanged.connect(self.polar_dropdown_callback)
        self.polar4_form.addRow(self.polar4_label, self.polar_combo)
        self.calib_card.body_layout.addLayout(self.polar4_form)

        self.registration_btn = QPushButton("Perform Registration")
        self.registration_btn.setIcon(self.icons.get("build", size=18))
        self.registration_btn.setMaximumWidth(220)
        self.registration_btn.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.registration_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.registration_btn.setToolTip(
            "Perform beads registration or load an existing 4POLAR registration file (.pyreg)"
        )
        self.registration_btn.clicked.connect(
            lambda _checked=False: self.open_4polar_registration_prompt()
        )
        self.registration_btn.setVisible(False)
        self.calib_card.body_layout.addWidget(
            self.registration_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        self.calib_card.body_layout.addStretch(1)
        grid.addWidget(self.calib_card, 2, 0)

        # (2, 1) Intensity removal
        rem_card = CardFrame("Background Intensity Removal")
        rem_form = QFormLayout()
        rem_form.setSpacing(10)
        self.noise_w_spin = QSpinBox()
        self.noise_w_spin.setRange(3, 19)
        self.noise_w_spin.setSingleStep(2)
        self.noise_w_spin.setValue(3)

        self.noise_h_spin = QSpinBox()
        self.noise_h_spin.setRange(3, 19)
        self.noise_h_spin.setSingleStep(2)
        self.noise_h_spin.setValue(3)

        self.noise_factor_spin = QDoubleSpinBox()
        self.noise_factor_spin.setRange(0.0, 1.0)
        self.noise_factor_spin.setSingleStep(0.1)
        self.noise_factor_spin.setDecimals(2)
        self.noise_factor_spin.setValue(1.0)
        self.noise_factor_spin.setToolTip(
            "Fraction of background mean intensity to subtract (0 to 1)"
        )

        rem_form.addRow("Bin width (px):", self.noise_w_spin)
        rem_form.addRow("Bin height (px):", self.noise_h_spin)
        rem_form.addRow("Subtraction factor:", self.noise_factor_spin)
        rem_card.body_layout.addLayout(rem_form)

        pick_btn = QPushButton("Pick Center on Intensity Image")
        pick_btn.setIcon(self.icons.get("removal", size=18))
        pick_btn.setMaximumWidth(250)
        pick_btn.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        pick_btn.setToolTip(
            "Click then select a background region on the Intensity image"
        )
        pick_btn.clicked.connect(
            lambda: self.click_callback(
                self.intensity_axis,
                self.intensity_canvas_widget.canvas,
                "click background",
            )
        )
        rem_card.body_layout.addWidget(
            pick_btn, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        removal_status_row = QHBoxLayout()
        removal_status_row.setContentsMargins(0, 0, 0, 0)
        removal_status_row.setSpacing(8)
        self.intensity_removal_label = QLabel("Removed intensity value = 0")
        self.intensity_removal_label.setObjectName("MutedLabel")
        removal_status_row.addWidget(self.intensity_removal_label, stretch=1)

        self.reset_intensity_removal_btn = IconToolButton(
            self.icons.get("reset", size=18),
            tooltip="Reset removed intensity value to 0",
            size=32,
        )
        self.reset_intensity_removal_btn.setIconSize(QSize(18, 18))
        self.reset_intensity_removal_btn.clicked.connect(
            self.reset_intensity_removal_callback
        )
        removal_status_row.addWidget(self.reset_intensity_removal_btn)
        rem_card.body_layout.addLayout(removal_status_row)
        rem_card.body_layout.addStretch(1)
        grid.addWidget(rem_card, 2, 1)

        # Keep Advanced tab spinners compact while preserving clear room for values like -360.00
        for adv_spin in (
            self.bin_w_spin,
            self.bin_h_spin,
            self.offset_angle_spin,
            self.stick_rotation_spin,
            self.figure_rotation_spin,
            self.reference_angle_spin,
            self.noise_w_spin,
            self.noise_h_spin,
            self.noise_factor_spin,
        ):
            adv_spin.setProperty("compact", True)
            adv_spin.setMinimumWidth(116)
            adv_spin.setMaximumWidth(124)

        # Align form labels vertically across stacked cards in each column
        for column_forms in (
            (dark_form, polar_form, self.polar4_form),
            (bin_form, rot_form, rem_form),
        ):
            col_labels: List[QLabel] = []
            for form in column_forms:
                form.setFieldGrowthPolicy(
                    QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
                )
                form.setLabelAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
                for row in range(form.rowCount()):
                    item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                    if item is not None and isinstance(item.widget(), QLabel):
                        col_labels.append(item.widget())
            if col_labels:
                max_w = max(lbl.sizeHint().width() for lbl in col_labels) + 4
                for lbl in col_labels:
                    lbl.setFixedWidth(max_w)

        grid.setRowStretch(3, 1)
        return scroll

    def _copy_system_info(self) -> None:
        text = format_system_info(self._about_system_info)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self._update_status_bar("Copied system information to clipboard")

    def _copy_citation(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(format_citation_text())
        self._update_status_bar("Copied PyPOLAR citation to clipboard")

    def _build_about_tab(self) -> QWidget:
        scroll, grid = self._build_scrollable_grid_tab()

        # Row 0 (full width): Hero & Quick Links card
        hero = CardFrame(f"PyPOLAR  v{self.__version__}  ({self.__version_date__})")
        tagline = QLabel(
            "Polarization-resolved microscopy analysis (1PF, CARS, SRS, SHG, 2PF, 4POLAR 2D & 3D)."
        )
        tagline.setObjectName("MutedLabel")
        tagline.setWordWrap(True)
        hero.body_layout.addWidget(tagline)

        btn_row = FlowLayout(h_spacing=8, v_spacing=8)
        links = (
            ("web", "Website", lambda _checked=False: open_web(URL_FRESNEL)),
            ("mail", "Report Bug", lambda _checked=False: send_bug_report_email(self)),
            ("GitHub", "GitHub", lambda _checked=False: open_web(URL_GITHUB)),
            ("pdf", "PDF Guide", lambda _checked=False: open_pdf_guide()),
            ("contact_support", "Wiki", lambda _checked=False: open_web(URL_WIKI)),
            (
                "download",
                "Check for Updates",
                lambda _checked=False: show_update_dialog(self),
            ),
        )
        for icon_key, label, handler in links:
            btn = QPushButton(label)
            btn.setIcon(self.icons.get(icon_key, size=18))
            btn.setMaximumWidth(180)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(handler)
            btn_row.addWidget(btn)
        hero.body_layout.addLayout(btn_row)
        grid.addWidget(hero, 0, 0, 1, 2)

        # Row 1, Col 0: How to Cite PyPOLAR card
        cite_card = CardFrame("How to Cite PyPOLAR")
        rrid_lbl = QLabel("RRID: SCR_024681")
        rrid_lbl.setStyleSheet(
            f"color: {ORANGE[0]}; font-weight: 700; background: transparent;"
        )
        rrid_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cite_card.body_layout.addWidget(rrid_lbl)

        cite_methods_lbl = QLabel(
            "Materials & Methods: \"Analysis and data representation, including "
            "color-coded stick representations of the measured angles per pixel and "
            "histograms, were done with PyPOLAR (RRID:SCR_024681; "
            f"{URL_GITHUB}).\""
        )
        cite_methods_lbl.setWordWrap(True)
        cite_methods_lbl.setMinimumWidth(0)
        cite_methods_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        cite_card.body_layout.addWidget(cite_methods_lbl)

        cite_ref_lbl = QLabel(
            "Primary reference: Silva Martins, C., Iv, F., Suman, S. K., et al. "
            "\"Genetically encoded reporters of actin filament organization in living "
            "cells and tissues.\" Cell 188(9), 2540\u20132559 (2025)."
        )
        cite_ref_lbl.setObjectName("MutedLabel")
        cite_ref_lbl.setWordWrap(True)
        cite_ref_lbl.setMinimumWidth(0)
        cite_ref_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        cite_card.body_layout.addWidget(cite_ref_lbl)

        cite_card.body_layout.addStretch(1)
        cite_btn_row = FlowLayout(h_spacing=8, v_spacing=8)
        self.copy_citation_btn = QPushButton("Copy Citation")
        self.copy_citation_btn.setIcon(self.icons.get("copy_table", size=18))
        self.copy_citation_btn.setMaximumWidth(170)
        self.copy_citation_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_citation_btn.setToolTip(
            "Copy the recommended Materials & Methods citation and reference to clipboard"
        )
        self.copy_citation_btn.clicked.connect(self._copy_citation)
        cite_btn_row.addWidget(self.copy_citation_btn)

        cite_guide_btn = QPushButton("Citation Guide")
        cite_guide_btn.setIcon(self.icons.get("open_in_new", size=18))
        cite_guide_btn.setMaximumWidth(170)
        cite_guide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cite_guide_btn.setToolTip("Open the PyPOLAR Citation Guide on GitHub Wiki")
        cite_guide_btn.clicked.connect(lambda _c=False: open_web(URL_CITE))
        cite_btn_row.addWidget(cite_guide_btn)

        pubs_btn = QPushButton("Publications")
        pubs_btn.setIcon(self.icons.get("web", size=18))
        pubs_btn.setMaximumWidth(160)
        pubs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pubs_btn.setToolTip("Browse publications using PyPOLAR")
        pubs_btn.clicked.connect(lambda _c=False: open_web(URL_PUBLICATIONS))
        cite_btn_row.addWidget(pubs_btn)
        cite_card.body_layout.addLayout(cite_btn_row)
        grid.addWidget(cite_card, 1, 0)

        # Row 1, Col 1: System Information card (with Copy System Info button)
        sys_card = CardFrame("System Information")
        self._about_system_info = collect_system_info()
        sys_grid = QGridLayout()
        sys_grid.setContentsMargins(0, 0, 0, 0)
        sys_grid.setHorizontalSpacing(10)
        sys_grid.setVerticalSpacing(5)
        sys_grid.setColumnStretch(0, 0)
        sys_grid.setColumnStretch(1, 1)
        self._about_sys_value_labels: List[QLabel] = []
        for row_idx, (key, value) in enumerate(self._about_system_info):
            k_lbl = QLabel(f"{key}:")
            k_lbl.setObjectName("MutedLabel")
            k_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            v_lbl = QLabel(value)
            v_lbl.setWordWrap(True)
            v_lbl.setMinimumWidth(0)
            v_lbl.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            v_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            sys_grid.addWidget(k_lbl, row_idx, 0)
            sys_grid.addWidget(v_lbl, row_idx, 1)
            self._about_sys_value_labels.append(v_lbl)
        sys_card.body_layout.addLayout(sys_grid)

        sys_card.body_layout.addStretch(1)
        self.copy_sysinfo_btn = QPushButton("Copy System Info")
        self.copy_sysinfo_btn.setIcon(self.icons.get("copy_table", size=18))
        self.copy_sysinfo_btn.setMaximumWidth(190)
        self.copy_sysinfo_btn.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.copy_sysinfo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_sysinfo_btn.setToolTip(
            "Copy OS, Python, Qt, and scientific library versions to clipboard for bug reports"
        )
        self.copy_sysinfo_btn.clicked.connect(self._copy_system_info)
        sys_card.body_layout.addWidget(
            self.copy_sysinfo_btn, alignment=Qt.AlignmentFlag.AlignLeft
        )
        grid.addWidget(sys_card, 1, 1)

        # Row 2, Col 0: Keyboard Shortcuts card (OS-adapted)
        shortcuts_card = CardFrame("Keyboard Shortcuts")
        self._about_shortcuts_card = shortcuts_card
        shortcuts_grid = QGridLayout()
        shortcuts_grid.setContentsMargins(0, 0, 0, 0)
        shortcuts_grid.setHorizontalSpacing(10)
        shortcuts_grid.setVerticalSpacing(6)
        shortcuts_grid.setColumnStretch(0, 0)
        shortcuts_grid.setColumnStretch(1, 1)
        shortcut_rows = (
            (
                f"{format_shortcut('Ctrl+O')} / {format_shortcut('Ctrl+Shift+O')}",
                "Open TIFF file / Open folder",
            ),
            (format_shortcut("Ctrl+R"), "Run Analysis"),
            (format_shortcut("Ctrl+M"), "Open ROI Manager"),
            (format_shortcut("Ctrl+I"), "Toggle Live Fit Inspector (1PF)"),
            (
                f"{format_shortcut('Ctrl+Z')} / {format_shortcut('Ctrl+Shift+Z')}",
                "Undo / Redo ROI change",
            ),
            (format_shortcut("Ctrl+B"), "Show / Hide Left Panel"),
            (format_shortcut("Ctrl+Shift+T"), "Toggle Dark / Light Theme"),
            (format_shortcut("Ctrl+W"), "Close Active Manager / Dialog"),
            (format_shortcut("Ctrl+Shift+W"), "Close All Figures"),
            ("\u2190 / \u2192", "Step through stack slices"),
            ("Esc / Backspace", "Cancel ROI / Undo last polygon vertex"),
        )
        self._about_shortcut_desc_labels: List[QLabel] = []
        for row_idx, (keys_text, desc_text) in enumerate(shortcut_rows):
            key_lbl = QLabel(keys_text)
            key_lbl.setStyleSheet(
                f"color: {ORANGE[0]}; font-weight: 700; background: transparent;"
            )
            key_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            desc_lbl = QLabel(desc_text)
            desc_lbl.setWordWrap(True)
            desc_lbl.setMinimumWidth(0)
            desc_lbl.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            desc_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            shortcuts_grid.addWidget(key_lbl, row_idx, 0)
            shortcuts_grid.addWidget(desc_lbl, row_idx, 1)
            self._about_shortcut_desc_labels.append(desc_lbl)
        shortcuts_card.body_layout.addLayout(shortcuts_grid)
        shortcuts_card.body_layout.addStretch(1)
        grid.addWidget(shortcuts_card, 2, 0)

        # Row 2, Col 1: Supported File Formats & Drag-and-Drop card
        formats_card = CardFrame("Supported File Formats")
        self._about_formats_card = formats_card
        formats_grid = QGridLayout()
        formats_grid.setContentsMargins(0, 0, 0, 0)
        formats_grid.setHorizontalSpacing(10)
        formats_grid.setVerticalSpacing(6)
        formats_grid.setColumnStretch(0, 0)
        formats_grid.setColumnStretch(1, 1)
        format_rows = (
            ("TIFF Stacks:", ".tif, .tiff (8 / 16 / 32-bit; single file or folder)"),
            (
                "ROIs:",
                ".pyroi, ImageJ / Fiji .roi and .zip ROI sets "
                "(matching stack names required for batch analysis)",
            ),
            (
                "Masks:",
                ".png binary segmentation masks "
                "(matching stack names required for batch analysis)",
            ),
            ("4POLAR Reg.:", ".pyreg alignment files"),
            ("Saved Figures:", ".pyfig interactive Matplotlib figures"),
            ("Parameters:", ".json shareable analysis parameter files"),
            ("Calibration:", ".mat (1PF disk cones) and .txt (4POLAR K-matrices)"),
        )
        self._about_format_desc_labels: List[QLabel] = []
        for row_idx, (fmt_label, fmt_desc) in enumerate(format_rows):
            k_lbl = QLabel(fmt_label)
            k_lbl.setObjectName("MutedLabel")
            k_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            v_lbl = QLabel(fmt_desc)
            v_lbl.setWordWrap(True)
            v_lbl.setMinimumWidth(0)
            v_lbl.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            v_lbl.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            formats_grid.addWidget(k_lbl, row_idx, 0)
            formats_grid.addWidget(v_lbl, row_idx, 1)
            self._about_format_desc_labels.append(v_lbl)
        formats_card.body_layout.addLayout(formats_grid)

        dnd_tip = QLabel(
            "Tip: Drag and drop TIFF files, folders, .pyfig, .pyroi / .roi / .zip, "
            ".png masks, .pyreg, or .json parameter files directly onto the workspace."
        )
        dnd_tip.setObjectName("MutedLabel")
        dnd_tip.setWordWrap(True)
        dnd_tip.setMinimumWidth(0)
        dnd_tip.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        formats_card.body_layout.addWidget(dnd_tip)
        formats_card.body_layout.addStretch(1)
        grid.addWidget(formats_card, 2, 1)

        # Row 3, Col 0: Developers & Credits card
        dev_card = CardFrame("Developers & Credits")
        origin_lbl = QLabel(
            "Based on code originally developed by Sophie Brasselet "
            "(Institut Fresnel, CNRS)."
        )
        origin_lbl.setWordWrap(True)
        origin_lbl.setMinimumWidth(0)
        origin_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dev_card.body_layout.addWidget(origin_lbl)

        devs_lbl = QLabel(
            f"\u2022 Cristel Chandre \u2014 Institut de Math\u00E9matiques de Marseille, CNRS ({CONTACT_EMAIL})\n"
            "\u2022 Manos Mavrakis \u2014 Institut Fresnel, CNRS (manos.mavrakis@cnrs.fr)\n"
            "\u2022 Sophie Brasselet \u2014 Institut Fresnel, CNRS (sophie.brasselet@fresnel.fr)"
        )
        devs_lbl.setWordWrap(True)
        devs_lbl.setMinimumWidth(0)
        devs_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dev_card.body_layout.addWidget(devs_lbl)
        dev_card.body_layout.addStretch(1)
        grid.addWidget(dev_card, 3, 0)

        # Row 3, Col 1: License & Acknowledgments card
        lic_card = CardFrame("License & Acknowledgments")
        stack_lbl = QLabel(
            "Built with Python using PySide6 (Qt 6), NumPy, SciPy, OpenCV, scikit-image, "
            "Matplotlib, Pillow, tifffile, roifile, openpyxl, colorcet, joblib, "
            "requests, and packaging.\n"
            "UI assets include Google Material Design icons and the Nunito typeface."
        )
        stack_lbl.setObjectName("MutedLabel")
        stack_lbl.setWordWrap(True)
        stack_lbl.setMinimumWidth(0)
        stack_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lic_card.body_layout.addWidget(stack_lbl)

        lic_divider = QFrame()
        lic_divider.setObjectName("CardDivider")
        lic_divider.setFrameShape(QFrame.Shape.HLine)
        lic_card.body_layout.addWidget(lic_divider)

        lic_lbl = QLabel(
            "BSD 2-Clause License\n"
            "Copyright \u00A9 2021\u20132026, Cristel Chandre. All rights reserved."
        )
        lic_lbl.setWordWrap(True)
        lic_lbl.setMinimumWidth(0)
        lic_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lic_card.body_layout.addWidget(lic_lbl)
        lic_card.body_layout.addStretch(1)
        grid.addWidget(lic_card, 3, 1)

        grid.setRowStretch(4, 1)
        return scroll

    # ------------------------------------------------------------------
    # Startup, state helpers, and parameter builders
    # ------------------------------------------------------------------

    def startup(self) -> None:
        self.method_combo.blockSignals(True)
        self.method_combo.setCurrentText("1PF")
        self.method_combo.blockSignals(False)

        self.define_variable_table("1PF")
        self.CD = Calibration("1PF", interactive=False)
        labels = self.CD.list("1PF")
        self.calib_combo.clear()
        self.calib_combo.addItems(labels)
        self.calib_combo.setCurrentIndex(0)
        self._last_calib_label = self.calib_combo.currentText()
        self._update_calib_name_display()
        self.polar_combo.setCurrentText("UL90-UR0-LR135-LL45")
        self._update_calibration_card("1PF")
        self._update_live_inspector_availability("1PF")
        self.thrsh_colormap = "hot"
        self.tabs.setCurrentIndex(0)
        self.removed_intensity = 0.0
        self._restore_settings()

    def _apply_method_silently(self, method: str) -> None:
        """Select ``method`` during startup restoration without modal dialogs."""
        self.method_combo.blockSignals(True)
        self.method_combo.setCurrentText(method)
        self.method_combo.blockSignals(False)
        self.define_variable_table(method)
        self.CD = Calibration(method, interactive=False)
        labels = self.CD.list(method)
        self.calib_combo.blockSignals(True)
        self.calib_combo.clear()
        self.calib_combo.addItems(labels)
        self.calib_combo.setCurrentIndex(0)
        self.calib_combo.blockSignals(False)
        self._update_calib_name_display()
        self._update_calibration_card(method)
        self._update_live_inspector_availability(method)
        self._update_status_bar()

    def _compute_initial_window_size(
        self, screen: Optional[Any] = None
    ) -> Tuple[int, int]:
        """Compute initial window size anchored to 2/3 of screen height with aspect ratio 1.45."""
        target_screen = screen or self.screen() or QGuiApplication.primaryScreen()
        if target_screen is None:
            return DEFAULT_WINDOW_SIZE
        geom = target_screen.geometry()
        avail = target_screen.availableGeometry()
        target_h = int(round(geom.height() * (2.0 / 3.0)))
        target_h = max(self.minimumHeight(), min(avail.height(), target_h))
        target_w = int(round(target_h * DEFAULT_WINDOW_ASPECT))
        target_w = max(self.minimumWidth(), min(avail.width(), target_w))
        return target_w, target_h

    def _restore_settings(self) -> None:
        settings = self.settings_store.load()
        defaults = AppSettings()

        # Always open at 2/3 of the active screen height (restoring saved position when on-screen)
        target_screen = self.screen() or QGuiApplication.primaryScreen()
        if settings.window_x is not None and settings.window_y is not None:
            saved_pt = QPoint(settings.window_x, settings.window_y)
            for scr in QGuiApplication.screens():
                if scr.availableGeometry().contains(saved_pt):
                    target_screen = scr
                    break
        init_w, init_h = self._compute_initial_window_size(target_screen)
        self.resize(init_w, init_h)
        if settings.window_x is not None and settings.window_y is not None:
            saved_rect = QRect(settings.window_x, settings.window_y, init_w, init_h)
            screens = QGuiApplication.screens()
            if not screens or any(
                screen.availableGeometry().intersects(saved_rect)
                for screen in screens
            ):
                if target_screen is not None:
                    avail = target_screen.availableGeometry()
                    clamped_x = max(
                        avail.left(),
                        min(settings.window_x, avail.right() - init_w + 1),
                    )
                    clamped_y = max(
                        avail.top(),
                        min(settings.window_y, avail.bottom() - init_h + 1),
                    )
                    self.move(clamped_x, clamped_y)
                else:
                    self.move(settings.window_x, settings.window_y)
        elif target_screen is not None:
            avail = target_screen.availableGeometry()
            self.move(
                avail.left() + max(0, (avail.width() - init_w) // 2),
                avail.top() + max(0, (avail.height() - init_h) // 2),
            )

        if settings.last_dir and Path(settings.last_dir).is_dir():
            self.last_opened_dir = Path(settings.last_dir)

        # Always start every session with default analysis, figure, and export parameters
        if defaults.method != self.method_combo.currentText():
            self._apply_method_silently(defaults.method)

        self.pixel_size_spin.setValue(defaults.pixel_size)

        for cb, checked in zip(self.show_checks, defaults.show_figures):
            cb.setChecked(checked)
        for cb, checked in zip(self.save_checks, defaults.save_figures):
            cb.setChecked(checked)
        self.figure_ext_combo.setCurrentText(defaults.figure_extension)
        self.click_save_output()

        for cb, checked in zip(self.extension_checks, defaults.export_extensions):
            cb.setChecked(checked)
        self.per_roi_check.setChecked(defaults.per_roi)

        self.add_axes_checkbox.setChecked(defaults.show_axes)
        self.colorbar_checkbox.setChecked(defaults.show_colorbar)
        self.scale_bar_checkbox.setChecked(defaults.show_scale_bar)
        self.scale_bar_length_spin.setValue(defaults.scale_bar_length_um)
        self._set_combo_case_insensitive(
            self.scale_bar_loc_combo, defaults.scale_bar_location
        )
        self._set_combo_case_insensitive(
            self.scale_bar_color_combo, defaults.scale_bar_color
        )
        self.colorblind_checkbox.setChecked(defaults.colorblind)
        self.link_figures_checkbox.setChecked(defaults.link_figures)
        self.figure_links.set_enabled(defaults.link_figures)
        self.dock_results_checkbox.setChecked(defaults.dock_results)
        self._sync_results_tab(defaults.dock_results)
        self.dock_figures_checkbox.setChecked(defaults.dock_figures)
        self._sync_figures_tab(defaults.dock_figures)
        self.stick_x_spin.setValue(defaults.stick_x)
        self.stick_y_spin.setValue(defaults.stick_y)
        self.histo_nbins_spin.setValue(defaults.histo_nbins)
        self.set_roi_shape(defaults.roi_shape)
        self.set_theme_mode(self._initial_theme_mode or detect_desktop_theme_mode())

        self.recent_paths = prune_missing_paths(settings.recent_paths)
        rebuild_recent_menu(self, self.recent_paths)
        self._refresh_status_hud()

    def _save_settings(self) -> None:
        # Persist only window geometry and paths; analysis parameters and startup theme reset
        settings = AppSettings(
            window_width=self.width(),
            window_height=self.height(),
            window_x=self.x(),
            window_y=self.y(),
            last_dir=str(self.initial_dir()),
            recent_paths=list(self.recent_paths),
        )
        self.settings_store.save(settings)

    def _record_recent_path(self, path: Path) -> None:
        self.recent_paths = update_recent_paths(self.recent_paths, path)
        rebuild_recent_menu(self, self.recent_paths)
        self.settings_store.save_recent_paths(self.recent_paths)

    def open_recent_path(self, path: Path) -> None:
        """Open a file or folder selected from ``File → Open Recent``."""
        if not path.exists():
            self.recent_paths = prune_missing_paths(self.recent_paths)
            rebuild_recent_menu(self, self.recent_paths)
            self.settings_store.save_recent_paths(self.recent_paths)
            prompt_action(
                self,
                f"'{path.name}' no longer exists and was removed from Recent Files.",
                ("OK",),
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )
            return
        self.handle_dropped_paths([path])

    def clear_recent_paths(self) -> None:
        """Clear the ``File → Open Recent`` list."""
        self.recent_paths = []
        rebuild_recent_menu(self, self.recent_paths)
        self.settings_store.save_recent_paths(self.recent_paths)

    def initial_dir(self) -> Path:
        if hasattr(self, "stack"):
            return self.stack.folder
        return self.last_opened_dir

    def set_theme_mode(self, mode: str) -> None:
        """Switch live between ``'dark'`` and ``'light'`` PyPOLAR themes."""
        normalized = normalize_theme_mode(mode)
        self.theme_mode = normalized
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, font_family=self._font_family, theme_mode=normalized)

        p = get_palette(normalized)
        apply_matplotlib_theme(normalized)
        if hasattr(self, "_dark_theme_action"):
            self._dark_theme_action.setChecked(normalized == "dark")
        if hasattr(self, "_light_theme_action"):
            self._light_theme_action.setChecked(normalized == "light")
        self._update_theme_toggle_button()
        self._refresh_close_figures_icons()

        if hasattr(self, "intensity_fig") and hasattr(self, "thrsh_fig"):
            if not hasattr(self, "stack"):
                self._render_empty_canvas(
                    self.intensity_axis,
                    self.intensity_fig,
                    self.intensity_canvas_widget,
                )
                self._render_empty_canvas(
                    self.thrsh_axis, self.thrsh_fig, self.thrsh_canvas_widget
                )
            else:
                self.intensity_fig.set_facecolor(p.plot_bg)
                self.intensity_canvas_widget.canvas.draw_idle()
                bg_thr = (
                    "#000000"
                    if self.no_background_button.isChecked()
                    else p.plot_bg
                )
                self.thrsh_fig.set_facecolor(bg_thr)
                self.ontab_thrsh()

        for fig in self._all_output_figures():
            apply_figure_theme(fig, normalized)

        if self._live_fit_inspector is not None:
            self._live_fit_inspector.apply_theme_palette()
        if self._colorbar_dialog is not None:
            self._colorbar_dialog.apply_theme_palette()
        if self._reg_quality_dialog is not None:
            self._reg_quality_dialog.apply_theme_palette()
        if self._edge_close_btn is not None:
            self._edge_close_btn.setIcon(
                self.icons.get("close", color=p.blue[0], size=16)
            )
        self._update_edge_dock_button()
        for sw in self.findChildren(ToggleSwitch):
            sw.update()
        if hasattr(self, "sidebar_toggle_btn"):
            self.sidebar_toggle_btn.update()
        self._refresh_status_hud()

    def _update_sidebar_toggle_ui(self, is_open: bool) -> None:
        shortcut = format_shortcut("Ctrl+B")
        if hasattr(self, "sidebar_toggle_btn"):
            self.sidebar_toggle_btn.set_sidebar_open(is_open)
            self.sidebar_toggle_btn.setToolTip(
                f"Hide left panel ({shortcut})"
                if is_open
                else f"Show left panel ({shortcut})"
            )
        if hasattr(self, "_act_toggle_sidebar"):
            self._act_toggle_sidebar.blockSignals(True)
            self._act_toggle_sidebar.setChecked(is_open)
            self._act_toggle_sidebar.blockSignals(False)

    def toggle_sidebar(self, visible: Optional[bool] = None) -> bool:
        """Collapse or reopen the left workflow sidebar and return its new state."""
        if not hasattr(self, "sidebar"):
            return True
        target = self.sidebar.isHidden() if visible is None else bool(visible)
        if not target:
            self._sync_mini_sidebar_alignment()
        self.sidebar.setVisible(target)
        if hasattr(self, "mini_sidebar"):
            self.mini_sidebar.setVisible(not target)
            if hasattr(self, "_sidebar_scroll") and hasattr(self, "_mini_sidebar_scroll"):
                if not target:
                    self._mini_sidebar_scroll.verticalScrollBar().setValue(
                        self._sidebar_scroll.verticalScrollBar().value()
                    )
                else:
                    self._sidebar_scroll.verticalScrollBar().setValue(
                        self._mini_sidebar_scroll.verticalScrollBar().value()
                    )
        self._update_sidebar_toggle_ui(target)
        self._update_thrsh_slider_widths()
        if hasattr(self, "_drop_overlay") and self._drop_overlay.isVisible():
            self._show_drop_overlay()
        return target

    def _make_rail_divider(self, parent: QWidget) -> QFrame:
        """Create a subtle centered 1 px horizontal divider for vertical tool rails."""
        line = QFrame(parent)
        line.setObjectName("RailDivider")
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedSize(32, 1)
        return line

    def _refresh_close_figures_icons(self) -> None:
        """Keep Close Figures cross icon red at rest (matching text) and white on hover."""
        p = get_palette(self.theme_mode)
        normal_ic = self.icons.get("close", color=p.danger_text, size=18)
        hover_ic = self.icons.get("close", color="#FFFFFF", size=18)
        if hasattr(self, "_sidebar_close_figs_btn"):
            install_hover_icon(self._sidebar_close_figs_btn, normal_ic, hover_ic)
        if hasattr(self, "mini_close_figs_btn"):
            install_hover_icon(self.mini_close_figs_btn, normal_ic, hover_ic)

    def _update_theme_toggle_button(self) -> None:
        if not hasattr(self, "theme_toggle_btn"):
            return
        shortcut = format_shortcut("Ctrl+Shift+T")
        if self.theme_mode == "dark":
            self.theme_toggle_btn.setIcon(self.icons.get("sun", size=16))
            self.theme_toggle_btn.setToolTip(f"Switch to Light Theme ({shortcut})")
        else:
            self.theme_toggle_btn.setIcon(self.icons.get("moon", size=16))
            self.theme_toggle_btn.setToolTip(f"Switch to Dark Theme ({shortcut})")

    def toggle_theme_mode(self) -> None:
        """Toggle between Dark and Light themes."""
        self.set_theme_mode("light" if self.theme_mode == "dark" else "dark")

    def _refresh_status_hud(self) -> None:
        """Update the compact pill badges on the right side of the status bar."""
        if not hasattr(self, "hud_method_pill"):
            return
        self.hud_method_pill.setText(self.method_combo.currentText())

        if hasattr(self, "stack"):
            if self.stack.nangle > 1:
                size_txt = (
                    f"{self.stack.width} \u00D7 {self.stack.height} \u00D7 {self.stack.nangle}"
                )
            else:
                size_txt = f"{self.stack.width} \u00D7 {self.stack.height}"
            self.hud_size_pill.setText(size_txt)
            self.hud_size_pill.setVisible(True)
        else:
            self.hud_size_pill.setVisible(False)

        dark_txt = (
            self.dark_input.text().strip() or "0"
            if hasattr(self, "dark_input")
            else "0"
        )
        self.hud_dark_pill.setText(f"Dark {dark_txt}")

        offset_val = (
            float(self.offset_angle_spin.value())
            if hasattr(self, "offset_angle_spin")
            else 0.0
        )
        self.hud_offset_pill.setText(f"Offset {offset_val:g}\u00B0")

        p = get_palette(self.theme_mode)
        polar_stem = (
            "counterclockwise"
            if self.polar_dir_value == "counterclockwise"
            else "clockwise"
        )
        polar_label = (
            "Counter-clockwise" if polar_stem == "counterclockwise" else "Clockwise"
        )
        self.hud_polar_pill.setPixmap(
            self.icons.pixmap(polar_stem, color=p.orange[0], size=14)
        )
        self.hud_polar_pill.setToolTip(f"Incident polarization direction: {polar_label}")

        method = self.method_combo.currentText()
        if method.startswith("4POLAR") and hasattr(self, "polar_combo"):
            order_label = self.polar_combo.currentText()
            self.hud_polar4_pill.setText(order_label)
            self.hud_polar4_pill.setToolTip(
                f"4POLAR quadrant polarization order: {order_label}"
            )
            self.hud_polar4_pill.setVisible(True)
        else:
            self.hud_polar4_pill.setVisible(False)

        bw = int(self.bin_w_spin.value()) if hasattr(self, "bin_w_spin") else 1
        bh = int(self.bin_h_spin.value()) if hasattr(self, "bin_h_spin") else 1
        if bw > 1 or bh > 1:
            self.hud_bin_pill.setText(f"Bin {bw}\u00D7{bh}")
            self.hud_bin_pill.setVisible(True)
        else:
            self.hud_bin_pill.setVisible(False)

    def _default_status_message(self) -> str:
        """Return the baseline status text reflecting the current workspace & active tools."""
        if (
            self._live_fit_inspector is not None
            and self._live_fit_inspector.isVisible()
        ):
            if self._live_fit_cids:
                return (
                    "Live Fit Inspector active — hover any Composite figure to "
                    "inspect I(\u03B1) vs. fit (double-click to lock)."
                )
            return (
                "Live Fit Inspector open — run analysis with Composite shown to "
                "inspect pixels on hover."
            )
        if self.open_mode == "Open folder" and self.filelist and hasattr(self, "stack"):
            return (
                f"Folder: {self.stack.folder.name} ({len(self.filelist)} stacks) "
                f"— {self.stack.name}"
            )
        if hasattr(self, "stack"):
            return self.stack.name
        return self._DEFAULT_READY_STATUS

    def _update_status_bar(
        self, message: Optional[str] = None, *, timeout_ms: Optional[int] = None
    ) -> None:
        self._refresh_status_hud()
        if hasattr(self, "_status_reset_timer"):
            self._status_reset_timer.stop()
        if message is not None:
            self.status_label.setText(message)
            effective_timeout = 5000 if timeout_ms is None else int(timeout_ms)
            if effective_timeout > 0 and hasattr(self, "_status_reset_timer"):
                self._status_reset_timer.start(effective_timeout)
            return
        self.status_label.setText(self._default_status_message())

    def current_analysis_params(self) -> AnalysisParams:
        try:
            dark_val = float(self.dark_input.text())
        except ValueError:
            dark_val = 0.0
        try:
            ilow_val = float(self.ilow_input.text())
        except ValueError:
            ilow_val = 0.0
        return AnalysisParams(
            method=self.method_combo.currentText(),
            polar_dir=self.polar_dir_value,
            offset_angle=float(self.offset_angle_spin.value()),
            dark=dark_val,
            removed_intensity=float(self.removed_intensity),
            bin_width=int(self.bin_w_spin.value()),
            bin_height=int(self.bin_h_spin.value()),
            stick_rotation=float(self.stick_rotation_spin.value()),
            figure_rotation=float(self.figure_rotation_spin.value()),
            reference_angle=float(self.reference_angle_spin.value()),
            ilow=ilow_val,
            calibration_name=self.CD.name if hasattr(self, "CD") else "",
            polar_order=self.polar_combo.currentText(),
            beads_name=self.beads_name,
            contrast_threshold=self.contrastThreshold,
            sigma=self.sigma,
        )

    @staticmethod
    def _set_combo_case_insensitive(combo: QComboBox, value: str) -> None:
        target = (value or "").strip().lower()
        for idx in range(combo.count()):
            if combo.itemText(idx).strip().lower() == target:
                combo.setCurrentIndex(idx)
                return
        if combo.isEditable() and value.strip():
            combo.setCurrentText(value.strip())

    def _current_plot_options(self) -> PlotOptions:
        return PlotOptions(
            figsize=self.figsize,
            contrast=self.contrast_intensity_slider.value() / 100.0,
            figure_rotation=float(self.figure_rotation_spin.value()),
            colorblind=self.colorblind_checkbox.isChecked(),
            show_axes=self.add_axes_checkbox.isChecked(),
            show_colorbar=self.colorbar_checkbox.isChecked(),
            show_scale_bar=self.scale_bar_checkbox.isChecked(),
            pixel_size_nm=float(self.pixel_size_spin.value()),
            scale_bar_length_um=float(self.scale_bar_length_spin.value()),
            scale_bar_location=(
                self.scale_bar_loc_combo.currentText().strip().lower() or "lower right"
            ),
            scale_bar_color=(
                self.scale_bar_color_combo.currentText().strip() or "white"
            ),
            nbins=int(self.histo_nbins_spin.value()),
            step_x=int(self.stick_x_spin.value()),
            step_y=int(self.stick_y_spin.value()),
            figure_extension=self.figure_ext_combo.currentText(),
        )

    def toggle_about_tab(self) -> None:
        about_idx = self.tabs.count() - 1
        self.tabs.setCurrentIndex(
            0 if self.tabs.currentIndex() == about_idx else about_idx
        )

    def open_colorbar_generator(self) -> None:
        """Open the interactive Colorbar Generator window."""
        if self._colorbar_dialog is None:
            self._colorbar_dialog = ColorbarDialog(
                self.icons,
                initial_colorblind=self.colorblind_checkbox.isChecked(),
                initial_dir_provider=self.initial_dir,
                parent=self,
            )
        else:
            self._colorbar_dialog.apply_theme_palette()
        self._colorbar_dialog.show()
        self._colorbar_dialog.raise_()
        self._colorbar_dialog.activateWindow()

    def _sync_results_tab(self, enabled: bool) -> None:
        """Create and insert the Results tab only when dock results is enabled; remove when off."""
        if enabled:
            if self.summary_table_widget is None:
                self.summary_table_widget = SummaryTableWidget(
                    self.icons,
                    initial_dir_provider=self.initial_dir,
                    parent=self.tabs,
                )
                self.summary_table_widget.status_message.connect(
                    self._update_status_bar
                )
                self.summary_table_widget.row_selected.connect(
                    self._on_results_row_selected
                )
                apply_uniform_icon_spacing(self.summary_table_widget)
            if self.tabs.indexOf(self.summary_table_widget) < 0:
                self.tabs.insertTab(2, self.summary_table_widget, "Results")
        else:
            if self.summary_table_widget is not None:
                idx = self.tabs.indexOf(self.summary_table_widget)
                if idx >= 0:
                    self.tabs.removeTab(idx)
                self.summary_table_widget.clear_results()
                self.summary_table_widget.deleteLater()
                self.summary_table_widget = None
            if self._highlighted_roi_indx is not None:
                self._highlighted_roi_indx = None
                self.ontab_intensity()
                self.ontab_thrsh()

    def _on_results_row_selected(self, stack_name: str, roi_str: str) -> None:
        """Highlight the corresponding ROI on both canvases when a Results row is clicked."""
        new_highlight: Optional[int] = None
        if (
            stack_name
            and roi_str
            and hasattr(self, "datastack")
            and stack_name in (self.datastack.name, self.datastack.stem)
        ):
            try:
                candidate = int(roi_str)
            except ValueError:
                candidate = None
            if candidate is not None and any(
                r.get("indx") == candidate for r in self.datastack.rois
            ):
                new_highlight = candidate
        if new_highlight != self._highlighted_roi_indx:
            self._highlighted_roi_indx = new_highlight
            self.ontab_intensity()
            self.ontab_thrsh()
            if new_highlight is not None:
                self._update_status_bar(
                    f"Highlighted ROI #{new_highlight} from Results table"
                )

    def _on_docked_figure_removed(self, fig: Any) -> None:
        self.figure_links.unregister_figure(fig)
        self._prune_live_inspector_figure(fig)

    def _sync_figures_tab(self, enabled: bool) -> None:
        """Create and insert the Figures tab only when docked figures are enabled; remove when off."""
        if enabled:
            if self.docked_figures_widget is None:
                self.docked_figures_widget = DockedFiguresWidget(
                    self.icons,
                    on_figure_removed=self._on_docked_figure_removed,
                    on_figure_undocked=self._on_figure_undocked,
                    parent=self.tabs,
                )
                apply_uniform_icon_spacing(self.docked_figures_widget)
            if self.tabs.indexOf(self.docked_figures_widget) < 0:
                results_idx = (
                    self.tabs.indexOf(self.summary_table_widget)
                    if self.summary_table_widget is not None
                    else -1
                )
                insert_pos = results_idx + 1 if results_idx >= 0 else 2
                self.tabs.insertTab(insert_pos, self.docked_figures_widget, "Figures")
        else:
            if self.docked_figures_widget is not None:
                idx = self.tabs.indexOf(self.docked_figures_widget)
                if idx >= 0:
                    self.tabs.removeTab(idx)
                for fig in list(self.docked_figures_widget.figures):
                    self._prune_live_inspector_figure(fig)
                self.docked_figures_widget.clear_figures()
                self.docked_figures_widget.deleteLater()
                self.docked_figures_widget = None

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
        self._undocked_figure_windows.append(win)
        win.show()
        win.raise_()
        win.activateWindow()
        self._update_status_bar(f"Undocked '{title}'")
        return win

    def _on_figure_redocked(self, win: UndockedFigureWindow) -> None:
        """Return an undocked figure and its live canvas back into the Figures tab."""
        if win in self._undocked_figure_windows:
            self._undocked_figure_windows.remove(win)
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
        if self._colorbar_dialog is not None:
            self._colorbar_dialog.close_colorbar_windows()
        self._detach_live_inspector_hooks()
        if self._live_fit_inspector is not None:
            self._live_fit_inspector.clear_display()
        self.figure_links.clear()

    def collect_analysis_preset(self, name: str = "PyPOLAR Parameters") -> AnalysisPreset:
        """Snapshot the active GUI configuration into a shareable :class:`AnalysisPreset`."""
        try:
            dark_val = float(self.dark_input.text())
        except ValueError:
            dark_val = 0.0
        try:
            ilow_val = float(self.ilow_input.text())
        except ValueError:
            ilow_val = 0.0
        return AnalysisPreset(
            name=name,
            method=self.method_combo.currentText(),
            dark=dark_val,
            manual_dark=self.dark_switch.isChecked(),
            removed_intensity=float(self.removed_intensity),
            bin_width=int(self.bin_w_spin.value()),
            bin_height=int(self.bin_h_spin.value()),
            polar_dir=self.polar_dir_value,
            offset_angle=float(self.offset_angle_spin.value()),
            manual_offset_angle=self.offset_switch.isChecked(),
            stick_rotation=float(self.stick_rotation_spin.value()),
            figure_rotation=float(self.figure_rotation_spin.value()),
            reference_angle=float(self.reference_angle_spin.value()),
            calibration_label=self.calib_combo.currentText(),
            calibration_path=self.custom_calibration_path,
            polar_order=self.polar_combo.currentText(),
            registration_path=self.registration_path,
            analysis_option=self.option_combo.currentText(),
            ilow=ilow_val,
            auto_threshold_method="",
            pixel_size=int(self.pixel_size_spin.value()),
            per_roi=self.per_roi_check.isChecked(),
            edge_detection=self.edge_button.isChecked(),
            canny_low=(
                float(self.canny_low_spin.value())
                if self._edge_tab_widget is not None and hasattr(self, "canny_low_spin")
                else 60.0
            ),
            canny_high=(
                float(self.canny_high_spin.value())
                if self._edge_tab_widget is not None and hasattr(self, "canny_high_spin")
                else 100.0
            ),
            canny_min_length=(
                int(self.canny_len_spin.value())
                if self._edge_tab_widget is not None and hasattr(self, "canny_len_spin")
                else 100
            ),
            canny_window=(
                int(self.canny_smooth_spin.value())
                if self._edge_tab_widget is not None and hasattr(self, "canny_smooth_spin")
                else 20
            ),
            layer_distance=(
                int(self.layer_dist_spin.value())
                if self._edge_tab_widget is not None and hasattr(self, "layer_dist_spin")
                else 0
            ),
            layer_width=(
                int(self.layer_width_spin.value())
                if self._edge_tab_widget is not None and hasattr(self, "layer_width_spin")
                else 10
            ),
            show_figures=tuple(cb.isChecked() for cb in self.show_checks),  # type: ignore[arg-type]
            save_figures=tuple(cb.isChecked() for cb in self.save_checks),  # type: ignore[arg-type]
            figure_extension=self.figure_ext_combo.currentText(),
            export_csv=self.extension_checks[0].isChecked(),
            export_mat=self.extension_checks[1].isChecked(),
            export_excel=self.extension_checks[2].isChecked(),
            export_gif=self.extension_checks[3].isChecked(),
            show_axes=self.add_axes_checkbox.isChecked(),
            show_colorbar=self.colorbar_checkbox.isChecked(),
            show_scale_bar=self.scale_bar_checkbox.isChecked(),
            scale_bar_length_um=float(self.scale_bar_length_spin.value()),
            scale_bar_location=(
                self.scale_bar_loc_combo.currentText().strip().lower() or "lower right"
            ),
            scale_bar_color=(
                self.scale_bar_color_combo.currentText().strip() or "white"
            ),
            colorblind=self.colorblind_checkbox.isChecked(),
            stick_x=int(self.stick_x_spin.value()),
            stick_y=int(self.stick_y_spin.value()),
            histo_nbins=int(self.histo_nbins_spin.value()),
        )

    def apply_analysis_preset(self, preset: AnalysisPreset) -> None:
        """Apply a loaded :class:`AnalysisPreset` to all GUI controls."""
        # Method & calibration (avoid interactive popups while loading preset)
        self.method_combo.blockSignals(True)
        self.method_combo.setCurrentText(preset.method)
        self.method_combo.blockSignals(False)
        self.define_variable_table(preset.method)

        if preset.calibration_path and Path(preset.calibration_path).exists():
            try:
                self.CD = Calibration(
                    preset.method,
                    file_path=Path(preset.calibration_path),
                    interactive=False,
                )
                self.custom_calibration_path = preset.calibration_path
            except Exception as exc:
                logger.warning(
                    "Failed to load preset calibration %s: %s",
                    preset.calibration_path,
                    exc,
                )
                self.CD = Calibration(
                    preset.method, label=preset.calibration_label, interactive=False
                )
                self.custom_calibration_path = ""
        else:
            self.CD = Calibration(
                preset.method, label=preset.calibration_label, interactive=False
            )
            self.custom_calibration_path = ""
        labels = self.CD.list(preset.method)
        self.calib_combo.blockSignals(True)
        self.calib_combo.clear()
        self.calib_combo.addItems(labels)
        if preset.calibration_label in labels:
            self.calib_combo.setCurrentText(preset.calibration_label)
        self.calib_combo.blockSignals(False)
        self._last_calib_label = self.calib_combo.currentText()
        self._update_calib_name_display()
        self._update_calibration_card(preset.method)
        self._update_live_inspector_availability(preset.method)

        if preset.polar_order and preset.polar_order in self.dict_polar:
            self.polar_combo.setCurrentText(preset.polar_order)
        if preset.registration_path and Path(preset.registration_path).exists():
            try:
                self.registration = load_registration(Path(preset.registration_path))
                self.registration_path = preset.registration_path
            except Exception as exc:
                logger.warning(
                    "Failed to load preset registration %s: %s",
                    preset.registration_path,
                    exc,
                )
                prompt_action(
                    self,
                    f"Could not load registration referenced by preset:\n{exc}",
                    ("OK",),
                    title="Registration Load Failed",
                    pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
                )

        self.dark_switch.setChecked(preset.manual_dark)
        self.dark_input.setEnabled(preset.manual_dark)
        self.dark_input.setText(f"{preset.dark:g}")
        self.removed_intensity = preset.removed_intensity
        self.intensity_removal_label.setText(
            f"Removed intensity value = {int(round(self.removed_intensity))}"
        )

        self.bin_w_spin.setValue(preset.bin_width)
        self.bin_h_spin.setValue(preset.bin_height)
        self.polar_dir_value = preset.polar_dir
        self.polarization_button.setText(
            "Direction: Clockwise"
            if preset.polar_dir == "clockwise"
            else "Direction: Counter-clockwise"
        )
        self.polarization_button.setIcon(
            self.icons.get(
                preset.polar_dir, size=18, pad_right=max(0, ICON_TEXT_GAP_PX - 2)
            )
        )
        self.offset_switch.setChecked(preset.manual_offset_angle)
        self.offset_angle_spin.setEnabled(preset.manual_offset_angle)
        self.offset_angle_spin.setValue(preset.offset_angle)
        self.stick_rotation_spin.setValue(preset.stick_rotation)
        self.figure_rotation_spin.setValue(preset.figure_rotation)
        self.reference_angle_spin.setValue(preset.reference_angle)

        self.pixel_size_spin.setValue(preset.pixel_size)
        self.option_combo.setCurrentText(preset.analysis_option)
        self._last_analysis_option = self.option_combo.currentText()

        for cb, val in zip(self.show_checks, preset.show_figures):
            cb.setChecked(val)
        for cb, val in zip(self.save_checks, preset.save_figures):
            cb.setChecked(val)
        self.figure_ext_combo.setCurrentText(preset.figure_extension)
        for cb, val in zip(
            self.extension_checks,
            (preset.export_csv, preset.export_mat, preset.export_excel, preset.export_gif),
        ):
            cb.setChecked(val)
        self.per_roi_check.setChecked(preset.per_roi)
        self.add_axes_checkbox.setChecked(preset.show_axes)
        self.colorbar_checkbox.setChecked(preset.show_colorbar)
        self.scale_bar_checkbox.setChecked(preset.show_scale_bar)
        self.scale_bar_length_spin.setValue(preset.scale_bar_length_um)
        self._set_combo_case_insensitive(
            self.scale_bar_loc_combo, preset.scale_bar_location
        )
        self._set_combo_case_insensitive(
            self.scale_bar_color_combo, preset.scale_bar_color
        )
        self.colorblind_checkbox.setChecked(preset.colorblind)
        self.stick_x_spin.setValue(preset.stick_x)
        self.stick_y_spin.setValue(preset.stick_y)
        self.histo_nbins_spin.setValue(preset.histo_nbins)

        if hasattr(self, "stack"):
            self.intensity_callback()
        if preset.auto_threshold_method and hasattr(self, "datastack"):
            thrsh = compute_auto_threshold(
                self.datastack.intensity,
                method=preset.auto_threshold_method,
                mask=self._active_threshold_mask(),
            )
            self._apply_ilow_value(thrsh)
        elif hasattr(self, "datastack"):
            self._apply_ilow_value(preset.ilow)
        else:
            self.ilow_input.setText(f"{preset.ilow:g}")

        if preset.edge_detection and hasattr(self, "stack"):
            self.edge_method = "compute"
            self._insert_edge_detection_tab()
            edge_spins = (
                self.canny_high_spin,
                self.canny_low_spin,
                self.canny_len_spin,
                self.canny_smooth_spin,
                self.layer_dist_spin,
                self.layer_width_spin,
            )
            for sp in edge_spins:
                sp.blockSignals(True)
            try:
                hi_val = max(1, min(255, int(round(preset.canny_high))))
                lo_val = max(0, min(hi_val - 1, int(round(preset.canny_low))))
                self.canny_high_spin.setValue(hi_val)
                self.canny_low_spin.setMaximum(hi_val - 1)
                self.canny_low_spin.setValue(lo_val)
                self.canny_len_spin.setValue(int(preset.canny_min_length))
                self.canny_smooth_spin.setValue(int(preset.canny_window))
                self.layer_dist_spin.setValue(int(preset.layer_distance))
                self.layer_width_spin.setValue(int(preset.layer_width))
            finally:
                for sp in edge_spins:
                    sp.blockSignals(False)
            self.edge_button.setChecked(True)
            self.compute_edges()
        elif not preset.edge_detection and self._edge_tab_widget is not None:
            self._remove_edge_detection()

        self._refresh_status_hud()

    def save_preset_dialog(self) -> None:
        default_path = str(
            self.initial_dir()
            / f"PyPOLAR_{self.method_combo.currentText().replace(' ', '_')}_parameters.json"
        )
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Analysis Parameters",
            default_path,
            "PyPOLAR Parameters (*.json)",
        )
        if not selected:
            return
        out = Path(selected)
        preset = self.collect_analysis_preset(name=out.stem)
        saved = save_preset(preset, out)
        self._update_status_bar(f"Saved analysis parameters to {saved.name}")

    def load_preset_dialog(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Load Analysis Parameters",
            str(self.initial_dir()),
            "PyPOLAR Parameters (*.json)",
        )
        if not selected:
            return
        try:
            preset = load_preset(Path(selected))
        except Exception as exc:
            prompt_action(
                self,
                f"Could not load parameters:\n{exc}",
                ("OK",),
                title="Load Parameters Failed",
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )
            return
        self.apply_analysis_preset(preset)
        self._update_status_bar(f"Loaded analysis parameters '{preset.name}'")

    def initialize_slider(self) -> None:
        if hasattr(self, "datastack"):
            self.stack_slider.setRange(0, self.stack.nangle)
            min_int = float(np.amin(self.datastack.intensity))
            max_int = float(np.amax(self.datastack.intensity))
            self.ilow_input.setText(self.stack.display.format(min_int))
            ratio = min_int / max_int if max_int != 0 else 0.0
            self.ilow_slider.blockSignals(True)
            self.ilow_slider.setValue(int(round(ratio * 1000)))
            self.ilow_slider.blockSignals(False)
            self.contrast_intensity_slider.setValue(100)
            self.contrast_thrsh_slider.setValue(100)
            self.stack_slider.setValue(0)
            self.stack_slider_label.setText("T")

    def initialize_noise(self) -> None:
        self.noise_factor_spin.setValue(1.0)
        self.noise_w_spin.setValue(3)
        self.noise_h_spin.setValue(3)
        self.removed_intensity = 0.0
        self.intensity_removal_label.setText("Removed intensity value = 0")

    def reset_intensity_removal_callback(self) -> None:
        """Recover the state before background intensity removal (value = 0)."""
        self.removed_intensity = 0.0
        self.intensity_removal_label.setText("Removed intensity value = 0")
        self._update_status_bar("Background intensity removal reset to 0")

    def initialize(self) -> None:
        self.initialize_slider()
        self.initialize_noise()
        if hasattr(self, "datastack"):
            self.datastack.rois = []
            self._sync_roi_manager_context()
        if hasattr(self, "stack"):
            self.ilow_input.setText(
                self.stack.display.format(np.amin(self.stack.intensity))
            )
        self.ontab_intensity()
        self.ontab_thrsh()

    def initialize_tables(self) -> None:
        for cb in self.show_checks + self.save_checks + self.extension_checks:
            cb.setChecked(False)
        for cb in getattr(self, "variable_checks", []):
            cb.setChecked(False)
        self.figure_ext_combo.setEnabled(False)

    def click_save_output(self) -> None:
        self.figure_ext_combo.setEnabled(
            any(cb.isChecked() for cb in self.save_checks)
        )

    # ------------------------------------------------------------------
    # Dynamic Variables Table
    # ------------------------------------------------------------------

    def _on_variable_bounds_toggled(self, checked: bool) -> None:
        for edit in getattr(self, "variable_bound_edits", [])[2:]:
            edit.setEnabled(checked)

    def define_variable_table(self, method: str) -> None:
        self.initialize_tables()
        while self.variable_grid.count():
            item = self.variable_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.blockSignals(True)
                w.deleteLater()

        self.variable_bounds_switch.setChecked(False)

        lbl_pal = QLabel("Colormap")
        lbl_pal.setObjectName("MutedLabel")
        lbl_min = QLabel("Min")
        lbl_min.setObjectName("MutedLabel")
        lbl_max = QLabel("Max")
        lbl_max.setObjectName("MutedLabel")
        self.variable_grid.addWidget(lbl_pal, 0, 2, Qt.AlignmentFlag.AlignCenter)
        self.variable_grid.addWidget(lbl_min, 0, 3, Qt.AlignmentFlag.AlignCenter)
        self.variable_grid.addWidget(lbl_max, 0, 4, Qt.AlignmentFlag.AlignCenter)

        method_specs: Dict[str, Tuple[Tuple[str, ...], Tuple[Tuple[int, int], ...]]] = {
            "1PF": (("\u03C1", "\u03C8"), ((0, 180), (40, 180))),
            "4POLAR 2D": (("\u03C1", "\u03C8"), ((0, 180), (40, 180))),
            "CARS": (("\u03C1", "S2", "S4"), ((0, 180), (0, 1), (-1, 1))),
            "SRS": (("\u03C1", "S2", "S4"), ((0, 180), (0, 1), (-1, 1))),
            "2PF": (("\u03C1", "S2", "S4"), ((0, 180), (0, 1), (-1, 1))),
            "SHG": (
                ("\u03C1", "S2", "S4", "S"),
                ((0, 180), (0, 1), (-1, 1), (-1, 1)),
            ),
            "4POLAR 3D": (
                ("\u03C1", "\u03C8", "\u03B7"),
                ((0, 180), (40, 180), (0, 90)),
            ),
        }
        cmap_pairs: Dict[str, Tuple[str, str]] = {
            "\u03C1": ("hsv", COLORWHEEL_TOKEN),
            "\u03C8": ("jet", "viridis"),
            "\u03B7": ("plasma", "plasma"),
            "S2": ("jet", "viridis"),
            "S4": ("jet", "viridis"),
            "S": ("jet", "viridis"),
        }
        allowed_limits: Dict[str, Tuple[float, float]] = {
            "\u03C1": (0.0, 180.0),
            "\u03C8": (0.0, 180.0),
            "\u03B7": (0.0, 90.0),
            "S2": (0.0, 1.0),
            "S4": (-1.0, 1.0),
            "S": (-1.0, 1.0),
        }
        variables, bounds = method_specs[method]
        self.variable_checks: List[QCheckBox] = []
        self.variable_swatches: List[Tuple[ColormapSwatch, Tuple[str, str]]] = []
        self.variable_min_edits: List[QLineEdit] = []
        self.variable_max_edits: List[QLineEdit] = []
        self.variable_bound_edits: List[QLineEdit] = []
        self._variable_bound_limits: List[Tuple[float, float]] = []
        self._variable_default_bounds: List[Tuple[float, float]] = []

        cb_on = (
            self.colorblind_checkbox.isChecked()
            if hasattr(self, "colorblind_checkbox")
            else False
        )
        for row_idx, (symbol, (lo, hi)) in enumerate(zip(variables, bounds)):
            grid_row = row_idx + 1
            lim_lo, lim_hi = allowed_limits.get(symbol, (float(lo), float(hi)))
            cb = QCheckBox()
            lbl = QLabel(symbol)
            lbl.setStyleSheet("font-weight: 700; font-size: 14px;")
            pair = cmap_pairs.get(symbol, ("jet", "viridis"))
            swatch = ColormapSwatch(pair[1] if cb_on else pair[0], width=48, height=11)
            range_tip = f"Allowed range for {symbol}: {lim_lo:g} to {lim_hi:g}"

            min_edit = QLineEdit(str(lo))
            min_edit.setFixedWidth(56)
            min_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            min_edit.setEnabled(False)
            min_edit.setToolTip(range_tip)
            min_edit.setValidator(
                _ClampedDoubleValidator(lim_lo, lim_hi, float(lo), parent=min_edit)
            )
            min_edit.editingFinished.connect(
                lambda r=row_idx: self._clamp_variable_bounds(r, edited="min")
            )

            max_edit = QLineEdit(str(hi))
            max_edit.setFixedWidth(56)
            max_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            max_edit.setEnabled(False)
            max_edit.setToolTip(range_tip)
            max_edit.setValidator(
                _ClampedDoubleValidator(lim_lo, lim_hi, float(hi), parent=max_edit)
            )
            max_edit.editingFinished.connect(
                lambda r=row_idx: self._clamp_variable_bounds(r, edited="max")
            )

            self.variable_grid.addWidget(cb, grid_row, 0)
            self.variable_grid.addWidget(lbl, grid_row, 1)
            self.variable_grid.addWidget(
                swatch, grid_row, 2, Qt.AlignmentFlag.AlignCenter
            )
            self.variable_grid.addWidget(min_edit, grid_row, 3)
            self.variable_grid.addWidget(max_edit, grid_row, 4)

            self.variable_checks.append(cb)
            self.variable_swatches.append((swatch, pair))
            self.variable_min_edits.append(min_edit)
            self.variable_max_edits.append(max_edit)
            self.variable_bound_edits.extend([min_edit, max_edit])
            self._variable_bound_limits.append((lim_lo, lim_hi))
            self._variable_default_bounds.append((float(lo), float(hi)))
        self.variable_grid.setColumnMinimumWidth(1, 28)
        self.variable_grid.setColumnStretch(1, 0)
        self.variable_grid.setColumnStretch(5, 1)

    def _clamp_variable_bounds(
        self, indx: int, *, edited: Optional[str] = None
    ) -> Tuple[float, float]:
        """Clamp ``variable_min_edits[indx]`` and ``variable_max_edits[indx]`` to allowed physical bounds."""
        if (
            indx < 0
            or indx >= len(self._variable_bound_limits)
            or indx >= len(self.variable_min_edits)
            or indx >= len(self.variable_max_edits)
        ):
            return 0.0, 1.0
        lim_lo, lim_hi = self._variable_bound_limits[indx]
        def_lo, def_hi = self._variable_default_bounds[indx]
        min_edit = self.variable_min_edits[indx]
        max_edit = self.variable_max_edits[indx]

        def _parse(text: str, fallback: float) -> float:
            raw = (text or "").strip().replace(",", ".")
            try:
                val = float(raw)
                if not math.isfinite(val):
                    return fallback
                return val
            except ValueError:
                return fallback

        vmin = max(lim_lo, min(lim_hi, _parse(min_edit.text(), def_lo)))
        vmax = max(lim_lo, min(lim_hi, _parse(max_edit.text(), def_hi)))
        if vmin > vmax:
            if edited == "min":
                vmin = vmax
            elif edited == "max":
                vmax = vmin
            else:
                vmin, vmax = vmax, vmin

        min_text = f"{vmin:g}"
        max_text = f"{vmax:g}"
        if min_edit.text() != min_text:
            min_edit.setText(min_text)
        if max_edit.text() != max_text:
            max_edit.setText(max_text)
        return vmin, vmax

    def get_variable(self, indx: int) -> Tuple[bool, float, float]:
        if indx < 0 or indx >= len(self.variable_checks):
            return False, 0.0, 1.0
        vmin, vmax = self._clamp_variable_bounds(indx)
        return (
            self.variable_checks[indx].isChecked(),
            vmin,
            vmax,
        )

    # ------------------------------------------------------------------
    # Edge Detection Tab & Contours
    # ------------------------------------------------------------------

    def edge_button_callback(self) -> None:
        if not hasattr(self, "stack"):
            self.edge_button.setChecked(False)
            return
        if hasattr(self, "edge_contours"):
            self._remove_edge_detection()
            return

        blue_accent = get_palette(self.theme_mode).blue[0]
        choice = prompt_action(
            self,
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
                self,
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
                    self,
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
            def __init__(self, widget: QWidget, parent: Optional[QWidget] = None) -> None:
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

        win = _UndockedEdgeDetectionWindow(self._edge_tab_widget, parent=self)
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
        elif self.edge_method == "download" and getattr(self, "edge_mask", None) is not None:
            raw_contours, _ = cv2.findContours(
                self.edge_mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE
            )
            self.edge_contours = smooth_contours(raw_contours, min_len, win_len)
            self.ontab_thrsh()

    # ------------------------------------------------------------------
    # Secondary Dialogs
    # ------------------------------------------------------------------

    def roimanager_callback(self) -> None:
        rois = self.datastack.rois if hasattr(self, "datastack") else []
        save_file = self.datastack.file if hasattr(self, "datastack") else None
        img_size = (
            (self.datastack.width, self.datastack.height)
            if hasattr(self, "datastack")
            else (256, 256)
        )
        if self.roi_manager is None:
            self.roi_manager = ROIManager(
                rois=rois,
                icons=self.icons,
                default_save_file=save_file,
                initial_dir=self.initial_dir(),
                image_size=img_size,
                default_ilow_provider=self.ilow_input.text,
                snapshot_provider=self._snapshot_rois,
                push_undo=self.push_roi_undo_state,
                parent=self,
            )
            self.roi_manager.rois_loaded.connect(self._on_rois_loaded_from_manager)
            self.roi_manager.rois_changed.connect(self._on_rois_changed)
            self.roi_manager.finished.connect(self._on_roi_manager_closed)
            self.roi_manager.show()
        else:
            self.roi_manager.set_context(
                rois=rois,
                default_save_file=save_file,
                initial_dir=self.initial_dir(),
                image_size=img_size,
            )
            self.roi_manager.raise_()
            self.roi_manager.activateWindow()

    def _sync_roi_manager_context(self) -> None:
        if self.roi_manager is None or not hasattr(self, "datastack"):
            return
        self.roi_manager.set_context(
            rois=self.datastack.rois,
            default_save_file=self.datastack.file,
            initial_dir=self.datastack.folder,
            image_size=(self.datastack.width, self.datastack.height),
        )

    def _set_analysis_option(self, option: str) -> None:
        self.option_combo.blockSignals(True)
        self.option_combo.setCurrentText(option)
        self.option_combo.blockSignals(False)
        self._last_analysis_option = option

    def _on_rois_loaded_from_manager(self, roi_path: Path) -> None:
        self.roifile = Path(roi_path)
        self.roifolder = self.roifile.parent
        self.maskfile = None
        self.maskfolder = None
        self._highlighted_roi_indx = None
        if hasattr(self, "datastack"):
            self._seg_mask = np.ones((self.datastack.height, self.datastack.width))
        self._set_analysis_option("ROI")
        self._reset_ilow_to_zero()
        self.tabs.setCurrentIndex(1)

    def _on_rois_changed(self) -> None:
        self.ontab_intensity()
        self.ontab_thrsh()
        self._refresh_status_hud()

    def _on_roi_manager_closed(self) -> None:
        mgr = self.roi_manager
        if mgr is not None:
            self.roi_manager = None
            if hasattr(self, "datastack"):
                mgr.sync_to_rois()
                self.ontab_intensity()
                self.ontab_thrsh()
            mgr.deleteLater()

    def _on_crop_window_closed(self, _res: int = 0) -> None:
        dlg = self.crop_window
        self.crop_window = None
        if dlg is not None:
            dlg.deleteLater()

    def _on_calib_window_closed(self, _res: int = 0) -> None:
        dlg = self.calib_window
        self.calib_window = None
        if dlg is not None:
            dlg.deleteLater()

    def crop_figures_callback(self) -> None:
        if self.crop_window is None:
            self.crop_window = CropManagerDialog(self, parent=self)
            self.crop_window.finished.connect(self._on_crop_window_closed)
            self.crop_window.show()
        else:
            self.crop_window.sync_to_image_size(
                reset_values=(self.crop_limits is None)
            )
            self.crop_window.raise_()
            self.crop_window.activateWindow()

    def calibration_procedure_callback(self) -> None:
        if self.calib_window is None:
            self.calib_window = CalibrationDialog(self, parent=self)
            self.calib_window.finished.connect(self._on_calib_window_closed)
            self.calib_window.show()
        else:
            self.calib_window.raise_()
            self.calib_window.activateWindow()

    def open_4polar_matrix_dialog(self) -> None:
        method = self.method_combo.currentText()
        if not method.startswith("4POLAR"):
            return
        dlg = CalibrationMatrixDialog(self, method, parent=self)
        dlg.exec()

    # ------------------------------------------------------------------
    # Live Figure Updates
    # ------------------------------------------------------------------

    def _all_output_figures(self) -> List[Any]:
        figs = [
            mgr.canvas.figure
            for mgr in _pylab_helpers.Gcf.get_all_fig_managers()
            if getattr(mgr, "canvas", None) is not None
        ]
        if self.docked_figures_widget is not None:
            figs.extend(self.docked_figures_widget.figures)
        figs.extend(win.figure for win in self._undocked_figure_windows)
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
            elif self.open_mode == "Open figure" and spec is not None and spec.var_values is not None:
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

    # ------------------------------------------------------------------
    # Method, Calibration, File & Option Callbacks
    # ------------------------------------------------------------------

    def method_dropdown_callback(self, method: str) -> None:
        self.define_variable_table(method)
        self.CD = Calibration(method, interactive=False)
        self.custom_calibration_path = ""
        labels = self.CD.list(method)
        self.calib_combo.blockSignals(True)
        self.calib_combo.clear()
        self.calib_combo.addItems(labels)
        self.calib_combo.setCurrentIndex(0)
        self.calib_combo.blockSignals(False)
        self._last_calib_label = self.calib_combo.currentText()
        self._update_calib_name_display()
        self._update_calibration_card(method)
        self._update_live_inspector_availability(method)
        self._update_status_bar()

        if method.startswith("4POLAR"):
            self.open_4polar_registration_prompt()
        self._update_status_bar()

    def open_4polar_registration_prompt(
        self, *, message_prefix: str = ""
    ) -> Optional[str]:
        """Open the 4POLAR Registration prompt (Perform beads registration or Load .pyreg)."""
        self.contrastThreshold = DEFAULT_SIFT_CONTRAST_THRESHOLD
        self.sigma = DEFAULT_SIFT_SIGMA
        base_msg = (
            "Perform: Select a beads file (*.tif)\n\n"
            "Load: Select a registration file (*.pyreg)\n\n"
            "Registration requires a TIFF file whose name includes "
            "'whitelight' (case-insensitive) in the same folder "
            "as the beads file."
        )
        msg = f"{message_prefix}\n\n{base_msg}" if message_prefix else base_msg
        choice = prompt_action(
            self,
            message=msg,
            button_labels=("Perform", "Load", "Cancel"),
            title="4POLAR Registration",
            pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=36),
            primary_label="",
            button_icons={
                "Perform": self.icons.get("play", size=18),
                "Load": self.icons.get("download_file", size=18),
                "Cancel": self.icons.get("close", size=18),
            },
        )
        if choice == "Perform":
            self.perform_registration()
        elif choice == "Load":
            self.load_registration_dialog()
        self._update_status_bar()
        return choice

    def _require_4polar_registration(self, reason: str) -> bool:
        """If 4POLAR is active without a registration, request registration and return whether one is now loaded."""
        if self.method_combo.currentText().startswith("4POLAR") and not self.registration:
            self.open_4polar_registration_prompt(message_prefix=reason)
            return bool(self.registration)
        return True

    def _update_calibration_card(self, method: str) -> None:
        """Show the calibration card only for 1PF / 4POLAR and tailor its controls."""
        is_1pf = method == "1PF"
        is_4polar = method.startswith("4POLAR")
        has_calib = is_1pf or is_4polar

        self.calib_card.setVisible(has_calib)
        self.calib_combo.setEnabled(has_calib)
        if is_1pf:
            self.calib_combo.setToolTip("Select 1PF disk cone by wavelength & date")
        elif is_4polar:
            self.calib_combo.setToolTip("Select 4POLAR calibration matrix")

        self.view_disk_btn.setVisible(is_1pf)
        self.view_disk_btn.setEnabled(is_1pf)
        self.wizard_btn.setVisible(is_1pf)
        self.wizard_btn.setEnabled(is_1pf)
        self.edit_calib_matrix_btn.setVisible(is_4polar)
        self.edit_calib_matrix_btn.setEnabled(is_4polar)
        self.registration_btn.setVisible(is_4polar)
        self.registration_btn.setEnabled(is_4polar)

        self.polar_combo.setEnabled(is_4polar)
        if hasattr(self.polar4_form, "setRowVisible"):
            self.polar4_form.setRowVisible(0, is_4polar)
        else:
            self.polar4_label.setVisible(is_4polar)
            self.polar_combo.setVisible(is_4polar)

    def _update_calib_name_display(self) -> None:
        """Update the calibration name readout and include the full disk name in its tooltip."""
        name = (self.CD.name if hasattr(self, "CD") else "").strip()
        self.calib_name_box.setText(name)
        self.calib_name_box.setCursorPosition(0)
        if name:
            self.calib_name_box.setToolTip(f"Active calibration dataset:\n{name}")
        else:
            self.calib_name_box.setToolTip("Active calibration dataset name")

    def _on_calib_activated(self, _index: int) -> None:
        method = self.method_combo.currentText()
        label = self.calib_combo.currentText()
        prev_cd = getattr(self, "CD", None)
        prev_path = self.custom_calibration_path
        prev_label = self._last_calib_label
        new_cd = Calibration(method, label=label)
        cancelled = label == "other" and (
            (method == "1PF" and new_cd.RhoPsi is None)
            or (method.startswith("4POLAR") and new_cd.invKmat is None)
        )
        if cancelled:
            if prev_cd is not None:
                self.CD = prev_cd
            self.custom_calibration_path = prev_path
            if prev_label:
                self.calib_combo.blockSignals(True)
                self.calib_combo.setCurrentText(prev_label)
                self.calib_combo.blockSignals(False)
            self._update_calib_name_display()
            return
        self.CD = new_cd
        self._last_calib_label = label
        if label != "other":
            self.custom_calibration_path = ""
        self.offset_angle_spin.setValue(float(self.CD.offset_default))
        self._update_calib_name_display()

    def diskcone_display(self) -> None:
        if self.method_combo.currentText() == "1PF" and hasattr(self, "CD"):
            self.CD.display(colorblind=self.colorblind_checkbox.isChecked())

    def _reset_before_open(self) -> None:
        self._cancel_active_canvas_tools()
        if self.roi_manager is not None:
            self.roi_manager.clear_rois()
        self.filelist = []
        self.maskfile = None
        self.roifile = None
        self._remove_edge_detection()

    def _set_open_combo_mode(self, mode: str) -> None:
        idx = self.open_combo.findData(mode)
        if idx >= 0:
            self.open_combo.blockSignals(True)
            self.open_combo.setCurrentIndex(idx)
            self.open_combo.blockSignals(False)

    def _on_open_combo_activated(self, index: int) -> None:
        mode = self.open_combo.itemData(index)
        if isinstance(mode, str):
            self.open_file_action(mode)

    def _open_single_tiff(self, file: Path) -> None:
        if not self._require_4polar_registration(
            "4POLAR requires a registration before opening files or folders."
        ):
            return
        self.open_mode = "Open file"
        self._reset_before_open()
        self.last_opened_dir = file.parent
        self._set_open_combo_mode("Open file")
        self.option_combo.setEnabled(True)
        self.option_combo.setCurrentText("Thresholding")
        self._last_analysis_option = "Thresholding"
        self.open_file(file)
        if hasattr(self, "stack"):
            self.ilow_input.setText(
                self.stack.display.format(np.amin(self.stack.intensity))
            )
            self.ontab_thrsh(update=False)
        self._record_recent_path(file)

    def _open_tiff_batch(
        self,
        files: List[Path],
        source_label: str,
        folder: Path,
        *,
        record_folder: bool = True,
    ) -> None:
        if not self._require_4polar_registration(
            "4POLAR requires a registration before opening files or folders."
        ):
            return
        self.open_mode = "Open folder"
        self._reset_before_open()
        self.last_opened_dir = folder
        self._set_open_combo_mode("Open folder")
        self.filelist = list(files)
        self.open_file(self.filelist[0])
        self.option_combo.setEnabled(True)
        self.option_combo.setCurrentText("Thresholding")
        self._last_analysis_option = "Thresholding"
        self._update_status_bar(
            f"{source_label} ({len(self.filelist)} stacks) — showing {self.filelist[0].name}"
        )
        if hasattr(self, "stack"):
            self.ilow_input.setText(
                self.stack.display.format(np.amin(self.stack.intensity))
            )
            self.ontab_thrsh(update=False)
        if record_folder:
            self._record_recent_path(folder)

    def _open_pyfig_file(self, file: Path) -> None:
        try:
            spec, legacy_fig = load_pyfig_payload(file)
        except Exception as exc:
            logger.warning("Failed to open saved figure %s: %s", file, exc)
            prompt_action(
                self,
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
                    self,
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
                    fig, tab_title=title, hud_position="bottom-right"
                )
                self._on_figure_undocked(fig, canvas_widget, title)

        if self.crop_window is not None:
            self.crop_window.sync_to_image_size(reset_values=True)
        self._record_recent_path(file)
        self._update_status_bar(f"Opened figure: {file.name}")

    def open_file_action(self, mode: str) -> None:
        if mode == "Open file":
            if not self._require_4polar_registration(
                "4POLAR requires a registration before opening files or folders."
            ):
                return
            selected, _ = QFileDialog.getOpenFileName(
                self,
                "Select a TIFF Stack",
                str(self.initial_dir()),
                "TIFF files (*.tif *.tiff)",
            )
            if not selected:
                return
            self._open_single_tiff(Path(selected))

        elif mode == "Open folder":
            if not self._require_4polar_registration(
                "4POLAR requires a registration before opening files or folders."
            ):
                return
            selected = QFileDialog.getExistingDirectory(
                self, "Select a Folder of TIFF Stacks", str(self.initial_dir())
            )
            if not selected:
                return
            folder = Path(selected)
            tiffs = list_tiff_files(folder)
            if tiffs:
                self._open_tiff_batch(tiffs, f"Folder: {folder.name}", folder)
            else:
                prompt_action(
                    self,
                    "The selected folder does not contain .tif or .tiff files.",
                    ("OK",),
                    pixmap=self.icons.pixmap("download_folder", size=32),
                )

        elif mode == "Open figure":
            selected_files, _ = QFileDialog.getOpenFileNames(
                self,
                "Open Saved PyPOLAR Figure(s)",
                str(self.initial_dir()),
                "PyPOLAR figure (*.pyfig)",
            )
            for selected in selected_files:
                self._open_pyfig_file(Path(selected))

    # ------------------------------------------------------------------
    # Drag-and-drop handling
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_local_paths(mime_data: Any) -> List[Path]:
        if mime_data is None or not mime_data.hasUrls():
            return []
        return [
            Path(url.toLocalFile())
            for url in mime_data.urls()
            if url.isLocalFile() and url.toLocalFile()
        ]

    def _show_drop_overlay(self) -> None:
        margin = 10
        rect = self.tabs.rect().adjusted(margin, margin, -margin, -margin)
        self._drop_overlay.setGeometry(rect)
        self._drop_overlay.raise_()
        self._drop_overlay.show()

    def dragEnterEvent(self, event: Any) -> None:
        paths = self._extract_local_paths(event.mimeData())
        payload = classify_dropped_paths(paths)
        if payload.kind != "unsupported":
            event.acceptProposedAction()
            self._show_drop_overlay()
        else:
            event.ignore()

    def dragMoveEvent(self, event: Any) -> None:
        if self._extract_local_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: Any) -> None:
        self._drop_overlay.hide()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: Any) -> None:
        self._drop_overlay.hide()
        paths = self._extract_local_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.handle_dropped_paths(paths)
        else:
            event.ignore()

    def handle_dropped_paths(self, paths: List[Path]) -> None:
        """Open dropped TIFF file(s), folders, saved figures, ROI files, or registrations."""
        payload = classify_dropped_paths(paths)
        if (
            payload.kind in ("tiff_file", "tiff_folder", "tiff_files")
            and payload.source is not None
        ):
            if not self._require_4polar_registration(
                "4POLAR requires a registration before opening files or folders."
            ):
                return
            if payload.kind == "tiff_file":
                self._open_single_tiff(payload.source)
            elif payload.kind == "tiff_folder":
                self._open_tiff_batch(
                    payload.paths, f"Folder: {payload.source.name}", payload.source
                )
            else:
                self._open_tiff_batch(
                    payload.paths, "Dropped selection", payload.source
                )
        elif payload.kind == "empty_folder":
            prompt_action(
                self,
                "The dropped folder does not contain .tif or .tiff files.",
                ("OK",),
                pixmap=self.icons.pixmap("download_folder", size=32),
            )
        elif payload.kind == "pyfig" and payload.paths:
            for pyfig_path in payload.paths:
                self._open_pyfig_file(pyfig_path)
        elif payload.kind == "roi_file" and payload.source is not None:
            if not hasattr(self, "datastack"):
                prompt_action(
                    self,
                    "Load a TIFF stack first before dropping an ROI file.",
                    ("OK",),
                    pixmap=self.icons.pixmap("roi", color=ORANGE[0], size=32),
                )
                return
            try:
                loaded = load_rois_from_file(payload.source)
            except Exception as exc:
                logger.warning("Failed to load ROI file %s: %s", payload.source, exc)
                prompt_action(
                    self,
                    f"Could not read ROI file '{payload.source.name}':\n\n{exc}",
                    ("OK",),
                    title="Invalid ROI File",
                    pixmap=self.icons.pixmap("roi", color=ORANGE[0], size=32),
                )
                return
            self.push_roi_undo_state()
            self.roifile = payload.source
            self.roifolder = payload.source.parent
            self.maskfile = None
            self.maskfolder = None
            self._seg_mask = np.ones((self.datastack.height, self.datastack.width))
            self._highlighted_roi_indx = None
            self.datastack.rois = loaded
            self._set_analysis_option("ROI")
            self._sync_roi_manager_context()
            self._reset_ilow_to_zero()
            self.ontab_intensity(update=False)
            self.ontab_thrsh(update=False)
            self.tabs.setCurrentIndex(1)
            self._update_status_bar(
                f"Loaded {len(loaded)} ROI(s) from {payload.source.name}"
            )
        elif payload.kind == "mask_file" and payload.source is not None:
            if not hasattr(self, "datastack"):
                prompt_action(
                    self,
                    "Load a TIFF stack first before dropping a mask (.png) file.",
                    ("OK",),
                    title="No Stack Opened",
                    pixmap=self.icons.pixmap("mask", color=ORANGE[0], size=32),
                )
                return
            try:
                validated_mask = load_and_validate_mask_file(
                    payload.source,
                    (self.datastack.height, self.datastack.width),
                )
            except Exception as exc:
                prompt_action(
                    self,
                    f"Cannot apply '{payload.source.name}' as a mask for '{self.datastack.stem}':\n\n{exc}",
                    ("OK",),
                    title="Invalid Mask File",
                    pixmap=self.icons.pixmap("layers_clear", color=ORANGE[0], size=34),
                )
                return
            self.maskfile = payload.source
            self.maskfolder = payload.source.parent
            self.roifile = None
            self.roifolder = None
            self._highlighted_roi_indx = None
            self._seg_mask = validated_mask
            self.datastack.rois = []
            self._set_analysis_option("Mask")
            self._sync_roi_manager_context()
            self._reset_ilow_to_zero()
            self.ontab_intensity(update=False)
            self.ontab_thrsh(update=False)
            self.tabs.setCurrentIndex(1)
            self._update_status_bar(f"Loaded mask from {payload.source.name}")
        elif payload.kind == "pyreg" and payload.source is not None:
            try:
                self.registration = load_registration(payload.source)
            except Exception as exc:
                logger.warning("Failed to load registration %s: %s", payload.source, exc)
                self._show_registration_failure_dialog(
                    f"Could not load registration file '{payload.source.name}'.\n\n"
                    f"Reason(s):\n• {exc}",
                    title="Registration Load Failed",
                )
                return
            self.registration_path = str(payload.source)
            if hasattr(self, "stack_unsliced") and self.registration:
                self.polar_dropdown_callback(self.polar_combo.currentText())
            self._update_status_bar(
                f"Loaded 4POLAR registration from {payload.source.name}"
            )
        elif payload.kind == "parameters" and payload.source is not None:
            try:
                preset = load_preset(payload.source)
            except Exception as exc:
                prompt_action(
                    self,
                    f"Could not load parameters from '{payload.source.name}':\n{exc}",
                    ("OK",),
                    title="Load Parameters Failed",
                    pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
                )
                return
            self.apply_analysis_preset(preset)
            self._update_status_bar(
                f"Loaded analysis parameters '{preset.name}' from {payload.source.name}"
            )
        else:
            prompt_action(
                self,
                "Unsupported file type.\n"
                "Drop a .tif/.tiff stack, a folder of TIFFs, a .pyfig figure, "
                "an ROI file (.pyroi/.roi/.zip), a .png mask, a .pyreg registration, or a .json parameters file.",
                ("OK",),
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )

    def _on_option_activated(self, _index: int) -> None:
        option = self.option_combo.currentText()
        is_batch = self.open_mode == "Open folder" and len(self.filelist) > 1

        def _revert_option() -> None:
            self.option_combo.blockSignals(True)
            self.option_combo.setCurrentText(self._last_analysis_option)
            self.option_combo.blockSignals(False)

        if option.startswith("Mask"):
            if is_batch:
                choice = prompt_action(
                    self,
                    message=(
                        "Select mask source for batch analysis:\n\n"
                        "• Single Mask File: apply one .png mask to all stacks (any filename)\n"
                        "• Folder of Masks: match each stack to <stack_name>.png"
                    ),
                    button_labels=("Folder of Masks", "Single Mask File", "Cancel"),
                    title="Batch Mask Selection",
                    pixmap=self.icons.pixmap("mask", color=ORANGE[0], size=32),
                    primary_label="",
                    button_icons={
                        "Folder of Masks": self.icons.get("folder_open", size=18),
                        "Single Mask File": self.icons.get("mask", size=18),
                        "Cancel": self.icons.get("close", size=18),
                    },
                )
                if not choice or choice == "Cancel":
                    _revert_option()
                    return
                if choice == "Single Mask File":
                    selected, _ = QFileDialog.getOpenFileName(
                        self,
                        "Select a Mask File (.png)",
                        str(self.initial_dir()),
                        "PNG Mask (*.png)",
                    )
                    if not selected:
                        _revert_option()
                        return
                    self.maskfile = Path(selected)
                    self.maskfolder = None
                else:
                    selected = QFileDialog.getExistingDirectory(
                        self,
                        "Select Directory Containing Masks (.png)",
                        str(self.initial_dir()),
                    )
                    if not selected:
                        _revert_option()
                        return
                    self.maskfile = None
                    self.maskfolder = Path(selected)
            else:
                selected, _ = QFileDialog.getOpenFileName(
                    self,
                    "Select a Mask File (.png)",
                    str(self.initial_dir()),
                    "PNG Mask (*.png)",
                )
                if not selected:
                    _revert_option()
                    return
                self.maskfile = Path(selected)
                self.maskfolder = self.maskfile.parent
            self.roifile = None
            self.roifolder = None
            self._highlighted_roi_indx = None
            if hasattr(self, "datastack"):
                self.datastack.rois = []
        elif option.startswith("ROI"):
            if is_batch:
                choice = prompt_action(
                    self,
                    message=(
                        "Select ROI source for batch analysis:\n\n"
                        "• Single ROI File: apply one .pyroi / .roi / .zip file to all stacks (any filename)\n"
                        "• Folder of ROIs: match each stack to <stack_name>.pyroi / .roi / .zip"
                    ),
                    button_labels=("Folder of ROIs", "Single ROI File", "Cancel"),
                    title="Batch ROI Selection",
                    pixmap=self.icons.pixmap("roi", color=ORANGE[0], size=32),
                    primary_label="",
                    button_icons={
                        "Folder of ROIs": self.icons.get("folder_open", size=18),
                        "Single ROI File": self.icons.get("roi", size=18),
                        "Cancel": self.icons.get("close", size=18),
                    },
                )
                if not choice or choice == "Cancel":
                    _revert_option()
                    return
                if choice == "Single ROI File":
                    selected, _ = QFileDialog.getOpenFileName(
                        self,
                        "Select an ROI File (.pyroi, .roi, .zip)",
                        str(self.initial_dir()),
                        "ROI Files (*.pyroi *.roi *.zip)",
                    )
                    if not selected:
                        _revert_option()
                        return
                    self.roifile = Path(selected)
                    self.roifolder = None
                else:
                    selected = QFileDialog.getExistingDirectory(
                        self,
                        "Select Directory Containing ROIs (.pyroi, .roi, .zip)",
                        str(self.initial_dir()),
                    )
                    if not selected:
                        _revert_option()
                        return
                    self.roifile = None
                    self.roifolder = Path(selected)
            else:
                selected, _ = QFileDialog.getOpenFileName(
                    self,
                    "Select an ROI File (.pyroi, .roi, .zip)",
                    str(self.initial_dir()),
                    "ROI Files (*.pyroi *.roi *.zip)",
                )
                if not selected:
                    _revert_option()
                    return
                self.roifile = Path(selected)
                self.roifolder = self.roifile.parent
            self.maskfile = None
            self.maskfolder = None
            self._highlighted_roi_indx = None
            if hasattr(self, "datastack"):
                self._seg_mask = np.ones((self.datastack.height, self.datastack.width))
        elif option.startswith("Thresholding"):
            self.maskfile = None
            self.maskfolder = None
            self.roifile = None
            self.roifolder = None
            self._highlighted_roi_indx = None
            if hasattr(self, "datastack"):
                self.datastack.rois = []
                self._seg_mask = np.ones((self.datastack.height, self.datastack.width))

        self._last_analysis_option = option
        self._reset_ilow_to_zero()
        if hasattr(self, "datastack"):
            self.update_file_data()
        if option.startswith("Mask") or option.startswith("ROI"):
            self.tabs.setCurrentIndex(1)

    # ------------------------------------------------------------------
    # 4POLAR Registration
    # ------------------------------------------------------------------

    def _show_registration_failure_dialog(
        self, message: str, *, title: str = "Registration Failed"
    ) -> None:
        """Display a modal dialog explaining why 4POLAR registration failed."""
        self.registration = {}
        self._update_status_bar("4POLAR registration failed")
        prompt_action(
            self,
            message,
            ("OK",),
            title=title,
            pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=34),
        )

    def perform_registration(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select a Beads File",
            str(self.initial_dir()),
            "TIFF files (*.tif *.tiff)",
        )
        if not selected:
            return
        selected_path = Path(selected)
        try:
            beadstack = self.define_stack(selected_path)
        except Exception as exc:
            logger.warning("Failed to load beads file %s: %s", selected_path, exc)
            self._show_registration_failure_dialog(
                f"Could not open the selected beads file '{selected_path.name}'.\n\n"
                f"Reason(s):\n• {exc}\n\n"
                "Suggestions:\n• Verify that the selected file is a readable TIFF stack."
            )
            return

        self.beads_name = beadstack.stem
        self.filename_label.setText("")
        whitelight_path = find_whitelight_file(
            beadstack.folder, exclude=beadstack.file
        )
        if whitelight_path is None:
            self._show_registration_failure_dialog(
                "Registration could not start because no whitelight image was found.\n\n"
                "Reason(s):\n"
                f"• No .tif or .tiff file containing 'whitelight' (case-insensitive) "
                f"was found in '{beadstack.folder}'.\n\n"
                "Suggestions:\n"
                "• Place the whitelight TIFF image in the same folder as the beads file.\n"
                "• Include 'whitelight' anywhere in its filename (e.g. Whitelight.tif)."
            )
            return
        try:
            ims, radius, centers = extract_bead_quadrants(beadstack, whitelight_path)
        except Exception as exc:
            logger.warning(
                "4POLAR quadrant extraction failed (%s, %s): %s",
                beadstack.file,
                whitelight_path,
                exc,
            )
            self._show_registration_failure_dialog(format_registration_error(exc))
            return
        beadstack.radius = radius  # type: ignore[attr-defined]
        beadstack.centers = centers  # type: ignore[attr-defined]
        self._run_alignment(ims, beadstack)

    def _run_alignment(
        self,
        ims: List[np.ndarray],
        beadstack: Stack,
        *,
        refine: bool = False,
        precomputed: Optional[AlignmentResult] = None,
        summary_note: Optional[str] = None,
    ) -> None:
        disabled: Tuple[str, ...] = ()
        prev_metrics: Optional[Tuple[float, float]] = None
        overlay_images: Optional[List[np.ndarray]] = None
        manders_vals: Optional[List[float]] = None
        pearson_vals: Optional[List[float]] = None
        pending_registration: Optional[Dict[str, Any]] = None
        try:
            result = (
                precomputed
                if precomputed is not None
                else compute_quadrant_alignment(
                    ims,
                    beads_stem=beadstack.stem,
                    radius=beadstack.radius,  # type: ignore[attr-defined]
                    centers=beadstack.centers,  # type: ignore[attr-defined]
                    contrast_threshold=self.contrastThreshold,
                    sigma=self.sigma,
                    refine=refine,
                )
            )
            self.contrastThreshold = result.contrast_threshold
            self.sigma = result.sigma
            overlay_images = list(result.overlay_images)
            manders_vals = list(result.manders)
            pearson_vals = list(result.pearson)
            pending_registration = result.registration
            min_m = float(np.amin(result.manders))
            min_p = float(np.amin(result.pearson))
            prev_metrics = (min_m, min_p)
            base_msg = (
                f"Min Manders: {min_m:.3f}   |   Min Pearson: {min_p:.3f}   "
                f"(contrastThreshold = {self.contrastThreshold:.3f}, sigma = {self.sigma:.2f})"
            )
            message = (
                f"{summary_note}\n{base_msg}\nAre you satisfied with this registration?"
                if summary_note
                else f"{base_msg}\nAre you satisfied with this registration?"
            )
        except Exception as exc:
            logger.warning("4POLAR registration failed: %s", exc)
            message = format_registration_error(exc)
            disabled = ("Validate", "Save")

        if self._reg_quality_dialog is not None:
            self._reg_quality_dialog.blockSignals(True)
            self._reg_quality_dialog.close()
            self._reg_quality_dialog = None

        dlg = RegistrationQualityDialog(
            beads_stem=beadstack.stem,
            message=message,
            overlay_images=overlay_images,
            manders=manders_vals,
            pearson=pearson_vals,
            contrast_threshold=self.contrastThreshold,
            sigma=self.sigma,
            disabled_labels=disabled,
            primary_label="Optimize" if disabled else "Validate",
            icons=self.icons,
            parent=self,
        )
        self._reg_quality_dialog = dlg
        dlg.finished.connect(
            lambda _res, d=dlg, reg=pending_registration: self._handle_registration_quality_choice(
                d, ims, beadstack, prev_metrics, pending_registration=reg
            )
        )
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _handle_registration_quality_choice(
        self,
        dlg: RegistrationQualityDialog,
        ims: List[np.ndarray],
        beadstack: Stack,
        prev_metrics: Optional[Tuple[float, float]],
        *,
        pending_registration: Optional[Dict[str, Any]] = None,
    ) -> None:
        if self._reg_quality_dialog is dlg:
            self._reg_quality_dialog = None
        choice = dlg.selected_label
        dlg.deleteLater()
        if choice == "Validate":
            if pending_registration:
                self.registration = pending_registration
            if hasattr(self, "stack_unsliced") and self.registration:
                self.polar_dropdown_callback(self.polar_combo.currentText())
            self._update_status_bar("4POLAR registration validated.")
        elif choice == "Save":
            if pending_registration:
                self.registration = pending_registration
            try:
                save_registration(self.registration, beadstack.file)
                self.registration_path = str(beadstack.file.with_suffix(".pyreg"))
            except Exception as exc:
                logger.warning("Failed to save registration: %s", exc)
                prompt_action(
                    self,
                    f"Could not save registration file:\n\n{exc}",
                    ("OK",),
                    title="Save Registration Failed",
                    pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
                )
            if hasattr(self, "stack_unsliced") and self.registration:
                self.polar_dropdown_callback(self.polar_combo.currentText())
            self._update_status_bar("4POLAR registration saved.")
        elif choice == "Optimize":
            self._start_registration_optimization(ims, beadstack, prev_metrics)
        elif choice == "Change":
            self.registration = {}
            params_dlg = RegistrationParamsDialog(
                self.contrastThreshold,
                self.sigma,
                parent=self,
                icons=self.icons,
            )
            if params_dlg.exec():
                ct, sg, do_refine = params_dlg.values()
                self.contrastThreshold, self.sigma = ct, sg
                self._run_alignment(ims, beadstack, refine=do_refine)
            else:
                self.method_combo.setCurrentText("1PF")
        else:
            self.registration = {}
            self.method_combo.setCurrentText("1PF")

    @staticmethod
    def _worker_is_running(worker: Optional[Any]) -> bool:
        if worker is None:
            return False
        try:
            return bool(worker.isRunning())
        except RuntimeError:
            return False

    def _set_reg_opt_ui_busy(self, busy: bool) -> None:
        self.analysis_button.setEnabled(not busy)
        if hasattr(self, "mini_analysis_btn"):
            self.mini_analysis_btn.setEnabled(not busy)
        self.method_combo.setEnabled(not busy)
        if hasattr(self, "mini_method_btn"):
            self.mini_method_btn.setEnabled(not busy)
        if hasattr(self, "registration_btn"):
            is_4polar = self.method_combo.currentText().startswith("4POLAR")
            self.registration_btn.setEnabled((not busy) and is_4polar)

    def _start_registration_optimization(
        self,
        ims: List[np.ndarray],
        beadstack: Stack,
        prev_metrics: Optional[Tuple[float, float]],
    ) -> None:
        if self._worker_is_running(self._reg_worker):
            return
        self._reg_context = (ims, beadstack, prev_metrics)
        self._reg_worker = RegistrationOptimizeWorker(
            ims,
            beads_stem=beadstack.stem,
            radius=beadstack.radius,  # type: ignore[attr-defined]
            centers=beadstack.centers,  # type: ignore[attr-defined]
            refine_homographies=True,
            parent=self,
        )
        self._reg_worker.progress.connect(self._on_analysis_progress)
        self._reg_worker.finished_ok.connect(self._on_registration_optimized)
        self._reg_worker.failed.connect(self._on_registration_opt_failed)
        self._reg_worker.cancelled.connect(self._on_registration_opt_cancelled)
        self._reg_worker.finished.connect(self._reg_worker.deleteLater)

        self._set_reg_opt_ui_busy(True)
        self.batch_progress.setRange(0, 100)
        self.batch_progress.setValue(0)
        self.batch_progress.setVisible(True)
        self.cancel_batch_button.setEnabled(True)
        self.cancel_batch_button.setVisible(True)
        self._update_status_bar("Optimizing 4POLAR registration for Manders & Pearson...")
        self._reg_worker.start()

    def _on_registration_optimized(self, result: AlignmentResult) -> None:
        self._reg_worker = None
        self._set_reg_opt_ui_busy(False)
        self.batch_progress.setVisible(False)
        self.cancel_batch_button.setVisible(False)
        ims, beadstack, prev_metrics = self._reg_context
        new_m = float(np.amin(result.manders))
        new_p = float(np.amin(result.pearson))
        if prev_metrics is not None:
            note = (
                f"Optimization complete!\n"
                f"Manders: {prev_metrics[0]:.3f} \u2192 {new_m:.3f}   |   "
                f"Pearson: {prev_metrics[1]:.3f} \u2192 {new_p:.3f}"
            )
        else:
            note = "Optimization complete!"
        self._update_status_bar(
            f"4POLAR registration optimized (Manders={new_m:.3f}, Pearson={new_p:.3f})"
        )
        self._run_alignment(
            ims, beadstack, precomputed=result, summary_note=note
        )

    def _on_registration_opt_failed(self, error_msg: str) -> None:
        self._reg_worker = None
        self._set_reg_opt_ui_busy(False)
        self.batch_progress.setVisible(False)
        self.cancel_batch_button.setVisible(False)
        self._update_status_bar(f"4POLAR optimization failed: {error_msg}")
        ims, beadstack, _ = self._reg_context
        prompt_action(
            self,
            f"Automatic optimization failed:\n{error_msg}",
            ("OK",),
            title="Optimization Failed",
            pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
        )
        self._run_alignment(ims, beadstack)

    def _on_registration_opt_cancelled(self) -> None:
        self._reg_worker = None
        self._set_reg_opt_ui_busy(False)
        self.batch_progress.setVisible(False)
        self.cancel_batch_button.setVisible(False)
        self._update_status_bar("4POLAR registration optimization cancelled.")

    def load_registration_dialog(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select a Registration File (*.pyreg)",
            str(self.initial_dir()),
            "PYREG files (*.pyreg)",
        )
        if selected:
            try:
                self.registration = load_registration(Path(selected))
                self.registration_path = selected
                if hasattr(self, "stack_unsliced") and self.registration:
                    self.polar_dropdown_callback(self.polar_combo.currentText())
            except Exception as exc:
                logger.warning("Failed to load registration %s: %s", selected, exc)
                self._show_registration_failure_dialog(
                    f"Could not load registration file '{Path(selected).name}'.\n\n"
                    f"Reason(s):\n• {exc}",
                    title="Registration Load Failed",
                )

    def polar_dropdown_callback(self, order: str) -> None:
        self._refresh_status_hud()
        if hasattr(self, "stack_unsliced") and self.registration:
            try:
                self.stack = slice_4polar_stack(
                    self.stack_unsliced, self.registration, self.dict_polar[order]
                )
            except Exception as exc:
                logger.warning("Failed to slice 4POLAR stack: %s", exc)
                prompt_action(
                    self,
                    f"Could not apply 4POLAR registration to the current stack:\n\n{exc}",
                    ("OK",),
                    title="4POLAR Slicing Failed",
                    pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
                )
                return
            self.compute_intensity(self.stack)
            self.datastack = self.define_datastack(self.stack)
            self.crop_limits = None
            if self.crop_window is not None:
                self.crop_window.sync_to_image_size(reset_values=True)
            self._sync_roi_manager_context()
            if self.option_combo.currentText() == "Mask":
                self._seg_mask = self.get_mask(self.datastack)
            self.ontab_intensity(update=False)
            self.ontab_thrsh(update=False)

    # ------------------------------------------------------------------
    # Stack Loading, Controls & Tab Rendering
    # ------------------------------------------------------------------

    def define_stack(
        self, file: Path, default_dark: Optional[float] = None
    ) -> Stack:
        stack = load_tiff_stack(file, default_dark=default_dark)
        if default_dark is None:
            self.set_dark(stack)
        return stack

    def define_datastack(self, stack: Stack) -> DataStack:
        ds = DataStack(stack)
        ds.method = self.method_combo.currentText()
        return ds

    def open_file(self, file: Path, update_ilow: bool = True) -> None:
        if not self._require_4polar_registration(
            "4POLAR requires a registration before opening files or folders."
        ):
            return
        self._cancel_active_canvas_tools()
        try:
            loaded_stack = self.define_stack(file)
            if self.method_combo.currentText().startswith("4POLAR"):
                unsliced = copy.deepcopy(loaded_stack)
                sliced = slice_4polar_stack(
                    unsliced,
                    self.registration,
                    self.dict_polar[self.polar_combo.currentText()],
                )
                self.stack_unsliced = unsliced
                self.stack = sliced
            else:
                self.stack = loaded_stack
        except Exception as exc:
            logger.warning("Failed to open TIFF stack %s: %s", file, exc)
            prompt_action(
                self,
                f"Could not open '{file.name}':\n\n{exc}",
                ("OK",),
                title="Open File Failed",
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )
            return

        if self.stack.nangle >= 2:
            self.stack_slider.setRange(0, self.stack.nangle)
            self.stack_slider.setEnabled(True)
        else:
            self.stack_slider.setEnabled(False)

        self.filename_label.setText(self.stack.stem)
        self.tabs.setCurrentIndex(0)
        self.compute_intensity(self.stack)
        if update_ilow:
            self.ilow_input.setText(
                self.stack.display.format(np.amin(self.stack.intensity))
            )
            self.ilow_slider.blockSignals(True)
            self.ilow_slider.setValue(0)
            self.ilow_slider.blockSignals(False)

        self.datastack = self.define_datastack(self.stack)
        self._seg_mask = np.ones((self.datastack.height, self.datastack.width))
        self._clear_roi_history()
        self._highlighted_roi_indx = None
        self._cancel_direct_drag()
        self._clear_roi_hover_handle(redraw=False)
        self.crop_limits = None
        if self.crop_window is not None:
            self.crop_window.sync_to_image_size(reset_values=True)
        self._sync_roi_manager_context()
        if self._live_fit_inspector is not None:
            self._detach_live_inspector_hooks()
            self._live_fit_inspector.clear_display(
                "Run Analysis with Composite shown to inspect I(\u03B1) vs. fit for this stack"
            )
        self.ontab_intensity(update=False)
        self.ontab_thrsh(update=False)
        self._update_status_bar()

    def update_file_data(self) -> None:
        self._seg_mask = self.get_mask(self.datastack)
        if self.option_combo.currentText() == "ROI":
            roi_dir = self.roifolder if self.roifolder is not None else self.datastack.folder
            self.datastack.rois = self.get_rois(roi_dir, self.datastack)
        else:
            self.datastack.rois = []
        self._sync_roi_manager_context()
        self.ontab_intensity(update=False)
        self.ontab_thrsh(update=False)

    def get_mask(self, datastack: DataStack, display: bool = True) -> np.ndarray:
        mask = np.ones((datastack.height, datastack.width))
        if self.option_combo.currentText() == "Mask":
            loaded: Optional[np.ndarray] = None
            if self.maskfile is not None and self.maskfile.is_file():
                loaded = load_mask_from_file(self.maskfile)
            else:
                mask_dir = (
                    self.maskfolder if self.maskfolder is not None else datastack.folder
                )
                loaded = load_mask_file(mask_dir, datastack)
            if loaded is not None:
                if loaded.shape != (datastack.height, datastack.width):
                    if display:
                        prompt_action(
                            self,
                            f"Mask shape {loaded.shape} does not match stack size "
                            f"{(datastack.height, datastack.width)}.\nContinuing without mask...",
                            ("OK",),
                            pixmap=self.icons.pixmap("layers_clear", size=32),
                        )
                else:
                    mask = loaded
            elif display:
                prompt_action(
                    self,
                    f"The mask for '{datastack.stem}' could not be found.\n"
                    "Continuing without mask...",
                    ("OK",),
                    pixmap=self.icons.pixmap("layers_clear", size=32),
                )
            self._seg_mask = mask
        return mask

    def get_rois(
        self, roifolder: Path, datastack: DataStack, display: bool = True
    ) -> List[Dict[str, Any]]:
        try:
            if self.roifile is not None and self.roifile.is_file():
                return load_rois_from_file(self.roifile)
            loaded = load_rois_for_stack(roifolder, datastack.name)
        except Exception as exc:
            logger.warning("Failed to load ROIs for %s: %s", datastack.name, exc)
            if display:
                prompt_action(
                    self,
                    f"Could not read ROIs for '{datastack.stem}':\n\n{exc}\n"
                    "Continuing without ROIs...",
                    ("OK",),
                    title="Invalid ROI File",
                    pixmap=self.icons.pixmap("roi", color=ORANGE[0], size=32),
                )
            return []
        if loaded is not None:
            return loaded
        if display:
            prompt_action(
                self,
                f"ROIs for '{datastack.stem}' could not be found.\n"
                "Continuing without ROIs...",
                ("OK",),
                pixmap=self.icons.pixmap("roi", size=32),
            )
        return []

    def contrast_intensity_slider_callback(self, _value: int) -> None:
        self.ontab_intensity()

    def contrast_intensity_button_callback(self) -> None:
        self.contrast_intensity_slider.setValue(
            100 if self.contrast_intensity_slider.value() <= 50 else 50
        )

    def contrast_thrsh_slider_callback(self, _value: int) -> None:
        self.ontab_thrsh()

    def contrast_thrsh_button_callback(self) -> None:
        self.contrast_thrsh_slider.setValue(
            100 if self.contrast_thrsh_slider.value() <= 50 else 50
        )

    def change_colormap(self) -> None:
        self.thrsh_colormap = "gray" if self.thrsh_colormap == "hot" else "hot"
        self.ontab_thrsh()

    def _thrsh_roi_color(self) -> str:
        """Return ROI color on Thresholding/Mask (always white)."""
        return "white"

    def no_background(self, checked: bool) -> None:
        if not hasattr(self, "stack"):
            self.no_background_button.blockSignals(True)
            self.no_background_button.setChecked(False)
            self.no_background_button.blockSignals(False)
            return
        self.thrsh_fig.patch.set_facecolor(
            "#000000" if checked else get_palette(self.theme_mode).plot_bg
        )
        self.ontab_thrsh()

    def dark_switch_callback(self, checked: bool) -> None:
        if hasattr(self, "stack"):
            self.dark_input.setEnabled(checked)
            self.dark_input.setText(self.stack.display.format(self.calculated_dark))
            if not checked:
                self.intensity_callback()
        else:
            self.dark_input.setEnabled(checked)

    def offset_angle_switch_callback(self, checked: bool) -> None:
        self.offset_angle_spin.setEnabled(checked)

    def change_polarization_direction(self) -> None:
        self.polar_dir_value = (
            "clockwise"
            if self.polar_dir_value == "counterclockwise"
            else "counterclockwise"
        )
        label = (
            "Direction: Clockwise"
            if self.polar_dir_value == "clockwise"
            else "Direction: Counter-clockwise"
        )
        self.polarization_button.setText(label)
        self.polarization_button.setIcon(
            self.icons.get(
                self.polar_dir_value, size=18, pad_right=max(0, ICON_TEXT_GAP_PX - 2)
            )
        )
        self._refresh_status_hud()

    def stack_slider_callback(self, value: int) -> None:
        if self.method_combo.currentText().startswith("4POLAR"):
            labels = ("T", "0\u00B0", "45\u00B0", "90\u00B0", "135\u00B0")
            self.stack_slider_label.setText(labels[min(value, len(labels) - 1)])
        else:
            self.stack_slider_label.setText("T" if value == 0 else str(value))
        self.ontab_intensity()

    def _active_threshold_mask(self) -> Optional[np.ndarray]:
        if self.option_combo.currentText() == "Mask" and self._seg_mask is not None:
            return self._seg_mask
        return None

    def _reset_ilow_to_zero(self) -> None:
        """Reset both the Ilow numeric input and slider to 0."""
        self.ilow_input.setText("0")
        self.ilow_slider.blockSignals(True)
        self.ilow_slider.setValue(0)
        self.ilow_slider.blockSignals(False)

    def _current_ilow_float(self) -> float:
        try:
            return float(self.ilow_input.text())
        except ValueError:
            return (
                float(np.amin(self.datastack.intensity))
                if hasattr(self, "datastack")
                else 0.0
            )

    def _apply_ilow_value(
        self,
        ilow_val: float,
        *,
        update_slider: bool = True,
        update_input: bool = True,
    ) -> None:
        if not hasattr(self, "datastack"):
            return
        min_v = float(self.datastack.intensity.min())
        max_v = float(self.datastack.intensity.max())
        clamped = float(np.clip(ilow_val, min_v, max_v))
        if update_input:
            self.ilow_input.setText(self.stack.display.format(clamped))
        if update_slider:
            span = max_v - min_v
            frac = (clamped - min_v) / span if span > 0 else 0.0
            self.ilow_slider.blockSignals(True)
            self.ilow_slider.setValue(int(round(frac * 1000)))
            self.ilow_slider.blockSignals(False)
        if hasattr(self, "edge_contours"):
            self.compute_edges()
        self.ontab_thrsh()

    def ilow_slider_callback(self, value: int) -> None:
        if not hasattr(self, "datastack"):
            return
        frac = value / 1000.0
        ilow_val = (
            frac * float(np.ptp(self.datastack.intensity))
            + float(self.datastack.intensity.min())
        )
        self._apply_ilow_value(ilow_val, update_slider=False, update_input=True)

    def ilow2slider_callback(self) -> None:
        if not hasattr(self, "datastack"):
            return
        try:
            ilow_val = float(self.ilow_input.text())
        except ValueError:
            return
        self._apply_ilow_value(ilow_val, update_slider=True, update_input=False)

    def transparency_slider_callback(self, value: int) -> None:
        self.transparency_value_label.setText(f"{value}%")
        self.ontab_thrsh()

    def intensity_callback(self) -> None:
        self._refresh_status_hud()
        if not hasattr(self, "stack"):
            return
        try:
            dark_val = float(self.dark_input.text())
        except ValueError:
            dark_val = self.calculated_dark
        if (
            self.method_combo.currentText() == "1PF"
            and dark_val < MIN_1PF_DARK_VALUE
        ):
            self.dark_input.setText(self.stack.display.format(self.calculated_dark))
        self.compute_intensity(self.stack)
        if hasattr(self, "datastack"):
            self.datastack.intensity = self.stack.intensity
            frac = self.ilow_slider.value() / 1000.0
            ilow_val = (
                frac * float(np.ptp(self.datastack.intensity))
                + float(self.datastack.intensity.min())
            )
            self.ilow_input.setText(self.stack.display.format(ilow_val))
        self.ontab_intensity(update=False)
        self.ontab_thrsh(update=False)
        self._update_status_bar()

    def rotation_callback(self, *_args: Any) -> None:
        self.ontab_intensity(update=False)
        self.ontab_thrsh(update=False)

    def rotation1_callback(self, *_args: Any) -> None:
        if self._adding_roi:
            self._cancel_roi_drawing()
        self.reference_angle_spin.blockSignals(True)
        self.reference_angle_spin.setValue(0.0)
        self.reference_angle_spin.blockSignals(False)
        self.ontab_intensity(update=False)
        self.ontab_thrsh(update=False)

    def compute_intensity(self, stack: Stack) -> None:
        try:
            dark = float(self.dark_input.text())
        except ValueError:
            dark = 0.0
        stack.intensity = stack.get_intensity(
            dark=dark, bin_size=(self.bin_w_spin.value(), self.bin_h_spin.value())
        )

    def set_dark(self, stack: Stack) -> None:
        dark = stack.compute_dark()
        self.calculated_dark = dark
        self.calculated_dark_label.setText(
            f"Calculated dark value = {stack.display.format(dark)}"
        )
        if not self.dark_switch.isChecked():
            self.dark_input.setText(stack.display.format(dark))

    def _couple_workspace_canvases(self) -> None:
        """Synchronize zoom and pan between Intensity and Thresholding / Mask canvases."""
        if not (hasattr(self, "intensity_axis") and hasattr(self, "thrsh_axis")):
            return
        group_key = ("workspace_main",)
        self._workspace_zoom_links.register(group_key, self.intensity_axis)
        self._workspace_zoom_links.register(group_key, self.thrsh_axis)

    def _clear_patches(self, ax: plt.Axes, canvas: Any) -> None:
        if ax is self._roi_hover_ax:
            self._clear_roi_hover_handle(redraw=False)
        if ax.patches or ax.texts:
            for patch in list(ax.patches):
                patch.remove()
            for txt in list(ax.texts):
                txt.remove()
            canvas.draw_idle()

    def ontab_intensity(self, update: bool = True) -> None:
        if not (hasattr(self, "stack") or hasattr(self, "datastack")):
            return
        intensity = (
            self.stack.intensity
            if hasattr(self, "stack")
            else self.datastack.intensity
        )
        idx = self.stack_slider.value()
        if idx == 0:
            field = intensity
            vmin, vmax = float(np.amin(intensity)), float(np.amax(intensity))
        elif hasattr(self, "stack") and idx <= self.stack.nangle:
            field = self.stack.values[idx - 1]
            vmin, vmax = (
                float(np.amin(self.stack.values)),
                float(np.amax(self.stack.values)),
            )
        else:
            return

        contrast = max(0.01, self.contrast_intensity_slider.value() / 100.0)
        field_im = adjust(field, contrast, vmin, vmax)
        fig_rot = float(self.figure_rotation_spin.value())
        if fig_rot != 0:
            field_im = rotate(
                field_im, fig_rot, reshape=False, mode="constant", cval=vmin
            )

        height, width = field_im.shape[:2]
        same_shape = (
            hasattr(self, "intensity_im")
            and getattr(self.intensity_im.get_array(), "shape", None) == field_im.shape
        )
        if update and same_shape:
            self.intensity_im.set_data(field_im)
            self.intensity_axis.set_autoscale_on(False)
        else:
            self._workspace_zoom_links.set_enabled(False)
            try:
                self.intensity_axis.clear()
                self.intensity_axis.set_axis_off()
                self.intensity_im = self.intensity_axis.imshow(
                    field_im, cmap="gray", interpolation="nearest"
                )
                fit_axes_to_image(self.intensity_axis, width, height)
                self.intensity_canvas_widget.toolbar.update()
                self.intensity_canvas_widget.toolbar.push_current()
            finally:
                self._workspace_zoom_links.set_enabled(True)
                self._couple_workspace_canvases()
        self.intensity_im.set_clim(vmin, vmax)
        canvas = self.intensity_canvas_widget.canvas
        self._clear_patches(self.intensity_axis, canvas)
        if hasattr(self, "datastack"):
            add_roi_patches(
                self.datastack,
                self.intensity_axis,
                canvas,
                rotation_deg=fig_rot,
                highlighted_roi_indx=self._highlighted_roi_indx,
            )
        self._update_intensity_tab_scale_bar(redraw=False)
        canvas.draw_idle()

    def ontab_thrsh(self, update: bool = True) -> None:
        if not hasattr(self, "stack"):
            return
        field = self.stack.intensity.copy()
        if (
            self.option_combo.currentText() == "Mask"
            and self._seg_mask is not None
            and self._seg_mask.shape == field.shape
        ):
            field *= self._seg_mask
        vmin = float(np.amin(self.stack.intensity))
        vmax = float(np.amax(self.stack.intensity))
        contrast = max(0.01, self.contrast_thrsh_slider.value() / 100.0)
        field_im = adjust(self.stack.intensity, contrast, vmin, vmax)

        alphadata = np.ones(field.shape)
        try:
            thrsh = float(self.ilow_input.text())
        except ValueError:
            thrsh = vmin
        alpha_bg = max(0.001, self.transparency_slider.value() / 100.0)
        alphadata[field <= thrsh] *= alpha_bg

        fig_rot = float(self.figure_rotation_spin.value())
        if fig_rot != 0:
            field_im = rotate(
                field_im, fig_rot, reshape=False, mode="constant", cval=vmin
            )
            alphadata = np.clip(
                rotate(
                    alphadata,
                    fig_rot,
                    reshape=False,
                    order=0,
                    mode="constant",
                    cval=alpha_bg,
                ),
                0.0,
                1.0,
            )

        height, width = field_im.shape[:2]
        same_shape = (
            hasattr(self, "thrsh_im")
            and getattr(self.thrsh_im.get_array(), "shape", None) == field_im.shape
        )
        if update and same_shape:
            plt.setp(self.thrsh_im, alpha=alphadata, cmap=self.thrsh_colormap)
            self.thrsh_im.set_data(field_im)
            self.thrsh_axis.set_autoscale_on(False)
        else:
            self._workspace_zoom_links.set_enabled(False)
            try:
                self.thrsh_axis.clear()
                if hasattr(self, "plot_edges"):
                    delattr(self, "plot_edges")
                self.thrsh_axis.set_axis_off()
                self.thrsh_im = self.thrsh_axis.imshow(
                    field_im,
                    cmap=self.thrsh_colormap,
                    alpha=alphadata,
                    interpolation="nearest",
                )
                fit_axes_to_image(self.thrsh_axis, width, height)
                self.thrsh_canvas_widget.toolbar.update()
                self.thrsh_canvas_widget.toolbar.push_current()
            finally:
                self._workspace_zoom_links.set_enabled(True)
                self._couple_workspace_canvases()
        self.thrsh_im.set_clim(vmin, vmax)

        canvas = self.thrsh_canvas_widget.canvas
        self._clear_patches(self.thrsh_axis, canvas)
        if hasattr(self, "plot_edges"):
            for edge in self.plot_edges:
                if edge:
                    try:
                        edge.pop(0).remove()
                    except (ValueError, NotImplementedError):
                        pass
            delattr(self, "plot_edges")
        if hasattr(self, "datastack"):
            add_roi_patches(
                self.datastack,
                self.thrsh_axis,
                canvas,
                rotation_deg=fig_rot,
                apply_rotation=True,
                highlighted_roi_indx=self._highlighted_roi_indx,
                color=self._thrsh_roi_color(),
            )
        if hasattr(self, "edge_contours"):
            center = np.array([width / 2.0, height / 2.0])
            self.plot_edges = []
            for contour in self.edge_contours:
                pts = (
                    rotate_points(contour, fig_rot, center)
                    if fig_rot != 0
                    else contour
                )
                self.plot_edges.append(
                    self.thrsh_axis.plot(
                        pts[:, 0], pts[:, 1], "-", color=BLUE[0], lw=1
                    )
                )
        canvas.draw_idle()

    # ------------------------------------------------------------------
    # Interactive Canvas Tools (Add ROI, Angle Ruler, Crosshair)
    # ------------------------------------------------------------------

    def _disconnect_canvas_cids(self, canvas: Any) -> None:
        for attr in ("_cid1", "_cid2", "_cid3", "_cid_key", "_cid_scroll"):
            cid = getattr(self, attr, None)
            if cid is not None:
                canvas.mpl_disconnect(cid)
                setattr(self, attr, None)

    def _clear_roi_drawing_artists(self, canvas: Any) -> None:
        if hasattr(self, "_hroi"):
            while self._hroi.lines:
                self._hroi.lines.pop().remove()
        if self._roi_preview_line is not None:
            self._roi_preview_line.remove()
            self._roi_preview_line = None
        canvas.draw_idle()

    def _cancel_roi_drawing(self) -> None:
        if not self._adding_roi:
            return
        canvas = self.thrsh_canvas_widget.canvas
        self._adding_roi = False
        self._roi_draw_angle = 0.0
        self._roi_last_cursor = None
        self._disconnect_canvas_cids(canvas)
        self._clear_roi_drawing_artists(canvas)
        self.add_roi_button.setChecked(False)
        self._update_status_bar()

    def _populate_roi_shape_submenu(
        self, parent_menu: QMenu, *, persist: bool = True
    ) -> QMenu:
        """Add an exclusive ``ROI Shape`` submenu synced across sidebar and menubar."""
        shape_menu = parent_menu.addMenu("ROI Shape")
        group = QActionGroup(shape_menu)
        group.setExclusive(True)
        for shape in ("Polygon / Freeform", "Rectangle", "Ellipse"):
            act = shape_menu.addAction(shape)
            act.setCheckable(True)
            act.setChecked(shape == self.roi_shape)
            act.triggered.connect(
                lambda _checked=False, s=shape: self.set_roi_shape(s)
            )
            group.addAction(act)
            if persist:
                self._roi_shape_actions.setdefault(shape, []).append(act)
        return shape_menu

    def _update_add_roi_tooltip(self) -> None:
        if not hasattr(self, "add_roi_button"):
            return
        tip = (
            "Draw a region of interest on Thresholding / Mask tab:\n"
            "\u2022 If thresholding, always threshold before adding an ROI\n"
            "\u2022 Polygon: left-click vertices, Backspace to undo, double-click to finish\n"
            "\u2022 Freeform: right-drag contour\n"
            "\u2022 Rectangle / Ellipse: left-drag to draw; scroll wheel or [ / ] to rotate while drawing\n"
            "\u2022 Tip: Hover an ROI center to move it, or its top-right corner to rotate it\n"
            "\u2022 Esc: cancel"
        )
        self.add_roi_button.setToolTip(tip)
        if hasattr(self, "mini_add_roi_btn"):
            self.mini_add_roi_btn.setToolTip(tip)

    def set_roi_shape(self, shape: str) -> None:
        """Select active ROI drawing shape and synchronize all shape menus."""
        if shape not in ("Polygon / Freeform", "Rectangle", "Ellipse"):
            shape = "Polygon / Freeform"
        self.roi_shape = shape
        for s_name, actions in self._roi_shape_actions.items():
            for act in actions:
                act.blockSignals(True)
                act.setChecked(s_name == shape)
                act.blockSignals(False)
        self._update_add_roi_tooltip()
        self._on_roi_shape_changed(shape)

    def _on_roi_shape_changed(self, _shape: str) -> None:
        if self._adding_roi:
            canvas = self.thrsh_canvas_widget.canvas
            self._roi_draw_angle = 0.0
            self._clear_roi_drawing_artists(canvas)
            self._hroi = ROI()
            self._update_roi_drawing_status()

    def _update_roi_drawing_status(self) -> None:
        shape = self.roi_shape
        if shape == "Polygon / Freeform":
            n_pts = len(self._hroi.x) if hasattr(self, "_hroi") else 0
            self._update_status_bar(
                f"Drawing Polygon ({n_pts} vertex/vertices) — "
                "Left-click to add, Backspace to undo, Double-click to finish, Esc to cancel",
                timeout_ms=0,
            )
        else:
            self._update_status_bar(
                f"Drawing {shape} ROI (angle: {self._roi_draw_angle:.0f}\u00B0) — "
                "Left-drag to size, scroll wheel or [ / ] to rotate, release to confirm, Esc to cancel",
                timeout_ms=0,
            )

    def _redraw_shape_preview(self) -> None:
        shape = self.roi_shape
        if (
            shape not in ("Rectangle", "Ellipse")
            or not hasattr(self, "_hroi")
            or not self._hroi.start_point
            or self._roi_last_cursor is None
            or self._roi_preview_line is None
        ):
            return
        x, y = self._roi_last_cursor
        verts = (
            make_rectangle_vertices(
                self._hroi.start_point, (x, y), angle_deg=self._roi_draw_angle
            )
            if shape == "Rectangle"
            else make_ellipse_vertices(
                self._hroi.start_point, (x, y), angle_deg=self._roi_draw_angle
            )
        )
        closed_x = np.append(verts[0], verts[0, 0])
        closed_y = np.append(verts[1], verts[1, 0])
        self._roi_preview_line.set_data(closed_x, closed_y)
        self._update_roi_drawing_status()
        self.thrsh_canvas_widget.canvas.draw_idle()

    def _nudge_draw_angle(self, delta_deg: float) -> None:
        shape = self.roi_shape
        if not self._adding_roi or shape not in ("Rectangle", "Ellipse"):
            return
        self._roi_draw_angle = (self._roi_draw_angle + delta_deg) % 360.0
        self._redraw_shape_preview()

    def _cancel_crosshair(self) -> None:
        canvas = self._crosshair_canvas
        lines = list(self._crosshair_lines)
        self._crosshair_canvas = None
        self._crosshair_lines = []
        if canvas is not None:
            try:
                self._disconnect_canvas_cids(canvas)
            except Exception:
                pass
        for line in lines:
            try:
                line.remove()
            except (ValueError, NotImplementedError, RuntimeError):
                pass
        if canvas is not None:
            try:
                canvas.draw_idle()
            except Exception:
                pass

    def _cancel_active_canvas_tools(self) -> None:
        self._cancel_direct_drag()
        self._clear_roi_hover_handle(redraw=False)
        if self._adding_roi:
            self._cancel_roi_drawing()
        if self._computing_angle:
            self._deactivate_angle_tool()
        if self._crosshair_canvas is not None or self._crosshair_lines:
            self._cancel_crosshair()

    def add_roi_callback(self) -> None:
        if not hasattr(self, "stack"):
            self.add_roi_button.setChecked(False)
            return
        self._cancel_direct_drag()
        self._clear_roi_hover_handle(redraw=True)
        if self._adding_roi:
            self._cancel_roi_drawing()
            return
        if self._computing_angle:
            self._deactivate_angle_tool()
        if self._crosshair_canvas is not None or self._crosshair_lines:
            self._cancel_crosshair()

        canvas = self.thrsh_canvas_widget.canvas
        self._adding_roi = True
        self._roi_draw_angle = 0.0
        self._roi_last_cursor = None
        self.add_roi_button.setChecked(True)
        self.thrsh_canvas_widget.toolbar.reset_mode()
        self.tabs.setCurrentIndex(1)
        self._hroi = ROI()
        self._cid1 = canvas.mpl_connect(
            "motion_notify_event",
            lambda event: self._add_roi_motion(event, self._hroi),
        )
        self._cid2 = canvas.mpl_connect(
            "button_press_event",
            lambda event: self._add_roi_press(event, self._hroi),
        )
        self._cid3 = canvas.mpl_connect(
            "button_release_event",
            lambda event: self._add_roi_release(event, self._hroi),
        )
        self._cid_key = canvas.mpl_connect(
            "key_press_event", self._on_roi_canvas_key_press
        )
        self._cid_scroll = canvas.mpl_connect(
            "scroll_event", self._on_roi_draw_scroll
        )
        self._update_roi_drawing_status()

    def _on_roi_draw_scroll(self, event: Any) -> None:
        if not self._adding_roi or event.inaxes != self.thrsh_axis:
            return
        step = 1.0 if (event.key and "shift" in event.key.lower()) else 5.0
        direction = 1.0 if getattr(event, "step", 1) > 0 else -1.0
        self._nudge_draw_angle(direction * step)

    def _on_roi_canvas_key_press(self, event: Any) -> None:
        if not self._adding_roi:
            return
        key = (event.key or "").lower()
        if key in ("backspace", "delete"):
            self._undo_last_roi_vertex()
        elif key == "escape":
            self._cancel_roi_drawing()
        elif key in ("[", "q", "shift+[", "shift+q"):
            self._nudge_draw_angle(1.0 if "shift" in key else 5.0)
        elif key in ("]", "e", "shift+]", "shift+e"):
            self._nudge_draw_angle(-1.0 if "shift" in key else -5.0)

    def _undo_last_roi_vertex(self) -> None:
        if (
            not self._adding_roi
            or self.roi_shape != "Polygon / Freeform"
            or not hasattr(self, "_hroi")
            or not self._hroi.x
        ):
            return
        roi = self._hroi
        canvas = self.thrsh_canvas_widget.canvas
        roi.x.pop()
        roi.y.pop()
        if roi.lines:
            roi.lines.pop().remove()

        if roi.x:
            roi.previous_point = [roi.x[-1], roi.y[-1]]
            if self._roi_preview_line is not None:
                cx, cy = self._roi_last_cursor or (roi.x[-1], roi.y[-1])
                self._roi_preview_line.set_data([roi.x[-1], cx], [roi.y[-1], cy])
        else:
            roi.start_point = []
            roi.previous_point = []
            if self._roi_preview_line is not None:
                self._roi_preview_line.remove()
                self._roi_preview_line = None
        self._update_roi_drawing_status()
        canvas.draw_idle()

    def _finalize_roi(
        self,
        vertices: np.ndarray,
        label_pos: Tuple[float, float],
        *,
        shape: str = "Polygon",
        angle: float = 0.0,
    ) -> None:
        canvas = self.thrsh_canvas_widget.canvas
        self._disconnect_canvas_cids(canvas)
        self._adding_roi = False
        self._roi_last_cursor = None
        self.add_roi_button.setChecked(False)

        choice = prompt_action(
            self,
            message="Add this region of interest?",
            button_labels=("Yes", "No"),
            title="Add ROI",
            pixmap=self.icons.pixmap("roi", color=ORANGE[0], size=32),
            primary_label="",
            button_icons={
                "Yes": self.icons.get("check_circle", size=18),
                "No": self.icons.get("close", size=18),
            },
        )
        self._clear_roi_drawing_artists(canvas)
        if choice == "Yes":
            self.push_roi_undo_state()
            fig_rot = self._canvas_fig_rotation(self.thrsh_axis)
            stored_vertices = np.asarray(vertices, dtype=float)
            stored_label = (float(label_pos[0]), float(label_pos[1]))
            stored_angle = float(angle)
            if fig_rot != 0.0 and hasattr(self, "datastack"):
                center = (self.datastack.width / 2.0, self.datastack.height / 2.0)
                stored_vertices = rotate_points(
                    stored_vertices.T, -fig_rot, center
                ).T
                lbl_pt = rotate_points(
                    np.asarray(stored_label, dtype=float), -fig_rot, center
                )
                stored_label = (float(lbl_pt[0]), float(lbl_pt[1]))
                stored_angle = (stored_angle - fig_rot) % 360.0
            indx = (
                self.datastack.rois[-1]["indx"] + 1
                if self.datastack.rois
                else 1
            )
            new_roi = {
                "indx": indx,
                "label": stored_label,
                "vertices": stored_vertices,
                "shape": shape,
                "angle": stored_angle,
                "ILow": self.ilow_input.text(),
                "label 1": "",
                "label 2": "",
                "label 3": "",
                "select": True,
            }
            self.datastack.rois.append(new_roi)
            self.ontab_intensity()
            self.ontab_thrsh()
            if self.roi_manager is not None:
                self.roi_manager.append_roi(new_roi)
        self._update_status_bar()

    def _add_roi_motion(self, event: MouseEvent, roi: ROI) -> None:
        self.thrsh_canvas_widget.toolbar.reset_mode()
        if event.inaxes != self.thrsh_axis:
            return
        x, y = float(event.xdata), float(event.ydata)
        self._roi_last_cursor = (x, y)
        canvas = self.thrsh_canvas_widget.canvas
        shape = self.roi_shape

        if shape in ("Rectangle", "Ellipse"):
            if not roi.start_point or self._roi_preview_line is None:
                return
            self._redraw_shape_preview()
            return

        # Polygon / Freeform mode
        if not roi.x:
            return
        if event.button in (None, 1) and self._roi_preview_line is not None:
            self._roi_preview_line.set_data(
                [roi.previous_point[0], x], [roi.previous_point[1], y]
            )
            canvas.draw_idle()
        elif event.button == 3:
            line = plt.Line2D(
                [roi.previous_point[0], x],
                [roi.previous_point[1], y],
                color=self._thrsh_roi_color(),
            )
            roi.lines.append(line)
            roi.previous_point = [x, y]
            roi.x.append(x)
            roi.y.append(y)
            self.thrsh_axis.add_line(line)
            if self._roi_preview_line is not None:
                self._roi_preview_line.set_data([x, x], [y, y])
            canvas.draw_idle()

    def _add_roi_press(self, event: MouseEvent, roi: ROI) -> None:
        if event.inaxes != self.thrsh_axis:
            return
        x, y = float(event.xdata), float(event.ydata)
        canvas = self.thrsh_canvas_widget.canvas
        shape = self.roi_shape
        roi_color = self._thrsh_roi_color()

        if shape in ("Rectangle", "Ellipse"):
            if event.button != 1:
                return
            self._roi_draw_angle = 0.0
            roi.start_point = [x, y]
            self._roi_last_cursor = (x, y)
            if self._roi_preview_line is not None:
                self._roi_preview_line.remove()
            self._roi_preview_line = plt.Line2D(
                [x, x], [y, y], lw=1.8, color=roi_color, linestyle="-"
            )
            self.thrsh_axis.add_line(self._roi_preview_line)
            self._update_roi_drawing_status()
            canvas.draw_idle()
            return

        # Polygon / Freeform mode
        if event.button not in (1, 3):
            return
        if not event.dblclick:
            if not roi.x:
                marker = plt.Line2D([x], [y], marker="o", color=roi_color)
                roi.lines = [marker]
                roi.start_point = [x, y]
                roi.previous_point = [x, y]
                roi.x, roi.y = [x], [y]
                self.thrsh_axis.add_line(marker)
                self._roi_preview_line = plt.Line2D(
                    [x, x], [y, y], color=ORANGE[0], linestyle="--", lw=1.5
                )
                self.thrsh_axis.add_line(self._roi_preview_line)
            else:
                seg = plt.Line2D(
                    [roi.previous_point[0], x],
                    [roi.previous_point[1], y],
                    marker="o",
                    color=roi_color,
                )
                roi.lines.append(seg)
                roi.previous_point = [x, y]
                roi.x.append(x)
                roi.y.append(y)
                self.thrsh_axis.add_line(seg)
                if self._roi_preview_line is not None:
                    self._roi_preview_line.set_data([x, x], [y, y])
            self._update_roi_drawing_status()
            canvas.draw_idle()
        elif len(roi.x) >= 3:
            if self._roi_preview_line is not None:
                self._roi_preview_line.remove()
                self._roi_preview_line = None
            closing = plt.Line2D(
                [roi.previous_point[0], roi.start_point[0]],
                [roi.previous_point[1], roi.start_point[1]],
                marker="o",
                color=roi_color,
            )
            roi.lines.append(closing)
            self.thrsh_axis.add_line(closing)
            canvas.draw()
            vertices = np.asarray([roi.x, roi.y], dtype=float)
            self._finalize_roi(vertices, (roi.x[0], roi.y[0]), shape="Polygon")

    def _add_roi_release(self, event: MouseEvent, roi: ROI) -> None:
        shape = self.roi_shape
        if (
            shape not in ("Rectangle", "Ellipse")
            or event.button != 1
            or not roi.start_point
            or event.inaxes != self.thrsh_axis
        ):
            return
        x, y = float(event.xdata), float(event.ydata)
        dx = abs(x - roi.start_point[0])
        dy = abs(y - roi.start_point[1])
        if dx < 2.0 or dy < 2.0:
            roi.start_point = []
            if self._roi_preview_line is not None:
                self._roi_preview_line.remove()
                self._roi_preview_line = None
            self.thrsh_canvas_widget.canvas.draw_idle()
            return

        draw_angle = self._roi_draw_angle
        if shape == "Rectangle":
            verts = make_rectangle_vertices(
                roi.start_point, (x, y), angle_deg=draw_angle
            )
            label_pos = (float(verts[0, 0]), float(verts[1, 0]))
        else:
            verts = make_ellipse_vertices(
                roi.start_point, (x, y), angle_deg=draw_angle
            )
            label_pos = (
                0.5 * (roi.start_point[0] + x),
                0.5 * (roi.start_point[1] + y),
            )
        self._roi_draw_angle = 0.0
        self.thrsh_canvas_widget.canvas.draw()
        self._finalize_roi(verts, label_pos, shape=shape, angle=draw_angle)

    # ------------------------------------------------------------------
    # ROI Undo / Redo History
    # ------------------------------------------------------------------

    def _snapshot_rois(self) -> List[Dict[str, Any]]:
        """Deep-copy the current stack's ROI list for undo/redo snapshots."""
        if not hasattr(self, "datastack"):
            return []
        snaps: List[Dict[str, Any]] = []
        for roi in self.datastack.rois:
            entry = dict(roi)
            if "vertices" in entry and entry["vertices"] is not None:
                entry["vertices"] = np.asarray(entry["vertices"], dtype=float).copy()
            if "label" in entry and entry["label"] is not None:
                entry["label"] = tuple(float(v) for v in entry["label"])
            snaps.append(entry)
        return snaps

    def _update_roi_history_actions(self) -> None:
        if hasattr(self, "_act_undo_roi"):
            self._act_undo_roi.setEnabled(bool(self._roi_undo_stack))
        if hasattr(self, "_act_redo_roi"):
            self._act_redo_roi.setEnabled(bool(self._roi_redo_stack))

    def _clear_roi_history(self) -> None:
        self._roi_undo_stack.clear()
        self._roi_redo_stack.clear()
        self._update_roi_history_actions()

    def push_roi_undo_state(
        self, snapshot: Optional[List[Dict[str, Any]]] = None
    ) -> None:
        """Record an ROI snapshot on the undo stack and clear the redo stack."""
        if not hasattr(self, "datastack"):
            return
        snap = self._snapshot_rois() if snapshot is None else snapshot
        self._roi_undo_stack.append(snap)
        if len(self._roi_undo_stack) > self._roi_history_limit:
            del self._roi_undo_stack[0]
        self._roi_redo_stack.clear()
        self._update_roi_history_actions()

    def undo_roi_action(self) -> bool:
        """Restore the previous ROI snapshot (``Cmd+Z`` / ``Ctrl+Z``)."""
        if self._focus_is_editable_input():
            focused = QApplication.focusWidget()
            if focused is not None and hasattr(focused, "undo"):
                focused.undo()
            return False
        if not hasattr(self, "datastack") or not self._roi_undo_stack:
            return False
        self._cancel_direct_drag()
        self._clear_roi_hover_handle(redraw=False)
        self._roi_redo_stack.append(self._snapshot_rois())
        prev_rois = self._roi_undo_stack.pop()
        self.datastack.rois[:] = prev_rois
        if self._highlighted_roi_indx is not None and not any(
            r.get("indx") == self._highlighted_roi_indx for r in self.datastack.rois
        ):
            self._highlighted_roi_indx = None
        self._refresh_after_roi_option(sync_table=True)
        self._update_roi_history_actions()
        self._update_status_bar(
            f"Undid ROI change ({len(self.datastack.rois)} ROI(s))"
        )
        return True

    def redo_roi_action(self) -> bool:
        """Re-apply an undone ROI snapshot (``Cmd+Shift+Z`` / ``Ctrl+Shift+Z``)."""
        if self._focus_is_editable_input():
            focused = QApplication.focusWidget()
            if focused is not None and hasattr(focused, "redo"):
                focused.redo()
            return False
        if not hasattr(self, "datastack") or not self._roi_redo_stack:
            return False
        self._cancel_direct_drag()
        self._clear_roi_hover_handle(redraw=False)
        self._roi_undo_stack.append(self._snapshot_rois())
        next_rois = self._roi_redo_stack.pop()
        self.datastack.rois[:] = next_rois
        if self._highlighted_roi_indx is not None and not any(
            r.get("indx") == self._highlighted_roi_indx for r in self.datastack.rois
        ):
            self._highlighted_roi_indx = None
        self._refresh_after_roi_option(sync_table=True)
        self._update_roi_history_actions()
        self._update_status_bar(
            f"Redid ROI change ({len(self.datastack.rois)} ROI(s))"
        )
        return True

    # ------------------------------------------------------------------
    # ImageJ-style ROI Options & Interactive Move / Rotate
    # ------------------------------------------------------------------

    def _target_rois_for_options(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        if isinstance(specific_roi, dict):
            return [specific_roi]
        if not hasattr(self, "datastack") or not self.datastack.rois:
            return []
        selected = [r for r in self.datastack.rois if r.get("select", True)]
        return selected if selected else list(self.datastack.rois)

    def _refresh_after_roi_option(self, *, sync_table: bool = False) -> None:
        self.ontab_intensity()
        self.ontab_thrsh()
        if sync_table and self.roi_manager is not None and hasattr(self, "datastack"):
            self.roi_manager.set_rois(self.datastack.rois)

    def roi_specify_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        if not hasattr(self, "datastack"):
            return
        if self.tabs.currentIndex() not in (0, 1):
            self.tabs.setCurrentIndex(1)

        target_roi = specific_roi if isinstance(specific_roi, dict) else None
        if target_roi is not None:
            snap = self._snapshot_rois()
            dlg = SpecifyROIDialog(
                self.datastack.width,
                self.datastack.height,
                default_shape=self.roi_shape,
                target_roi=target_roi,
                on_preview=lambda _geom: self._refresh_after_roi_option(),
                parent=self,
            )
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.push_roi_undo_state(snap)
                self._refresh_after_roi_option(sync_table=True)
                self._update_status_bar(
                    f"Updated ROI #{target_roi['indx']} via Specify"
                )
            return

        indx = (
            self.datastack.rois[-1]["indx"] + 1
            if self.datastack.rois
            else 1
        )
        preview_roi: Dict[str, Any] = {
            "indx": indx,
            "label": (0.0, 0.0),
            "vertices": np.zeros((2, 4), dtype=float),
            "shape": "Rectangle",
            "angle": 0.0,
            "ILow": self.ilow_input.text(),
            "label 1": "",
            "label 2": "",
            "label 3": "",
            "select": True,
        }

        def _on_preview(
            geom: Optional[Tuple[np.ndarray, Tuple[float, float], float, str]]
        ) -> None:
            if geom is None:
                if preview_roi in self.datastack.rois:
                    self.datastack.rois.remove(preview_roi)
            else:
                verts, label_pos, angle, shape = geom
                preview_roi["vertices"] = verts
                preview_roi["label"] = label_pos
                preview_roi["angle"] = angle
                preview_roi["shape"] = shape
                if preview_roi not in self.datastack.rois:
                    self.datastack.rois.append(preview_roi)
            self._refresh_after_roi_option()

        dlg = SpecifyROIDialog(
            self.datastack.width,
            self.datastack.height,
            default_shape=self.roi_shape,
            on_preview=_on_preview,
            parent=self,
        )
        res = dlg.exec()
        if preview_roi in self.datastack.rois:
            self.datastack.rois.remove(preview_roi)
        if res != QDialog.DialogCode.Accepted:
            self._refresh_after_roi_option()
            return
        self.push_roi_undo_state()
        verts, label_pos, angle = dlg.build_roi_geometry()
        new_roi = {
            "indx": indx,
            "label": label_pos,
            "vertices": verts,
            "shape": "Ellipse" if dlg.oval_check.isChecked() else "Rectangle",
            "angle": angle,
            "ILow": self.ilow_input.text(),
            "label 1": "",
            "label 2": "",
            "label 3": "",
            "select": True,
        }
        self.datastack.rois.append(new_roi)
        self.tabs.setCurrentIndex(1)
        self._refresh_after_roi_option(sync_table=True)
        self._update_status_bar(f"Created ROI #{indx} via Specify")

    def roi_rotate_dialog_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        if self.tabs.currentIndex() not in (0, 1):
            self.tabs.setCurrentIndex(1)
        snap = self._snapshot_rois()
        dlg = RotateROIDialog(
            targets,
            image_size=(self.datastack.width, self.datastack.height),
            on_preview=self._refresh_after_roi_option,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.push_roi_undo_state(snap)
            self._update_status_bar(
                f"Rotated {len(targets)} ROI(s) by {dlg.angle_spin.value():+.1f}\u00B0"
            )

    def roi_translate_dialog_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        if self.tabs.currentIndex() not in (0, 1):
            self.tabs.setCurrentIndex(1)
        snap = self._snapshot_rois()
        dlg = TranslateROIDialog(
            targets, on_preview=self._refresh_after_roi_option, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.push_roi_undo_state(snap)
            self._update_status_bar(
                f"Translated {len(targets)} ROI(s) by "
                f"({dlg.dx_spin.value():+.1f}, {dlg.dy_spin.value():+.1f}) px"
            )

    def roi_scale_dialog_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        if self.tabs.currentIndex() not in (0, 1):
            self.tabs.setCurrentIndex(1)
        snap = self._snapshot_rois()
        dlg = ScaleROIDialog(
            targets, on_preview=self._refresh_after_roi_option, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.push_roi_undo_state(snap)
            self._update_status_bar(
                f"Scaled {len(targets)} ROI(s) by "
                f"({dlg.sx_spin.value():.2f}\u00D7, {dlg.sy_spin.value():.2f}\u00D7)"
            )

    def roi_enlarge_dialog_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        if self.tabs.currentIndex() not in (0, 1):
            self.tabs.setCurrentIndex(1)
        snap = self._snapshot_rois()
        dlg = EnlargeROIDialog(
            targets, on_preview=self._refresh_after_roi_option, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.push_roi_undo_state(snap)
            self._update_status_bar(
                f"Enlarged {len(targets)} ROI(s) by {dlg.pixels_spin.value():+.1f} px"
            )

    def roi_fit_rectangle_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        self.push_roi_undo_state()
        for roi in targets:
            fit_rectangle_roi(roi)
        self._refresh_after_roi_option()
        self._update_status_bar(f"Fitted bounding rectangle to {len(targets)} ROI(s)")

    def roi_fit_ellipse_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        self.push_roi_undo_state()
        for roi in targets:
            fit_ellipse_roi(roi)
        self._refresh_after_roi_option()
        self._update_status_bar(f"Fitted ellipse to {len(targets)} ROI(s)")

    def roi_convex_hull_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        self.push_roi_undo_state()
        for roi in targets:
            convex_hull_roi(roi)
        self._refresh_after_roi_option()
        self._update_status_bar(f"Computed convex hull for {len(targets)} ROI(s)")

    def roi_duplicate_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets:
            return
        self.push_roi_undo_state()
        next_idx = self.datastack.rois[-1]["indx"] + 1
        for roi in targets:
            self.datastack.rois.append(duplicate_roi(roi, next_idx))
            next_idx += 1
        self._refresh_after_roi_option(sync_table=True)
        self._update_status_bar(f"Duplicated {len(targets)} ROI(s)")

    def roi_set_all_selected(self, selected: bool) -> None:
        if not hasattr(self, "datastack") or not self.datastack.rois:
            return
        self.push_roi_undo_state()
        for roi in self.datastack.rois:
            roi["select"] = selected
        self._refresh_after_roi_option(sync_table=True)

    def roi_delete_single_callback(self, target_roi: Dict[str, Any]) -> None:
        if not hasattr(self, "datastack"):
            return
        if target_roi in self.datastack.rois:
            self.push_roi_undo_state()
            self.datastack.rois.remove(target_roi)
            for new_idx, roi in enumerate(self.datastack.rois, start=1):
                roi["indx"] = new_idx
            if self._highlighted_roi_indx is not None and not any(
                r.get("indx") == self._highlighted_roi_indx for r in self.datastack.rois
            ):
                self._highlighted_roi_indx = None
            self._refresh_after_roi_option(sync_table=True)
            self._update_status_bar("Deleted ROI")

    def roi_delete_all_callback(self) -> None:
        if not hasattr(self, "datastack") or not self.datastack.rois:
            return
        choice = prompt_action(
            self,
            message=f"Delete all {len(self.datastack.rois)} ROI(s)?",
            button_labels=("Delete", "Cancel"),
            title="Delete All ROIs",
            pixmap=self.icons.pixmap("delete", color=ORANGE[0], size=32),
            primary_label="",
            button_icons={
                "Delete": self.icons.get("delete", size=18),
                "Cancel": self.icons.get("close", size=18),
            },
        )
        if choice == "Delete":
            self.push_roi_undo_state()
            self.datastack.rois.clear()
            self._highlighted_roi_indx = None
            self._refresh_after_roi_option(sync_table=True)
            self._update_status_bar("Cleared all ROIs")

    def roi_export_imagej_callback(
        self, specific_roi: Optional[Dict[str, Any]] = None
    ) -> None:
        targets = self._target_rois_for_options(specific_roi)
        if not targets or not hasattr(self, "datastack"):
            return
        default_suffix = ".roi" if len(targets) == 1 else ".zip"
        default_path = str(self.datastack.file.with_suffix(default_suffix))
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export ROIs for ImageJ / Fiji",
            default_path,
            "ImageJ ROI Set (*.zip);;ImageJ Single ROI (*.roi)",
        )
        if not selected:
            return
        out_path = save_rois_imagej(targets, Path(selected))
        if out_path is not None:
            self._update_status_bar(
                f"Exported {len(targets)} ROI(s) for ImageJ to {out_path.name}"
            )

    def _bind_roi_canvas_events(
        self, canvas_widget: PyPOLARCanvasWidget, ax: plt.Axes
    ) -> None:
        """Connect always-on ROI hover, move, rotate, and context-menu events to ``canvas_widget``."""
        canvas = canvas_widget.canvas
        canvas.mpl_connect(
            "button_press_event",
            lambda ev, cw=canvas_widget, a=ax: self._on_roi_canvas_press(ev, cw, a),
        )
        canvas.mpl_connect(
            "motion_notify_event",
            lambda ev, cw=canvas_widget, a=ax: self._on_roi_canvas_motion(ev, cw, a),
        )
        canvas.mpl_connect(
            "button_release_event",
            lambda ev, cw=canvas_widget, a=ax: self._on_roi_canvas_release(ev, cw, a),
        )
        canvas.mpl_connect(
            "axes_leave_event",
            lambda ev, a=ax: self._on_roi_axes_leave(ev, a),
        )

    def _canvas_fig_rotation(self, ax: plt.Axes) -> float:
        """Return display rotation (deg) applied on ``ax`` (both Intensity and Thresholding/Mask)."""
        if ax in (
            getattr(self, "intensity_axis", None),
            getattr(self, "thrsh_axis", None),
        ):
            return float(self.figure_rotation_spin.value())
        return 0.0

    def _canvas_to_roi_xy(
        self, ax: plt.Axes, x: float, y: float
    ) -> Tuple[float, float]:
        """Map displayed canvas coordinates ``(x, y)`` into unrotated ROI coordinates."""
        fig_rot = self._canvas_fig_rotation(ax)
        if fig_rot == 0.0 or not hasattr(self, "datastack"):
            return x, y
        center = (self.datastack.width / 2.0, self.datastack.height / 2.0)
        pt = rotate_points(np.array([x, y], dtype=float), -fig_rot, center)
        return float(pt[0]), float(pt[1])

    def _roi_to_canvas_verts(self, ax: plt.Axes, verts: np.ndarray) -> np.ndarray:
        """Map unrotated ``(2, N)`` ROI vertices into displayed coordinates on ``ax``."""
        fig_rot = self._canvas_fig_rotation(ax)
        if fig_rot == 0.0 or not hasattr(self, "datastack"):
            return verts
        center = (self.datastack.width / 2.0, self.datastack.height / 2.0)
        return rotate_points(verts.T, fig_rot, center).T

    def _roi_to_canvas_xy(
        self, ax: plt.Axes, x: float, y: float
    ) -> Tuple[float, float]:
        """Map a single unrotated ROI point ``(x, y)`` into displayed coordinates on ``ax``."""
        fig_rot = self._canvas_fig_rotation(ax)
        if fig_rot == 0.0 or not hasattr(self, "datastack"):
            return x, y
        center = (self.datastack.width / 2.0, self.datastack.height / 2.0)
        pt = rotate_points(np.array([x, y], dtype=float), fig_rot, center)
        return float(pt[0]), float(pt[1])

    def _display_rois_for_ax(self, ax: plt.Axes) -> List[Dict[str, Any]]:
        """Return ROI views with vertices in displayed coordinates on ``ax``."""
        fig_rot = self._canvas_fig_rotation(ax)
        if fig_rot == 0.0 or not hasattr(self, "datastack"):
            return self.datastack.rois
        center = (self.datastack.width / 2.0, self.datastack.height / 2.0)
        return [
            {
                "select": r.get("select", True),
                "shape": infer_roi_shape(r),
                "angle": (float(r.get("angle", 0.0)) + fig_rot) % 360.0,
                "vertices": rotate_points(
                    np.asarray(r["vertices"], dtype=float).T, fig_rot, center
                ).T,
            }
            for r in self.datastack.rois
        ]

    def _roi_handle_hit_radius(self, ax: plt.Axes) -> float:
        """Return a ~14 screen-pixel hit radius converted to data coordinates on ``ax``."""
        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        try:
            bbox = ax.get_window_extent()
            px_w = max(1.0, float(bbox.width))
            px_h = max(1.0, float(bbox.height))
            data_per_px = max(abs(x1 - x0) / px_w, abs(y1 - y0) / px_h)
            return max(1.0, 14.0 * data_per_px)
        except Exception:
            span = min(abs(x1 - x0), abs(y1 - y0))
            return max(4.0, 0.03 * span)

    def _can_interact_with_rois(
        self, canvas_widget: PyPOLARCanvasWidget, ax: plt.Axes
    ) -> bool:
        if (
            self._adding_roi
            or not hasattr(self, "datastack")
            or (ax is getattr(self, "intensity_axis", None) and self._computing_angle)
            or self._cid1 is not None
        ):
            return False
        return str(getattr(canvas_widget.toolbar.mode, "name", "NONE")) == "NONE"

    @staticmethod
    def _resize_cursor_for_handle(
        local: Tuple[int, int], angle_deg: float
    ) -> Qt.CursorShape:
        """Pick an appropriate directional Qt resize cursor for a rotated box handle."""
        sx, sy = local
        vec = rotate_points(np.array([float(sx), float(sy)]), angle_deg, (0.0, 0.0))
        ang = float(np.rad2deg(np.arctan2(vec[1], vec[0]))) % 180.0
        if ang < 22.5 or ang >= 157.5:
            return Qt.CursorShape.SizeHorCursor
        if ang < 67.5:
            return Qt.CursorShape.SizeFDiagCursor
        if ang < 112.5:
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.SizeBDiagCursor

    def _clear_roi_hover_handle(self, *, redraw: bool = True) -> None:
        had_handle = bool(self._roi_hover_artists or self._roi_hover_key is not None)
        while self._roi_hover_artists:
            artist = self._roi_hover_artists.pop()
            try:
                artist.remove()
            except ValueError:
                pass
        canvas = self._roi_hover_canvas
        self._roi_hover_key = None
        self._roi_hover_ax = None
        self._roi_hover_canvas = None
        if had_handle and canvas is not None:
            canvas.unsetCursor()
            if redraw:
                canvas.draw_idle()

    def _show_roi_hover_handle(
        self,
        ax: plt.Axes,
        canvas: Any,
        handle: Dict[str, Any],
    ) -> None:
        roi_idx = int(handle["roi_idx"])
        kind = str(handle["kind"])
        sub_key = handle.get("local") or handle.get("vertex_idx")
        hover_key = (roi_idx, kind, sub_key)
        if self._roi_hover_key == hover_key and self._roi_hover_ax is ax:
            return
        self._clear_roi_hover_handle(redraw=True)
        if not hasattr(self, "datastack") or not (0 <= roi_idx < len(self.datastack.rois)):
            return
        roi = self.datastack.rois[roi_idx]
        disp_verts = self._roi_to_canvas_verts(
            ax, np.asarray(roi["vertices"], dtype=float)
        )
        cx, cy = roi_center(disp_verts)
        hx, hy = handle["pos"]
        artists: List[Any] = []

        if kind == "center":
            dot = plt.Line2D(
                [cx],
                [cy],
                marker="o",
                markersize=7,
                markerfacecolor=ORANGE[0],
                markeredgecolor="white",
                markeredgewidth=1.3,
                linestyle="none",
                zorder=7,
            )
            ax.add_line(dot)
            artists.append(dot)
            canvas.setCursor(Qt.CursorShape.SizeAllCursor)
            self._update_status_bar(
                f"ROI #{roi['indx']} — Drag center dot to move"
            )
        elif kind == "rotate":
            tx, ty = roi_top_right_corner(disp_verts)
            arm = plt.Line2D(
                [cx, tx],
                [cy, ty],
                color=ORANGE[0],
                lw=1.1,
                linestyle="--",
                alpha=0.75,
                zorder=6,
            )
            pivot = plt.Line2D(
                [cx],
                [cy],
                marker="+",
                markersize=7,
                color="white",
                markeredgewidth=1.3,
                linestyle="none",
                alpha=0.85,
                zorder=6,
            )
            knob = plt.Line2D(
                [tx],
                [ty],
                marker="D",
                markersize=7,
                markerfacecolor=ORANGE[0],
                markeredgecolor="white",
                markeredgewidth=1.3,
                linestyle="none",
                zorder=7,
            )
            for artist in (arm, pivot, knob):
                ax.add_line(artist)
                artists.append(artist)
            canvas.setCursor(Qt.CursorShape.OpenHandCursor)
            self._update_status_bar(
                f"ROI #{roi['indx']} — Drag top-right corner to rotate (hold Shift for 15\u00B0 steps)"
            )
        elif kind == "resize":
            if handle.get("shape") == "Ellipse":
                (bcx, bcy), bw, bh, bang = roi_oriented_box(
                    {
                        "vertices": disp_verts,
                        "shape": "Ellipse",
                        "angle": (
                            float(roi.get("angle", 0.0)) + self._canvas_fig_rotation(ax)
                        )
                        % 360.0,
                    }
                )
                box = make_rectangle_vertices(
                    (bcx - 0.5 * bw, bcy - 0.5 * bh),
                    (bcx + 0.5 * bw, bcy + 0.5 * bh),
                    angle_deg=bang,
                )
                box_line = plt.Line2D(
                    np.append(box[0], box[0, 0]),
                    np.append(box[1], box[1, 0]),
                    color=ORANGE[0],
                    lw=1.0,
                    linestyle=":",
                    alpha=0.65,
                    zorder=6,
                )
                ax.add_line(box_line)
                artists.append(box_line)
            sq = plt.Line2D(
                [hx],
                [hy],
                marker="s",
                markersize=7,
                markerfacecolor="white",
                markeredgecolor=ORANGE[0],
                markeredgewidth=1.6,
                linestyle="none",
                zorder=7,
            )
            ax.add_line(sq)
            artists.append(sq)
            canvas.setCursor(
                self._resize_cursor_for_handle(
                    handle["local"], float(handle.get("angle", 0.0))
                )
            )
            self._update_status_bar(
                f"ROI #{roi['indx']} — Drag handle to resize (hold Shift to keep aspect ratio)"
            )
        else:  # "vertex"
            v_idx = int(handle["vertex_idx"])
            sq = plt.Line2D(
                [hx],
                [hy],
                marker="s",
                markersize=7,
                markerfacecolor="white",
                markeredgecolor=ORANGE[0],
                markeredgewidth=1.6,
                linestyle="none",
                zorder=7,
            )
            ax.add_line(sq)
            artists.append(sq)
            canvas.setCursor(Qt.CursorShape.CrossCursor)
            self._update_status_bar(
                f"ROI #{roi['indx']} — Drag vertex #{v_idx + 1} to reshape polygon"
            )

        self._roi_hover_artists = artists
        self._roi_hover_key = hover_key
        self._roi_hover_ax = ax
        self._roi_hover_canvas = canvas
        canvas.draw_idle()

    def _on_tab_changed(self, _index: int) -> None:
        self._cancel_direct_drag()
        self._clear_roi_hover_handle(redraw=True)

    def _on_roi_axes_leave(self, _event: Any, ax: plt.Axes) -> None:
        if self._direct_drag_idx is None and self._roi_hover_ax is ax:
            self._clear_roi_hover_handle(redraw=True)
            self._update_status_bar()

    def _clear_direct_drag_artists(self) -> None:
        while self._direct_drag_artists:
            artist = self._direct_drag_artists.pop()
            try:
                artist.remove()
            except ValueError:
                pass

    def _cancel_direct_drag(self) -> None:
        if self._direct_drag_idx is None:
            return
        canvas = self._direct_drag_canvas
        self._direct_drag_idx = None
        self._direct_drag_mode = None
        self._direct_drag_ax = None
        self._direct_drag_canvas = None
        self._direct_drag_orig_verts = None
        self._direct_drag_orig_label = None
        self._direct_drag_orig_roi = None
        self._direct_drag_center = None
        self._direct_drag_corner = None
        self._direct_drag_local = None
        self._direct_drag_vertex_idx = None
        self._direct_drag_delta_xy = (0.0, 0.0)
        self._direct_drag_delta_deg = 0.0
        self._direct_drag_result_verts = None
        self._direct_drag_result_label = None
        self._direct_drag_result_angle = None
        self._clear_direct_drag_artists()
        if canvas is not None:
            canvas.unsetCursor()
            canvas.draw_idle()
        self._update_status_bar()

    def _on_roi_canvas_press(
        self, event: MouseEvent, canvas_widget: PyPOLARCanvasWidget, ax: plt.Axes
    ) -> None:
        """Handle direct ROI move/rotate/resize/vertex editing (left-click) and ROI Options (right-click)."""
        if (
            event.inaxes != ax
            or event.xdata is None
            or event.ydata is None
            or not self._can_interact_with_rois(canvas_widget, ax)
        ):
            return

        x_disp, y_disp = float(event.xdata), float(event.ydata)
        if event.button == 3:
            self._clear_roi_hover_handle(redraw=True)
            x_roi, y_roi = self._canvas_to_roi_xy(ax, x_disp, y_disp)
            self._show_roi_context_menu(x_roi, y_roi)
            return

        if event.button != 1 or not self.datastack.rois:
            return

        disp_rois = self._display_rois_for_ax(ax)
        hit = find_roi_interactive_handle(
            disp_rois, (x_disp, y_disp), radius=self._roi_handle_hit_radius(ax)
        )
        if hit is None:
            return
        idx = int(hit["roi_idx"])
        handle_kind = str(hit["kind"])
        roi = self.datastack.rois[idx]
        orig_verts = np.asarray(roi["vertices"], dtype=float).copy()
        disp_verts = self._roi_to_canvas_verts(ax, orig_verts)
        disp_center = roi_center(disp_verts)
        disp_corner = roi_top_right_corner(disp_verts)
        roi_ctr = roi_center(orig_verts)
        x_roi, y_roi = self._canvas_to_roi_xy(ax, x_disp, y_disp)

        self._clear_roi_hover_handle(redraw=False)
        self._direct_drag_idx = idx
        self._direct_drag_mode = handle_kind
        self._direct_drag_ax = ax
        self._direct_drag_canvas = canvas_widget.canvas
        self._direct_drag_orig_verts = orig_verts
        self._direct_drag_orig_label = (float(roi["label"][0]), float(roi["label"][1]))
        self._direct_drag_orig_roi = {
            "vertices": orig_verts.copy(),
            "label": self._direct_drag_orig_label,
            "shape": infer_roi_shape(roi),
            "angle": float(roi.get("angle", 0.0)),
        }
        self._direct_drag_center = roi_ctr
        self._direct_drag_corner = self._canvas_to_roi_xy(
            ax, disp_corner[0], disp_corner[1]
        )
        self._direct_drag_local = hit.get("local")
        self._direct_drag_vertex_idx = hit.get("vertex_idx")
        self._direct_drag_start_xy = (x_roi, y_roi)
        self._direct_drag_start_angle = float(
            np.rad2deg(np.arctan2(-(y_roi - roi_ctr[1]), x_roi - roi_ctr[0]))
        )
        self._direct_drag_delta_xy = (0.0, 0.0)
        self._direct_drag_delta_deg = 0.0
        self._direct_drag_result_verts = None
        self._direct_drag_result_label = None
        self._direct_drag_result_angle = None

        self._clear_direct_drag_artists()
        closed_x = np.append(disp_verts[0], disp_verts[0, 0])
        closed_y = np.append(disp_verts[1], disp_verts[1, 0])
        outline = plt.Line2D(closed_x, closed_y, color=ORANGE[0], lw=2.2, zorder=6)
        if handle_kind == "center":
            handle_artist = plt.Line2D(
                [disp_center[0]],
                [disp_center[1]],
                marker="o",
                markersize=7,
                markerfacecolor=ORANGE[0],
                markeredgecolor="white",
                markeredgewidth=1.4,
                linestyle="none",
                zorder=7,
            )
            ax.add_line(outline)
            ax.add_line(handle_artist)
            self._direct_drag_artists = [outline, handle_artist]
            self._update_status_bar(
                f"Moving ROI #{roi['indx']} — drag to reposition, release to apply, Esc to cancel"
            )
        elif handle_kind == "rotate":
            arm = plt.Line2D(
                [disp_center[0], disp_corner[0]],
                [disp_center[1], disp_corner[1]],
                color=ORANGE[0],
                lw=1.2,
                linestyle="--",
                alpha=0.85,
                zorder=6,
            )
            pivot = plt.Line2D(
                [disp_center[0]],
                [disp_center[1]],
                marker="+",
                markersize=9,
                color=ORANGE[0],
                markeredgewidth=1.8,
                linestyle="none",
                zorder=7,
            )
            knob = plt.Line2D(
                [disp_corner[0]],
                [disp_corner[1]],
                marker="D",
                markersize=7,
                markerfacecolor=ORANGE[0],
                markeredgecolor="white",
                markeredgewidth=1.4,
                linestyle="none",
                zorder=7,
            )
            ax.add_line(outline)
            ax.add_line(arm)
            ax.add_line(pivot)
            ax.add_line(knob)
            self._direct_drag_artists = [outline, arm, pivot, knob]
            self._update_status_bar(
                f"Rotating ROI #{roi['indx']}: 0.0\u00B0 — release to apply, Shift for 15\u00B0 snap, Esc to cancel"
            )
        else:  # "resize" or "vertex"
            hx, hy = hit["pos"]
            sq = plt.Line2D(
                [hx],
                [hy],
                marker="s",
                markersize=7,
                markerfacecolor="white",
                markeredgecolor=ORANGE[0],
                markeredgewidth=1.6,
                linestyle="none",
                zorder=7,
            )
            ax.add_line(outline)
            ax.add_line(sq)
            self._direct_drag_artists = [outline, sq]
            if handle_kind == "resize":
                self._update_status_bar(
                    f"Resizing ROI #{roi['indx']} — release to apply, Shift to keep aspect ratio, Esc to cancel"
                )
            else:
                v_num = int(hit["vertex_idx"]) + 1
                self._update_status_bar(
                    f"Editing ROI #{roi['indx']} vertex #{v_num} — release to apply, Esc to cancel"
                )
        canvas_widget.canvas.setCursor(Qt.CursorShape.ClosedHandCursor)
        canvas_widget.canvas.draw_idle()

    def _on_roi_canvas_motion(
        self, event: MouseEvent, canvas_widget: PyPOLARCanvasWidget, ax: plt.Axes
    ) -> None:
        """Update live drag preview or dynamically show hover-only ROI handles."""
        canvas = canvas_widget.canvas
        if self._direct_drag_idx is not None:
            if (
                self._direct_drag_ax is not ax
                or self._direct_drag_orig_verts is None
                or self._direct_drag_orig_label is None
                or self._direct_drag_center is None
            ):
                return
            if event.xdata is not None and event.ydata is not None:
                x_disp, y_disp = float(event.xdata), float(event.ydata)
            elif event.x is not None and event.y is not None:
                inv = ax.transData.inverted().transform((event.x, event.y))
                x_disp, y_disp = float(inv[0]), float(inv[1])
            else:
                return
            x_roi, y_roi = self._canvas_to_roi_xy(ax, x_disp, y_disp)
            roi_num = self.datastack.rois[self._direct_drag_idx]["indx"]
            shift_held = bool(event.key and "shift" in event.key.lower())

            if self._direct_drag_mode == "center":
                dx = x_roi - self._direct_drag_start_xy[0]
                dy = y_roi - self._direct_drag_start_xy[1]
                self._direct_drag_delta_xy = (dx, dy)
                moved = self._direct_drag_orig_verts.copy()
                moved[0] += dx
                moved[1] += dy
                disp_moved = self._roi_to_canvas_verts(ax, moved)
                closed_x = np.append(disp_moved[0], disp_moved[0, 0])
                closed_y = np.append(disp_moved[1], disp_moved[1, 0])
                self._direct_drag_artists[0].set_data(closed_x, closed_y)
                dcx, dcy = self._roi_to_canvas_xy(
                    ax,
                    self._direct_drag_center[0] + dx,
                    self._direct_drag_center[1] + dy,
                )
                self._direct_drag_artists[1].set_data([dcx], [dcy])
                self._update_status_bar(
                    f"Moving ROI #{roi_num}: ({dx:+.1f}, {dy:+.1f}) px — release to place, Esc to cancel"
                )
            elif self._direct_drag_mode == "rotate":
                cx, cy = self._direct_drag_center
                cur_angle = float(np.rad2deg(np.arctan2(-(y_roi - cy), x_roi - cx)))
                delta_deg = cur_angle - self._direct_drag_start_angle
                if shift_held:
                    delta_deg = round(delta_deg / 15.0) * 15.0
                self._direct_drag_delta_deg = delta_deg
                rot_verts, _ = rotate_roi_vertices(
                    self._direct_drag_orig_verts,
                    self._direct_drag_orig_label,
                    delta_deg,
                    center=self._direct_drag_center,
                )
                disp_rot = self._roi_to_canvas_verts(ax, rot_verts)
                closed_x = np.append(disp_rot[0], disp_rot[0, 0])
                closed_y = np.append(disp_rot[1], disp_rot[1, 0])
                self._direct_drag_artists[0].set_data(closed_x, closed_y)
                if self._direct_drag_corner is not None:
                    rot_corner, _ = rotate_roi_vertices(
                        np.array([[self._direct_drag_corner[0]], [self._direct_drag_corner[1]]]),
                        self._direct_drag_corner,
                        delta_deg,
                        center=self._direct_drag_center,
                    )
                    dcx, dcy = self._roi_to_canvas_xy(ax, cx, cy)
                    drx, dry = self._roi_to_canvas_xy(
                        ax, float(rot_corner[0, 0]), float(rot_corner[1, 0])
                    )
                    self._direct_drag_artists[1].set_data([dcx, drx], [dcy, dry])
                    self._direct_drag_artists[3].set_data([drx], [dry])
                self._update_status_bar(
                    f"Rotating ROI #{roi_num}: {delta_deg:+.1f}\u00B0 — release to apply, Shift for 15\u00B0 snap, Esc to cancel"
                )
            elif (
                self._direct_drag_mode == "resize"
                and self._direct_drag_orig_roi is not None
                and self._direct_drag_local is not None
            ):
                new_verts, new_label, ang = resize_box_roi_vertices(
                    self._direct_drag_orig_roi,
                    self._direct_drag_local,
                    (x_roi, y_roi),
                    keep_aspect=shift_held,
                )
                self._direct_drag_result_verts = new_verts
                self._direct_drag_result_label = new_label
                self._direct_drag_result_angle = ang
                disp_new = self._roi_to_canvas_verts(ax, new_verts)
                closed_x = np.append(disp_new[0], disp_new[0, 0])
                closed_y = np.append(disp_new[1], disp_new[1, 0])
                self._direct_drag_artists[0].set_data(closed_x, closed_y)
                self._direct_drag_artists[1].set_data([x_disp], [y_disp])
                _, nw, nh, _ = roi_oriented_box(
                    {
                        "vertices": new_verts,
                        "shape": self._direct_drag_orig_roi["shape"],
                        "angle": ang,
                    }
                )
                self._update_status_bar(
                    f"Resizing ROI #{roi_num}: {nw:.1f} \u00D7 {nh:.1f} px — release to apply, Shift to keep aspect, Esc to cancel"
                )
            elif (
                self._direct_drag_mode == "vertex"
                and self._direct_drag_vertex_idx is not None
            ):
                v_idx = self._direct_drag_vertex_idx
                edited = self._direct_drag_orig_verts.copy()
                edited[0, v_idx] = x_roi
                edited[1, v_idx] = y_roi
                self._direct_drag_result_verts = edited
                disp_edit = self._roi_to_canvas_verts(ax, edited)
                closed_x = np.append(disp_edit[0], disp_edit[0, 0])
                closed_y = np.append(disp_edit[1], disp_edit[1, 0])
                self._direct_drag_artists[0].set_data(closed_x, closed_y)
                self._direct_drag_artists[1].set_data([x_disp], [y_disp])
                self._update_status_bar(
                    f"Editing ROI #{roi_num} vertex #{v_idx + 1}: ({x_roi:.1f}, {y_roi:.1f}) — release to apply, Esc to cancel"
                )
            canvas.draw_idle()
            return

        # Dynamic hover-only handles when idle on either Intensity or Thresholding / Mask
        if (
            not self._can_interact_with_rois(canvas_widget, ax)
            or not self.datastack.rois
            or event.inaxes != ax
            or event.xdata is None
            or event.ydata is None
        ):
            if self._roi_hover_ax is ax:
                self._clear_roi_hover_handle(redraw=True)
                self._update_status_bar()
            return

        disp_rois = self._display_rois_for_ax(ax)
        hit = find_roi_interactive_handle(
            disp_rois,
            (float(event.xdata), float(event.ydata)),
            radius=self._roi_handle_hit_radius(ax),
        )
        if hit is not None:
            self._show_roi_hover_handle(ax, canvas, hit)
        elif self._roi_hover_ax is ax:
            self._clear_roi_hover_handle(redraw=True)
            self._update_status_bar()

    def _on_roi_canvas_release(
        self, event: MouseEvent, canvas_widget: PyPOLARCanvasWidget, ax: plt.Axes
    ) -> None:
        """Commit direct ROI move, rotate, resize, or vertex edit on mouse release."""
        if self._direct_drag_idx is None or self._direct_drag_ax is not ax or event.button != 1:
            return
        idx = self._direct_drag_idx
        mode = self._direct_drag_mode
        dx, dy = self._direct_drag_delta_xy
        delta_deg = self._direct_drag_delta_deg
        res_verts = self._direct_drag_result_verts
        res_label = self._direct_drag_result_label
        res_angle = self._direct_drag_result_angle
        v_idx = self._direct_drag_vertex_idx

        self._direct_drag_idx = None
        self._direct_drag_mode = None
        self._direct_drag_ax = None
        self._direct_drag_canvas = None
        self._direct_drag_orig_verts = None
        self._direct_drag_orig_label = None
        self._direct_drag_orig_roi = None
        self._direct_drag_center = None
        self._direct_drag_corner = None
        self._direct_drag_local = None
        self._direct_drag_vertex_idx = None
        self._direct_drag_delta_xy = (0.0, 0.0)
        self._direct_drag_delta_deg = 0.0
        self._direct_drag_result_verts = None
        self._direct_drag_result_label = None
        self._direct_drag_result_angle = None
        self._clear_direct_drag_artists()
        canvas_widget.canvas.unsetCursor()

        if hasattr(self, "datastack") and 0 <= idx < len(self.datastack.rois):
            roi = self.datastack.rois[idx]
            if mode == "center" and (abs(dx) >= 0.1 or abs(dy) >= 0.1):
                self.push_roi_undo_state()
                translate_roi(roi, dx, dy)
                self._update_status_bar(
                    f"Moved ROI #{roi['indx']} by ({dx:+.1f}, {dy:+.1f}) px"
                )
            elif mode == "rotate" and abs(delta_deg) >= 0.1:
                self.push_roi_undo_state()
                rotate_roi(roi, delta_deg)
                self._update_status_bar(
                    f"Rotated ROI #{roi['indx']} by {delta_deg:+.1f}\u00B0"
                )
            elif mode == "resize" and res_verts is not None:
                self.push_roi_undo_state()
                roi["vertices"] = res_verts
                if res_label is not None:
                    roi["label"] = res_label
                if res_angle is not None:
                    roi["angle"] = res_angle
                self._update_status_bar(f"Resized ROI #{roi['indx']}")
            elif mode == "vertex" and res_verts is not None and v_idx is not None:
                self.push_roi_undo_state()
                move_polygon_vertex(
                    roi, v_idx, (float(res_verts[0, v_idx]), float(res_verts[1, v_idx]))
                )
                self._update_status_bar(
                    f"Updated vertex #{v_idx + 1} of ROI #{roi['indx']}"
                )
            else:
                self._update_status_bar()
        self.ontab_intensity()
        self.ontab_thrsh()

    def _show_roi_context_menu(self, x: float, y: float) -> None:
        """Show an ImageJ-style right-click ROI Options menu on either image canvas."""
        idx = find_roi_at_point(self.datastack.rois, (x, y))
        menu = QMenu(self)
        if idx is not None:
            roi = self.datastack.rois[idx]
            header_act = menu.addAction(f"ROI #{roi['indx']} Options")
            header_act.setEnabled(False)
            menu.addSeparator()
            menu.addAction(
                self.icons.get("build", size=16),
                "Specify...",
                lambda _c=False, r=roi: self.roi_specify_callback(r),
            )
            menu.addAction(
                self.icons.get("clockwise", size=16),
                "Rotate...",
                lambda _c=False, r=roi: self.roi_rotate_dialog_callback(r),
            )
            menu.addAction(
                self.icons.get("pan", size=16),
                "Translate...",
                lambda _c=False, r=roi: self.roi_translate_dialog_callback(r),
            )
            menu.addAction(
                self.icons.get("crop", size=16),
                "Scale...",
                lambda _c=False, r=roi: self.roi_scale_dialog_callback(r),
            )
            menu.addAction(
                self.icons.get("zoom", size=16),
                "Enlarge / Shrink...",
                lambda _c=False, r=roi: self.roi_enlarge_dialog_callback(r),
            )
            menu.addSeparator()
            menu.addAction(
                self.icons.get("roi", size=16),
                "Fit Rectangle",
                lambda _c=False, r=roi: self.roi_fit_rectangle_callback(r),
            )
            menu.addAction(
                self.icons.get("roi", size=16),
                "Fit Ellipse",
                lambda _c=False, r=roi: self.roi_fit_ellipse_callback(r),
            )
            menu.addAction(
                self.icons.get("mask", size=16),
                "Convex Hull",
                lambda _c=False, r=roi: self.roi_convex_hull_callback(r),
            )
            menu.addSeparator()
            menu.addAction(
                self.icons.get("copy_table", size=16),
                "Duplicate",
                lambda _c=False, r=roi: self.roi_duplicate_callback(r),
            )
            menu.addAction(
                self.icons.get("open_in_new", size=16),
                "Export ImageJ (.roi)...",
                lambda _c=False, r=roi: self.roi_export_imagej_callback(r),
            )
            menu.addAction(
                self.icons.get("delete", size=16),
                f"Delete ROI #{roi['indx']}",
                lambda _c=False, r=roi: self.roi_delete_single_callback(r),
            )
        else:
            menu.addAction(
                self.icons.get("roi", size=16), "Add ROI", self.add_roi_callback
            )
            self._populate_roi_shape_submenu(menu, persist=False)
            menu.addAction(
                self.icons.get("build", size=16),
                "Specify...",
                self.roi_specify_callback,
            )
            menu.addSeparator()
            menu.addAction(
                self.icons.get("format_list", size=16),
                "ROI Manager",
                self.roimanager_callback,
            )
        menu.exec(QCursor.pos())

    def compute_angle(self) -> None:
        if not hasattr(self, "stack"):
            self.compute_angle_button.setChecked(False)
            return
        if self._computing_angle:
            self._deactivate_angle_tool()
            return
        if self._adding_roi:
            self._cancel_roi_drawing()
        if self._crosshair_canvas is not None or self._crosshair_lines:
            self._cancel_crosshair()
        self._computing_angle = True
        self.compute_angle_button.setChecked(True)
        self.intensity_canvas_widget.toolbar.reset_mode()
        self.tabs.setCurrentIndex(0)
        self.active_angle_roi = ROI()
        canvas = self.intensity_canvas_widget.canvas
        self._cid1 = canvas.mpl_connect(
            "motion_notify_event",
            lambda event: self._angle_motion(event, self.active_angle_roi),
        )
        self._cid2 = canvas.mpl_connect(
            "button_press_event",
            lambda event: self._angle_press(event, self.active_angle_roi),
        )

    def _deactivate_angle_tool(self) -> None:
        self._computing_angle = False
        self.compute_angle_button.setChecked(False)
        canvas = self.intensity_canvas_widget.canvas
        self._disconnect_canvas_cids(canvas)
        if hasattr(self, "active_angle_roi"):
            while self.active_angle_roi.lines:
                try:
                    self.active_angle_roi.lines.pop().remove()
                except (ValueError, NotImplementedError, RuntimeError):
                    pass
            canvas.draw_idle()
        self._update_status_bar()

    def _angle_motion(self, event: MouseEvent, roi: ROI) -> None:
        self.intensity_canvas_widget.toolbar.reset_mode()
        if (
            event.inaxes == self.intensity_axis
            and event.button in (None, 1)
            and roi.lines
        ):
            roi.lines[-1].set_data(
                [roi.previous_point[0], event.xdata],
                [roi.previous_point[1], event.ydata],
            )
            self.intensity_canvas_widget.canvas.draw_idle()

    def _angle_press(self, event: MouseEvent, roi: ROI) -> None:
        if (
            event.inaxes != self.intensity_axis
            or event.button != 1
            or event.xdata is None
            or event.ydata is None
        ):
            return
        x, y = float(event.xdata), float(event.ydata)
        canvas = self.intensity_canvas_widget.canvas
        if not roi.lines:
            line = plt.Line2D([x, x], [y, y], lw=3, color=ORANGE[0])
            roi.lines = [line]
            roi.start_point = [x, y]
            roi.previous_point = roi.start_point
            self.intensity_axis.add_line(line)
            canvas.draw_idle()
            return

        line = plt.Line2D(
            [roi.previous_point[0], x], [roi.previous_point[1], y], lw=3, color="w"
        )
        roi.lines.append(line)
        roi.previous_point = [x, y]
        self.intensity_axis.add_line(line)
        canvas.draw()

        dx = roi.previous_point[0] - roi.start_point[0]
        dy = roi.previous_point[1] - roi.start_point[1]
        slope = np.mod(2 * (180.0 - np.rad2deg(np.arctan2(dy, dx))), 360.0) / 2.0
        dist = float(np.hypot(dx, dy))
        message = f"Angle: {slope:.1f}\u00B0\nDistance: {int(dist)} pixels"
        px_size = self.pixel_size_spin.value()
        if px_size != 0:
            message += f"\nDistance: {int(dist) * px_size / 1000:.1f} \u00B5m"
        prompt_action(
            self,
            message=message,
            button_labels=("OK",),
            title="Line Measurement",
            pixmap=self.icons.pixmap("square", color=ORANGE[0], size=32),
        )
        self._deactivate_angle_tool()

    def click_callback(self, ax: plt.Axes, canvas: Any, mode: str) -> None:
        if not hasattr(self, "datastack"):
            return
        self._cancel_active_canvas_tools()
        if mode == "click background":
            self.tabs.setCurrentIndex(0)
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        hlines = [
            plt.Line2D(
                [(xlim[0] + xlim[1]) / 2, (xlim[0] + xlim[1]) / 2],
                ylim,
                lw=1,
                color="w",
            ),
            plt.Line2D(
                xlim,
                [(ylim[0] + ylim[1]) / 2, (ylim[0] + ylim[1]) / 2],
                lw=1,
                color="w",
            ),
        ]
        for line in hlines:
            ax.add_line(line)
        self._crosshair_canvas = canvas
        self._crosshair_lines = list(hlines)
        self._cid1 = canvas.mpl_connect(
            "motion_notify_event",
            lambda event: self._crosshair_motion(event, hlines, ax, canvas),
        )
        handler = (
            self._click_background_press
            if mode == "click background"
            else self._individual_fit_press
        )
        self._cid2 = canvas.mpl_connect(
            "button_press_event",
            lambda event: handler(event, hlines, ax, canvas),
        )

    def _crosshair_motion(
        self,
        event: MouseEvent,
        hlines: List[mpl.lines.Line2D],
        ax: plt.Axes,
        canvas: Any,
    ) -> None:
        if (
            event.inaxes == ax
            and event.button is None
            and event.xdata is not None
            and event.ydata is not None
        ):
            hlines[0].set_data([event.xdata, event.xdata], ax.get_ylim())
            hlines[1].set_data(ax.get_xlim(), [event.ydata, event.ydata])
            canvas.draw_idle()

    def _click_background_press(
        self,
        event: MouseEvent,
        hlines: List[mpl.lines.Line2D],
        ax: plt.Axes,
        canvas: Any,
    ) -> None:
        if (
            event.inaxes != ax
            or event.button != 1
            or event.xdata is None
            or event.ydata is None
        ):
            return
        half_w = self.noise_w_spin.value() // 2
        half_h = self.noise_h_spin.value() // 2
        cx, cy = canvas_xy_to_pixel(
            float(event.xdata),
            float(event.ydata),
            self.datastack.width,
            self.datastack.height,
            figure_rotation=self._canvas_fig_rotation(ax),
        )
        x1, x2 = max(0, cx - half_w), min(self.datastack.width, cx + half_w)
        y1, y2 = max(0, cy - half_h), min(self.datastack.height, cy + half_h)
        patch = self.datastack.intensity[y1:y2, x1:x2]
        if patch.size > 0:
            self.removed_intensity = int(
                np.mean(patch) / self.stack.nangle * self.noise_factor_spin.value()
            )
            self.intensity_removal_label.setText(
                f"Removed intensity value = {self.removed_intensity}"
            )
        self._crosshair_canvas = None
        self._crosshair_lines = []
        self._disconnect_canvas_cids(canvas)
        for line in hlines:
            try:
                line.remove()
            except (ValueError, NotImplementedError, RuntimeError):
                pass
        canvas.draw_idle()

    def show_individual_fit_callback(self) -> None:
        if (
            self.method_combo.currentText().startswith("4POLAR")
            or not hasattr(self, "datastack")
        ):
            return
        target_fig = None
        for fig in self._all_output_figures():
            title = self._figure_title(fig)
            if (
                getattr(fig, "var", None) == "Rho"
                and getattr(fig, "type", None) == "Composite"
                and self.datastack.stem in title
                and fig.axes
            ):
                target_fig = fig
                break
        if target_fig is not None:
            mgr = getattr(getattr(target_fig, "canvas", None), "manager", None)
            undocked_win = getattr(target_fig, "_undocked_window", None)
            if mgr is not None and getattr(mgr, "window", None) is not None:
                plt.figure(target_fig.number)
                mgr.window.raise_()
                mgr.window.activateWindow()
            elif undocked_win is not None:
                undocked_win.raise_()
                undocked_win.activateWindow()
            elif self.docked_figures_widget is not None:
                self.tabs.setCurrentWidget(self.docked_figures_widget)
            self.click_callback(
                target_fig.axes[0], target_fig.canvas, "individual fit"
            )
        else:
            prompt_action(
                self,
                "Open a Rho Composite figure first to plot individual fits.",
                ("OK",),
                pixmap=self.icons.pixmap("query_stats", color=ORANGE[0], size=32),
            )

    def _individual_fit_press(
        self,
        event: MouseEvent,
        hlines: List[mpl.lines.Line2D],
        ax: plt.Axes,
        canvas: Any,
    ) -> None:
        if event.inaxes != ax:
            return
        if event.button == 1 and event.xdata is not None and event.ydata is not None:
            fig_rot = float(self.figure_rotation_spin.value())
            ix, iy = canvas_xy_to_pixel(
                float(event.xdata),
                float(event.ydata),
                self.datastack.width,
                self.datastack.height,
                figure_rotation=fig_rot,
            )
            if (
                0 <= iy < self.datastack.height
                and 0 <= ix < self.datastack.width
                and np.isfinite(self.datastack.vars[0].values[iy, ix])
            ):
                plot_individual_fit(
                    self.datastack,
                    ix,
                    iy,
                    polar_dir=self.polar_dir_value,
                    offset_angle=float(self.offset_angle_spin.value()),
                    figure_rotation=fig_rot,
                )
        self._crosshair_canvas = None
        self._crosshair_lines = []
        self._disconnect_canvas_cids(canvas)
        for line in hlines:
            try:
                line.remove()
            except (ValueError, NotImplementedError, RuntimeError):
                pass
        canvas.draw_idle()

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
        if self._live_fit_last_click is not None and self._live_fit_last_click[0] in fig_ax_ids:
            self._live_fit_last_click = None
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
                    parent=self,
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
                parent=self,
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
            self._hide_live_inspector_crosshair(ax)
            return
        x_disp, y_disp = float(event.xdata), float(event.ydata)
        self._update_live_inspector_crosshair(ax, x_disp, y_disp, locked=False)
        cursor_xy, data = self._extract_hover_modulation(x_disp, y_disp)
        self._live_fit_inspector.update_pixel(data, cursor_xy=cursor_xy)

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
        if self._live_fit_inspector.is_locked and (now - self._live_fit_locked_at) < 0.35:
            return

        self._live_fit_last_click = (id(ax), now, x_disp, y_disp)
        if self._live_fit_inspector.is_locked:
            cursor_xy, data = self._extract_hover_modulation(x_disp, y_disp)
            self._live_fit_inspector.lock_switch.setChecked(False)
            self._update_live_inspector_crosshair(ax, x_disp, y_disp, locked=False)
            self._live_fit_inspector.update_pixel(
                data, cursor_xy=cursor_xy, force=True
            )

    # ------------------------------------------------------------------
    # Mask Export, Data Merging, Analysis & Output
    # ------------------------------------------------------------------

    def export_mask(self) -> None:
        if not hasattr(self, "datastack"):
            return
        choice = prompt_action(
            self,
            message=(
                "Select output mask type:\n\n"
                "• ROI: export ROIs as segmentation mask\n"
                "• Intensity: export intensity-thresholded mask\n"
                "• ROI \u00D7 Intensity: export thresholded ROIs\n\n"
                "(Exports one mask per ROI when 'per ROI' is checked)"
            ),
            button_labels=("ROI", "Intensity", "ROI \u00D7 Intensity", "Cancel"),
            title="Export Mask",
            pixmap=self.icons.pixmap("open_in_new", color=ORANGE[0], size=34),
            primary_label="",
            button_icons={
                "ROI": self.icons.get("roi", size=18),
                "Intensity": self.icons.get("threshold", size=18),
                "ROI \u00D7 Intensity": self.icons.get("mask", size=18),
                "Cancel": self.icons.get("close", size=18),
            },
        )
        if not choice or choice == "Cancel":
            return

        ilow_val = self._current_ilow_float()
        per_roi = self.per_roi_check.isChecked()
        roi_map, _ = compute_roi_map(
            self.datastack, self.get_mask(self.datastack), ilow_val, per_roi
        )
        file = self.datastack.file
        int_mask = self.datastack.intensity >= ilow_val

        if choice == "ROI":
            if per_roi:
                for roi in self.datastack.rois:
                    m = get_slice_roi(roi_map, roi["indx"])
                    save_mask_png(
                        (255 * m).astype(np.uint8),
                        file.with_name(f"{file.stem}_roi{roi['indx']}"),
                    )
            else:
                m = get_slice_roi(roi_map, None)
                save_mask_png(
                    (255 * m).astype(np.uint8), file.with_name(f"{file.stem}_roi")
                )
        elif choice == "Intensity":
            save_mask_png(
                (255 * int_mask).astype(np.uint8),
                file.with_name(f"{file.stem}_intensity"),
            )
        elif choice == "ROI \u00D7 Intensity":
            if per_roi:
                for roi in self.datastack.rois:
                    m = get_slice_roi(roi_map, roi["indx"]) & int_mask
                    save_mask_png(
                        (255 * m).astype(np.uint8),
                        file.with_name(f"{file.stem}_roi{roi['indx']}_intensity"),
                    )
            else:
                m = get_slice_roi(roi_map, None) & int_mask
                save_mask_png(
                    (255 * m).astype(np.uint8),
                    file.with_name(f"{file.stem}_roi_intensity"),
                )

    def merge_histos(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, "Select Directory to Merge", str(self.initial_dir())
        )
        if not selected or not Path(selected).exists():
            return
        folder = Path(selected)
        merged_data: Dict[str, np.ndarray] = {}
        active_vars: List[str] = []

        if self.extension_checks[1].isChecked():
            mat_data, mat_vars = merge_mat_files(
                folder, self.method_combo.currentText()
            )
            merged_data.update(mat_data)
            for v in mat_vars:
                if v not in active_vars:
                    active_vars.append(v)

        if self.extension_checks[0].isChecked():
            csv_data, csv_vars = merge_csv_files(folder)
            merged_data.update(csv_data)
            for v in csv_vars:
                if v not in active_vars:
                    active_vars.append(v)

        if self.show_checks[2].isChecked() or self.save_checks[2].isChecked():
            opts = self._current_plot_options()
            for var_name in active_vars:
                if var_name not in merged_data:
                    continue
                var_obj = Variable(var_name, values=merged_data[var_name])
                if 0 <= var_obj.indx < len(self.variable_checks):
                    display, vmin, vmax = self.get_variable(var_obj.indx)
                else:
                    finite_vals = var_obj.values[np.isfinite(var_obj.values)]
                    if finite_vals.size == 0:
                        continue
                    display = True
                    vmin, vmax = float(np.amin(finite_vals)), float(np.amax(finite_vals))
                if not display:
                    continue
                for htype in var_obj.type_histo:
                    fig = plt.figure(figsize=opts.figsize)
                    try:
                        fig.type = "Histogram"  # type: ignore[attr-defined]
                        fig.var = var_obj.name  # type: ignore[attr-defined]
                        if fig.canvas.manager is not None:
                            fig.canvas.manager.set_window_title(
                                f"{var_obj.name} Concatenated Histogram"
                            )
                        var_obj.histo(
                            htype=htype,
                            vmin=vmin,
                            vmax=vmax,
                            colorblind=opts.colorblind,
                            rotation=opts.figure_rotation,
                            nbins=opts.nbins,
                        )
                        apply_figure_theme(fig, self.theme_mode)
                        if self.save_checks[2].isChecked():
                            suffix = "(0-90)" if htype == "polar3" else ""
                            out_path = (
                                folder
                                / f"{folder.stem}_ConcatHisto{suffix}{var_obj.name}{opts.figure_extension}"
                            )
                            save_figure(fig, out_path, opts.figure_extension)
                    finally:
                        if not self.show_checks[2].isChecked():
                            plt.close(fig)

        if not active_vars:
            prompt_action(
                self,
                "No compatible .mat or .csv data files were found in the selected folder.\n"
                "Make sure Data (.csv) or Data (.mat) is checked under Export.",
                ("OK",),
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )

    def per_roi_callback(self) -> None:
        if not hasattr(self, "datastack") or len(self.datastack.rois) < 2:
            return
        redraw = False
        for mgr in list(_pylab_helpers.Gcf.get_all_fig_managers()):
            if getattr(mgr, "canvas", None) is None:
                continue
            fig = mgr.canvas.figure
            title = self._figure_title(fig)
            if (
                getattr(fig, "type", None) == "Histogram"
                and self.datastack.stem in title
            ):
                plt.close(fig)
                redraw = True
        if self.docked_figures_widget is not None:
            for fig in list(self.docked_figures_widget.figures):
                title = self._figure_title(fig)
                if (
                    getattr(fig, "type", None) == "Histogram"
                    and self.datastack.stem in title
                ):
                    self.docked_figures_widget.remove_figure(fig)
                    redraw = True
        for win in list(self._undocked_figure_windows):
            fig = win.figure
            title = self._figure_title(fig)
            if (
                getattr(fig, "type", None) == "Histogram"
                and self.datastack.stem in title
            ):
                win.close()
                redraw = True
        if redraw:
            roi_map, _ = compute_roi_map(
                self.datastack,
                self.get_mask(self.datastack),
                self._current_ilow_float(),
                self.per_roi_check.isChecked(),
            )
            self.save_checks[2].setChecked(False)
            opts = self._current_plot_options()
            for var in self.datastack.vars:
                self._plot_histos_for_var(var, self.datastack, roi_map, opts)

    def _build_batch_config(self, *, is_folder_batch: bool) -> BatchJobConfig:
        params = self.current_analysis_params()
        has_edges = hasattr(self, "edge_contours") and self._edge_tab_widget is not None
        calibration = (
            copy.deepcopy(self.CD)
            if params.method in ("1PF", "4POLAR 2D", "4POLAR 3D")
            else None
        )
        reg_copy = copy.deepcopy(self.registration) if self.registration else None
        edge_mask_copy = (
            self.edge_mask.copy()
            if has_edges and getattr(self, "edge_mask", None) is not None
            else None
        )
        return BatchJobConfig(
            params=params,
            analysis_option=self.option_combo.currentText(),
            manual_dark=self.dark_switch.isChecked(),
            per_roi=self.per_roi_check.isChecked(),
            calibration=calibration,
            registration=reg_copy,
            polar_order_indices=self.dict_polar.get(self.polar_combo.currentText()),
            mask_folder=getattr(self, "maskfolder", None),
            mask_file=getattr(self, "maskfile", None),
            roi_folder=getattr(self, "roifolder", None),
            roi_file=getattr(self, "roifile", None),
            edge_method=getattr(self, "edge_method", None) if has_edges else None,
            edge_mask=edge_mask_copy,
            canny_low=float(self.canny_low_spin.value()) if has_edges else 60.0,
            canny_high=float(self.canny_high_spin.value()) if has_edges else 100.0,
            canny_min_length=int(self.canny_len_spin.value()) if has_edges else 100,
            canny_window=int(self.canny_smooth_spin.value()) if has_edges else 20,
            layer_distance=int(self.layer_dist_spin.value()) if has_edges else 0,
            layer_width=int(self.layer_width_spin.value()) if has_edges else 10,
            save_csv=self.extension_checks[0].isChecked(),
            save_mat=self.extension_checks[1].isChecked(),
            save_excel=self.extension_checks[2].isChecked(),
            save_gif=self.extension_checks[3].isChecked(),
            is_folder_batch=is_folder_batch,
            gif_contrast=max(0.01, self.contrast_intensity_slider.value() / 100.0),
            crop_limits=self.crop_limits,
            auto_threshold_method=None,
        )

    def _set_analysis_running_ui(self, running: bool, total: int = 1) -> None:
        if running:
            self.analysis_button.setProperty("variant", "primary-danger")
            self.analysis_button.setIcon(
                self.icons.get(
                    "stop",
                    color="#FFFFFF",
                    size=18,
                    pad_right=max(0, ICON_TEXT_GAP_PX - 2),
                )
            )
            self.analysis_button.setText("Cancel Analysis")
            if hasattr(self, "mini_analysis_btn"):
                self.mini_analysis_btn.setProperty("variant", "tool-danger-filled")
                self.mini_analysis_btn.setIcon(
                    self.icons.get("stop", color="#FFFFFF", size=18)
                )
                self.mini_analysis_btn.setToolTip("Cancel Analysis")
            self.batch_progress.setRange(0, max(1, total))
            self.batch_progress.setValue(0)
            self.batch_progress.setVisible(True)
            self.cancel_batch_button.setEnabled(True)
            self.cancel_batch_button.setVisible(True)
        else:
            self.analysis_button.setProperty("variant", "primary")
            self.analysis_button.setIcon(
                self.icons.get(
                    "play",
                    color="#FFFFFF",
                    size=18,
                    pad_right=max(0, ICON_TEXT_GAP_PX - 2),
                )
            )
            self.analysis_button.setText("Run Analysis")
            self.analysis_button.setEnabled(True)
            if hasattr(self, "mini_analysis_btn"):
                self.mini_analysis_btn.setProperty("variant", "tool-primary")
                self.mini_analysis_btn.setIcon(
                    self.icons.get("play", color="#FFFFFF", size=18)
                )
                self.mini_analysis_btn.setToolTip(
                    f"Run Analysis ({format_shortcut('Ctrl+R')})"
                )
                self.mini_analysis_btn.setEnabled(True)
            self.batch_progress.setVisible(False)
            self.cancel_batch_button.setVisible(False)
        self.method_combo.setEnabled(not running)
        if hasattr(self, "mini_method_btn"):
            self.mini_method_btn.setEnabled(not running)
        self.analysis_button.style().unpolish(self.analysis_button)
        self.analysis_button.style().polish(self.analysis_button)
        if hasattr(self, "mini_analysis_btn"):
            self.mini_analysis_btn.style().unpolish(self.mini_analysis_btn)
            self.mini_analysis_btn.style().polish(self.mini_analysis_btn)
            mini_h = (
                self.mini_roi_mgr_btn.height()
                if hasattr(self, "mini_roi_mgr_btn") and self.mini_roi_mgr_btn.height() > 0
                else 32
            )
            self.mini_analysis_btn.setFixedSize(42, mini_h)

    def cancel_analysis(self) -> None:
        """Request cooperative cancellation of the active background analysis or optimization job."""
        if self._worker_is_running(self._analysis_worker):
            self._analysis_worker.cancel()  # type: ignore[union-attr]
            self.cancel_batch_button.setEnabled(False)
            self.analysis_button.setEnabled(False)
            self.analysis_button.setText("Cancelling...")
            if hasattr(self, "mini_analysis_btn"):
                self.mini_analysis_btn.setEnabled(False)
                self.mini_analysis_btn.setToolTip("Cancelling analysis...")
            self._update_status_bar("Cancelling analysis after current stack...")
        elif self._worker_is_running(self._reg_worker):
            self._reg_worker.cancel()  # type: ignore[union-attr]
            self.cancel_batch_button.setEnabled(False)
            self._update_status_bar("Stopping registration optimization...")

    def analysis_callback(self) -> None:
        if self._worker_is_running(self._analysis_worker):
            self.cancel_analysis()
            return
        if self._worker_is_running(self._reg_worker):
            return
        if not self._require_4polar_registration(
            "4POLAR analysis requires a registration before running analysis."
        ):
            return
        if not hasattr(self, "stack"):
            return

        is_folder = self.open_mode == "Open folder" and bool(self.filelist)
        if not is_folder and self.open_mode != "Open file":
            return

        self._batch_errors = []
        self._batch_is_folder = is_folder
        self.tabs.setCurrentIndex(0)

        config = self._build_batch_config(is_folder_batch=is_folder)
        if is_folder:
            files = list(self.filelist)
            missing_matches = validate_batch_matching_files(files, config)
            if missing_matches:
                preview = "\n".join(f"• {msg}" for msg in missing_matches[:8])
                if len(missing_matches) > 8:
                    preview += f"\n… and {len(missing_matches) - 8} more."
                prompt_action(
                    self,
                    message=(
                        "Batch analysis requires matching filenames when using a folder of "
                        "multiple masks or ROI files:\n\n"
                        f"{preview}\n\n"
                        "Rename the mask/ROI files to match each TIFF stack name, "
                        "or select a single mask/ROI file to apply to all stacks."
                    ),
                    button_labels=("OK",),
                    title="Missing Matching Mask / ROI Files",
                    pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=34),
                )
                return
            self._analysis_worker = BatchAnalysisWorker(
                files, config, parent=self
            )
        else:
            files = [self.stack.file]
            stack_copy, rois_copy, mask_copy, contours_copy = clone_preloaded_inputs(
                self.stack,
                self.datastack.rois,
                self.get_mask(self.datastack),
                getattr(self, "edge_contours", None),
            )
            if not rois_copy:
                self.per_roi_check.setChecked(False)
            self._analysis_worker = BatchAnalysisWorker(
                files,
                config,
                preloaded_stack=stack_copy,
                preloaded_rois=rois_copy,
                preloaded_mask=mask_copy,
                preloaded_contours=contours_copy,
                parent=self,
            )

        self._analysis_worker.progress.connect(self._on_analysis_progress)
        self._analysis_worker.stack_processed.connect(self._on_stack_processed)
        self._analysis_worker.stack_failed.connect(self._on_stack_failed)
        self._analysis_worker.finished_batch.connect(self._on_analysis_finished)
        self._analysis_worker.finished.connect(self._analysis_worker.deleteLater)

        self._set_analysis_running_ui(True, total=len(files))
        self._analysis_worker.start()

    def _on_analysis_progress(
        self, current: int, total: int, message: str
    ) -> None:
        self.batch_progress.setRange(0, max(1, total))
        self.batch_progress.setValue(current)
        self._update_status_bar(message, timeout_ms=0)

    def _on_stack_processed(self, result: ProcessedStackResult) -> None:
        self.datastack = result.datastack
        self._sync_roi_manager_context()
        if self.crop_window is not None:
            self.crop_window.sync_to_image_size(
                reset_values=(self.crop_limits is None)
            )
        if self.dock_results_checkbox.isChecked():
            self._sync_results_tab(True)
            if self.summary_table_widget is not None:
                summary_params = result.params or self.current_analysis_params()
                headers, rows = build_summary_rows(
                    result.datastack,
                    result.roi_map,
                    summary_params,
                    per_roi=result.per_roi,
                )
                self.summary_table_widget.append_results(headers, rows)
        self._plot_all_outputs(
            result.datastack,
            result.roi_map,
            edge_contours=result.edge_contours,
        )

    def _on_stack_failed(self, filename: str, error_msg: str) -> None:
        self._batch_errors.append(f"{filename}: {error_msg}")
        self._update_status_bar(f"Error analyzing {filename}: {error_msg}")

    def _on_analysis_finished(
        self, completed: int, total: int, cancelled: bool
    ) -> None:
        self._analysis_worker = None
        self._set_analysis_running_ui(False)

        if self._batch_is_folder and self.filelist:
            self.open_file(self.filelist[0])
            self.initialize()

        if cancelled:
            msg = f"Analysis cancelled ({completed} of {total} stacks completed)."
            self._update_status_bar(msg)
            prompt_action(
                self,
                message=msg,
                button_labels=("OK",),
                title="Analysis Cancelled",
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )
            return

        if self._batch_errors:
            err_preview = "\n".join(self._batch_errors[:5])
            prompt_action(
                self,
                message=(
                    f"Completed {completed}/{total} stacks with errors:\n\n{err_preview}"
                ),
                button_labels=("OK",),
                title="Analysis Completed with Errors",
                pixmap=self.icons.pixmap("blur_circular", color=ORANGE[0], size=32),
            )
        elif self._batch_is_folder:
            self._update_status_bar(f"Completed batch analysis of {total} stacks.")
            prompt_action(
                self,
                message=f"Finished analyzing all {total} stacks.",
                button_labels=("OK",),
                title="Batch Complete",
                pixmap=self.icons.pixmap("check_circle", color=ORANGE[0], size=34),
            )
        else:
            self._update_status_bar(f"Analysis complete for {self.datastack.name}.")

    def analyze_stack(
        self, datastack: DataStack, for_calib: bool = False
    ) -> Optional[List[List[Any]]]:
        if not datastack.rois:
            self.per_roi_check.setChecked(False)
        params = self.current_analysis_params()
        roi_map, mask = compute_roi_map(
            datastack,
            self.get_mask(datastack),
            params.ilow,
            self.per_roi_check.isChecked(),
        )
        datastack.dark = params.dark
        datastack.method = params.method

        field = np.maximum(
            self.stack.values.astype(float) - (params.dark + params.removed_intensity),
            0.0,
        )
        if params.method == "CARS":
            field = np.sqrt(field)
        elif params.method.startswith("4POLAR"):
            field[[1, 2]] = field[[2, 1]]

        calibration = (
            self.CD
            if params.method in ("1PF", "4POLAR 2D", "4POLAR 3D")
            else None
        )
        field = bin_field(field, (params.bin_width, params.bin_height))

        edge_contours_map: Optional[np.ndarray] = None
        if hasattr(self, "edge_contours"):
            edge_contours_map, datastack.xct, datastack.yct = (
                compute_contour_orientation_map(
                    self.edge_contours,
                    (self.stack.height, self.stack.width),
                    distance=int(self.layer_dist_spin.value()),
                    layer_width=int(self.layer_width_spin.value()),
                )
            )

        global_mask = np.any(mask, axis=0) if mask.ndim == 3 else mask
        datastack = compute_fields(
            field,
            datastack,
            global_mask,
            method=params.method,
            polar_dir=params.polar_dir,
            offset_angle=params.offset_angle,
            calibration=calibration,
            edge_contours=edge_contours_map,
            reference_angle=params.reference_angle,
            rotation=params.stick_rotation,
            for_calib=for_calib,
        )

        if for_calib:
            if self.per_roi_check.isChecked():
                return [
                    compute_statistics_row(
                        datastack, roi_map, params, roi=roi, simplify=True
                    )[0]
                    for roi in datastack.rois
                    if roi.get("select")
                ]
            return [
                compute_statistics_row(
                    datastack, roi_map, params, roi=None, simplify=True
                )[0]
            ]

        self._plot_all_outputs(datastack, roi_map)
        self._save_all_outputs(datastack, roi_map, params)
        return None

    def _plot_histos_for_var(
        self,
        var: Variable,
        datastack: DataStack,
        roi_map: np.ndarray,
        options: PlotOptions,
    ) -> None:
        display, vmin, vmax = self.get_variable(var.indx)
        if not display:
            return
        show_ui = self.show_checks[2].isChecked()
        save_disk = self.save_checks[2].isChecked()
        docked = self.dock_figures_checkbox.isChecked()
        created: List[Tuple[Any, str]] = []
        if self.per_roi_check.isChecked():
            for roi in datastack.rois:
                if roi.get("select"):
                    created.extend(
                        plot_histogram(
                            var,
                            datastack,
                            roi_map,
                            vmin,
                            vmax,
                            options,
                            show_ui=show_ui,
                            save_to_disk=save_disk,
                            roi=roi,
                            docked=docked,
                        )
                    )
        else:
            created.extend(
                plot_histogram(
                    var,
                    datastack,
                    roi_map,
                    vmin,
                    vmax,
                    options,
                    show_ui=show_ui,
                    save_to_disk=save_disk,
                    roi=None,
                    docked=docked,
                )
            )
        if created and self.docked_figures_widget is not None:
            for fig, title in created:
                self.docked_figures_widget.add_figure(fig, title)

    def _plot_all_outputs(
        self,
        datastack: DataStack,
        roi_map: np.ndarray,
        *,
        edge_contours: Optional[List[np.ndarray]] = None,
    ) -> None:
        opts = self._current_plot_options()
        docked = self.dock_figures_checkbox.isChecked()
        if docked:
            self._sync_figures_tab(True)
        contours_to_plot = (
            edge_contours
            if edge_contours is not None
            else getattr(self, "edge_contours", None)
        )
        added_docked = 0
        res_int = plot_intensity(
            datastack,
            opts,
            show_ui=self.show_checks[3].isChecked(),
            save_to_disk=self.save_checks[3].isChecked(),
            edge_contours=contours_to_plot,
            docked=docked,
            link_manager=self.figure_links,
        )
        if res_int is not None and self.docked_figures_widget is not None:
            self.docked_figures_widget.add_figure(*res_int)
            added_docked += 1
        for var in datastack.vars:
            display, vmin, vmax = self.get_variable(var.indx)
            if not display:
                continue
            res_comp = plot_composite(
                var,
                datastack,
                vmin,
                vmax,
                opts,
                show_ui=self.show_checks[0].isChecked(),
                save_to_disk=self.save_checks[0].isChecked(),
                docked=docked,
                link_manager=self.figure_links,
            )
            if res_comp is not None and self.docked_figures_widget is not None:
                self.docked_figures_widget.add_figure(*res_comp)
                added_docked += 1
            res_sticks = plot_sticks(
                var,
                datastack,
                vmin,
                vmax,
                opts,
                show_ui=self.show_checks[1].isChecked(),
                save_to_disk=self.save_checks[1].isChecked(),
                docked=docked,
                link_manager=self.figure_links,
            )
            if res_sticks is not None and self.docked_figures_widget is not None:
                self.docked_figures_widget.add_figure(*res_sticks)
                added_docked += 1
            self._plot_histos_for_var(var, datastack, roi_map, opts)
        if (
            added_docked
            and not self._batch_is_folder
            and self.docked_figures_widget is not None
        ):
            self.tabs.setCurrentWidget(self.docked_figures_widget)
        if (
            self._live_fit_inspector is not None
            and self._live_fit_inspector.isVisible()
        ):
            self._attach_live_inspector_hooks()
            self._update_status_bar()

    def _save_all_outputs(
        self,
        datastack: DataStack,
        roi_map: np.ndarray,
        params: AnalysisParams,
    ) -> None:
        has_edges = hasattr(self, "edge_contours")
        save_csv_flag = self.extension_checks[0].isChecked()
        save_mat_flag = self.extension_checks[1].isChecked()
        per_roi = self.per_roi_check.isChecked()

        if per_roi:
            for roi in datastack.rois:
                if roi.get("select"):
                    if save_mat_flag:
                        save_stack_mat(
                            datastack,
                            roi_map,
                            params.method,
                            has_edge_contours=has_edges,
                            roi=roi,
                        )
                    if save_csv_flag:
                        save_stack_csv(
                            datastack,
                            roi_map,
                            params.method,
                            has_edge_contours=has_edges,
                            roi=roi,
                        )
        else:
            if save_mat_flag:
                save_stack_mat(
                    datastack,
                    roi_map,
                    params.method,
                    has_edge_contours=has_edges,
                    roi=None,
                )
            if save_csv_flag:
                save_stack_csv(
                    datastack,
                    roi_map,
                    params.method,
                    has_edge_contours=has_edges,
                    roi=None,
                )

        if self.extension_checks[2].isChecked():
            suffix = "_Stats_c.xlsx" if has_edges else "_Stats.xlsx"
            if self.filelist:
                excel_file = self.stack.folder / f"{self.stack.folder.stem}{suffix}"
                title = self.stack.folder.stem
            else:
                excel_file = self.stack.file.with_name(f"{self.stack.stem}{suffix}")
                title = self.stack.stem
            append_stats_excel(
                excel_file,
                title,
                datastack,
                roi_map,
                params,
                per_roi=per_roi,
            )

        if self.extension_checks[3].isChecked():
            save_stack_gif(
                self.stack,
                contrast=max(0.01, self.contrast_intensity_slider.value() / 100.0),
                rotation=float(self.figure_rotation_spin.value()),
                xylim=self.crop_limits,
            )

    def _focus_is_editable_input(self) -> bool:
        focused = QApplication.focusWidget()
        return isinstance(
            focused, (QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit)
        )

    def step_stack_slice(self, delta: int) -> None:
        """Step the stack slice slider forward or backward by ``delta``."""
        if not self.stack_slider.isEnabled():
            return
        new_val = max(
            self.stack_slider.minimum(),
            min(self.stack_slider.maximum(), self.stack_slider.value() + delta),
        )
        if new_val != self.stack_slider.value():
            self.stack_slider.setValue(new_val)

    def keyPressEvent(self, event: Any) -> None:
        key = event.key()
        if self._adding_roi:
            if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
                self._undo_last_roi_vertex()
                event.accept()
                return
            if key == Qt.Key.Key_Escape:
                self._cancel_roi_drawing()
                event.accept()
                return
            if key in (Qt.Key.Key_BracketLeft, Qt.Key.Key_Q):
                step = 1.0 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 5.0
                self._nudge_draw_angle(step)
                event.accept()
                return
            if key in (Qt.Key.Key_BracketRight, Qt.Key.Key_E):
                step = 1.0 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 5.0
                self._nudge_draw_angle(-step)
                event.accept()
                return
        if self._direct_drag_idx is not None and key == Qt.Key.Key_Escape:
            self._cancel_direct_drag()
            event.accept()
            return
        if self._computing_angle and key == Qt.Key.Key_Escape:
            self._deactivate_angle_tool()
            event.accept()
            return
        if (
            self._crosshair_canvas is not None or self._crosshair_lines
        ) and key == Qt.Key.Key_Escape:
            self._cancel_crosshair()
            event.accept()
            return
        if not self._focus_is_editable_input():
            if key == Qt.Key.Key_Left:
                self.step_stack_slice(-1)
                event.accept()
                return
            if key == Qt.Key.Key_Right:
                self.step_stack_slice(1)
                event.accept()
                return
        super().keyPressEvent(event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._update_thrsh_slider_widths()
        if hasattr(self, "_drop_overlay") and self._drop_overlay.isVisible():
            self._show_drop_overlay()

    def closeEvent(self, event: Any) -> None:
        if hasattr(self, "_status_reset_timer"):
            self._status_reset_timer.stop()
        if self.calib_window is not None:
            self.calib_window.close()
            self.calib_window = None
        if self.roi_manager is not None:
            self.roi_manager.close()
            self.roi_manager = None
        if self.crop_window is not None:
            self.crop_window.close()
            self.crop_window = None
        if self._reg_quality_dialog is not None:
            self._reg_quality_dialog.blockSignals(True)
            self._reg_quality_dialog.close()
            self._reg_quality_dialog = None
        if self._colorbar_dialog is not None:
            self._colorbar_dialog.close_colorbar_windows()
            self._colorbar_dialog.close()
            self._colorbar_dialog = None
        if self._edge_undocked_window is not None:
            edge_win = self._edge_undocked_window
            self._edge_undocked_window = None
            edge_win._redocking = True  # type: ignore[attr-defined]
            edge_win.close()
        for win in list(self._undocked_figure_windows):
            try:
                win.close()
            except RuntimeError:
                pass
        self._undocked_figure_windows.clear()
        self._detach_live_inspector_hooks()
        if self._live_fit_inspector is not None:
            self._live_fit_inspector.blockSignals(True)
            self._live_fit_inspector.close()
            self._live_fit_inspector = None
        for worker_attr in ("_analysis_worker", "_reg_worker"):
            worker = getattr(self, worker_attr, None)
            setattr(self, worker_attr, None)
            if self._worker_is_running(worker):
                try:
                    worker.cancel()
                    if not worker.wait(5000):
                        worker.wait()
                except RuntimeError:
                    pass
        self._save_settings()
        plt.close("all")
        super().closeEvent(event)


def main() -> None:
    """Launch the PyPOLAR PySide6 desktop application."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    configure_windows_app_id()
    _configure_matplotlib()

    if QApplication.instance() is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PyPOLAR")
    app.setApplicationVersion(__version__)
    font_family = load_bundled_fonts()
    initial_theme = detect_desktop_theme_mode()
    apply_theme(app, font_family=font_family, theme_mode=initial_theme)

    window = Polarimetry(
        font_family=font_family, initial_theme_mode=initial_theme
    )
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
