"""Persistent application preferences and recent-files management backed by ``QSettings``."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from pypolar.config import DEFAULT_WINDOW_SIZE, POLARIMETRY_METHODS
from pypolar.core.thresholding import AUTO_THRESHOLD_METHODS
from pypolar.theme import VALID_THEME_MODES, normalize_theme_mode

logger = logging.getLogger(__name__)

SETTINGS_ORG = "CNRS-Fresnel"
SETTINGS_APP = "PyPOLAR"
MAX_RECENT_ITEMS = 10

VALID_FIGURE_EXTENSIONS: Tuple[str, ...] = (
    ".pdf",
    ".png",
    ".jpeg",
    ".tif",
    ".tif (ImageJ)",
    ".pyfig",
)
VALID_ROI_SHAPES: Tuple[str, ...] = (
    "Polygon / Freeform",
    "Rectangle",
    "Ellipse",
)
VALID_SCALE_BAR_LOCATIONS: Tuple[str, ...] = (
    "lower right",
    "lower left",
    "upper right",
    "upper left",
)


def update_recent_paths(
    existing: Sequence[str],
    new_path: Path,
    *,
    max_items: int = MAX_RECENT_ITEMS,
) -> List[str]:
    """Prepend ``new_path`` to ``existing``, deduplicating and capping at ``max_items``."""
    normalized = str(Path(new_path))
    updated = [normalized] + [p for p in existing if p != normalized]
    return updated[: max(0, max_items)]


def prune_missing_paths(paths: Sequence[str]) -> List[str]:
    """Filter ``paths`` to those that currently exist on the local filesystem."""
    return [p for p in paths if p and Path(p).exists()]


def _to_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return default


def _to_int(value: Any, default: int, *, min_val: Optional[int] = None, max_val: Optional[int] = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if min_val is not None:
        parsed = max(min_val, parsed)
    if max_val is not None:
        parsed = min(max_val, parsed)
    return parsed


def _to_float(
    value: Any,
    default: float,
    *,
    min_val: Optional[float] = None,
    max_val: Optional[float] = None,
) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if min_val is not None:
        parsed = max(min_val, parsed)
    if max_val is not None:
        parsed = min(max_val, parsed)
    return parsed


def _to_bool_tuple(value: Any, length: int, default: Tuple[bool, ...]) -> Tuple[bool, ...]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return default
    if isinstance(value, (list, tuple)) and len(value) == length:
        return tuple(_to_bool(v, d) for v, d in zip(value, default))
    return default


def _to_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        if not value:
            return []
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed if item]
        except json.JSONDecodeError:
            return [value]
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if item]
    return []


@dataclass
class AppSettings:
    """Typed container for user preferences persisted across PyPOLAR sessions."""

    window_width: int = DEFAULT_WINDOW_SIZE[0]
    window_height: int = DEFAULT_WINDOW_SIZE[1]
    window_x: Optional[int] = None
    window_y: Optional[int] = None
    last_dir: str = ""
    method: str = "1PF"
    pixel_size: int = 0
    show_figures: Tuple[bool, bool, bool, bool] = (False, False, False, False)
    save_figures: Tuple[bool, bool, bool, bool] = (False, False, False, False)
    figure_extension: str = ".pdf"
    export_extensions: Tuple[bool, bool, bool, bool] = (False, False, False, False)
    per_roi: bool = False
    show_axes: bool = True
    show_colorbar: bool = True
    show_scale_bar: bool = False
    scale_bar_length_um: float = 0.0
    scale_bar_location: str = "lower right"
    scale_bar_color: str = "white"
    colorblind: bool = False
    link_figures: bool = True
    dock_results: bool = False
    dock_figures: bool = False
    stick_x: int = 1
    stick_y: int = 1
    histo_nbins: int = 60
    auto_threshold_method: str = "None"
    hist_log_scale: bool = True
    roi_shape: str = "Polygon / Freeform"
    theme_mode: str = "dark"
    recent_paths: List[str] = field(default_factory=list)

    def to_mapping(self) -> Dict[str, Any]:
        """Serialize settings into QSettings-friendly primitive key/value pairs."""
        return {
            "window/width": self.window_width,
            "window/height": self.window_height,
            "window/x": "" if self.window_x is None else self.window_x,
            "window/y": "" if self.window_y is None else self.window_y,
            "paths/last_dir": self.last_dir,
            "paths/recent": json.dumps(self.recent_paths[:MAX_RECENT_ITEMS]),
            "analysis/method": self.method,
            "analysis/pixel_size": self.pixel_size,
            "analysis/auto_threshold_method": self.auto_threshold_method,
            "analysis/hist_log_scale": self.hist_log_scale,
            "analysis/roi_shape": self.roi_shape,
            "appearance/theme_mode": self.theme_mode,
            "export/show_figures": json.dumps(list(self.show_figures)),
            "export/save_figures": json.dumps(list(self.save_figures)),
            "export/figure_extension": self.figure_extension,
            "export/extensions": json.dumps(list(self.export_extensions)),
            "export/per_roi": self.per_roi,
            "preferences/show_axes": self.show_axes,
            "preferences/show_colorbar": self.show_colorbar,
            "preferences/show_scale_bar": self.show_scale_bar,
            "preferences/scale_bar_length_um": self.scale_bar_length_um,
            "preferences/scale_bar_location": self.scale_bar_location,
            "preferences/scale_bar_color": self.scale_bar_color,
            "preferences/colorblind": self.colorblind,
            "preferences/link_figures": self.link_figures,
            "preferences/dock_results": self.dock_results,
            "preferences/dock_figures": self.dock_figures,
            "preferences/stick_x": self.stick_x,
            "preferences/stick_y": self.stick_y,
            "preferences/histo_nbins": self.histo_nbins,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> AppSettings:
        """Deserialize and validate settings from a key/value mapping."""
        defaults = cls()

        def _opt_int(key: str) -> Optional[int]:
            raw = data.get(key)
            if raw in (None, ""):
                return None
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None

        method = str(data.get("analysis/method", defaults.method))
        if method not in POLARIMETRY_METHODS:
            method = defaults.method

        fig_ext = str(data.get("export/figure_extension", defaults.figure_extension))
        if fig_ext not in VALID_FIGURE_EXTENSIONS:
            fig_ext = defaults.figure_extension

        valid_auto = ("None",) + AUTO_THRESHOLD_METHODS
        auto_thr = str(
            data.get(
                "analysis/auto_threshold_method", defaults.auto_threshold_method
            )
        )
        if auto_thr not in valid_auto:
            auto_thr = defaults.auto_threshold_method

        roi_shape = str(data.get("analysis/roi_shape", defaults.roi_shape))
        if roi_shape not in VALID_ROI_SHAPES:
            roi_shape = defaults.roi_shape

        raw_theme = str(data.get("appearance/theme_mode", defaults.theme_mode))
        theme_mode = (
            normalize_theme_mode(raw_theme)
            if raw_theme.strip().lower() in VALID_THEME_MODES
            else defaults.theme_mode
        )

        raw_sb_loc = str(
            data.get("preferences/scale_bar_location", defaults.scale_bar_location)
        ).strip().lower()
        scale_bar_location = (
            raw_sb_loc
            if raw_sb_loc in VALID_SCALE_BAR_LOCATIONS
            else defaults.scale_bar_location
        )
        raw_sb_color = str(
            data.get("preferences/scale_bar_color", defaults.scale_bar_color) or ""
        ).strip()
        scale_bar_color = raw_sb_color if raw_sb_color else defaults.scale_bar_color

        return cls(
            window_width=_to_int(
                data.get("window/width"), defaults.window_width, min_val=640
            ),
            window_height=_to_int(
                data.get("window/height"), defaults.window_height, min_val=480
            ),
            window_x=_opt_int("window/x"),
            window_y=_opt_int("window/y"),
            last_dir=str(data.get("paths/last_dir", "") or ""),
            method=method,
            pixel_size=_to_int(
                data.get("analysis/pixel_size"),
                defaults.pixel_size,
                min_val=0,
                max_val=10000,
            ),
            show_figures=_to_bool_tuple(
                data.get("export/show_figures"), 4, defaults.show_figures
            ),
            save_figures=_to_bool_tuple(
                data.get("export/save_figures"), 4, defaults.save_figures
            ),
            figure_extension=fig_ext,
            export_extensions=_to_bool_tuple(
                data.get("export/extensions"), 4, defaults.export_extensions
            ),
            per_roi=_to_bool(data.get("export/per_roi"), defaults.per_roi),
            show_axes=_to_bool(
                data.get("preferences/show_axes"), defaults.show_axes
            ),
            show_colorbar=_to_bool(
                data.get("preferences/show_colorbar"), defaults.show_colorbar
            ),
            show_scale_bar=_to_bool(
                data.get("preferences/show_scale_bar"), defaults.show_scale_bar
            ),
            scale_bar_length_um=_to_float(
                data.get("preferences/scale_bar_length_um"),
                defaults.scale_bar_length_um,
                min_val=0.0,
                max_val=10000.0,
            ),
            scale_bar_location=scale_bar_location,
            scale_bar_color=scale_bar_color,
            colorblind=_to_bool(
                data.get("preferences/colorblind"), defaults.colorblind
            ),
            link_figures=_to_bool(
                data.get("preferences/link_figures"), defaults.link_figures
            ),
            dock_results=_to_bool(
                data.get("preferences/dock_results"), defaults.dock_results
            ),
            dock_figures=_to_bool(
                data.get("preferences/dock_figures"), defaults.dock_figures
            ),
            stick_x=_to_int(
                data.get("preferences/stick_x"),
                defaults.stick_x,
                min_val=1,
                max_val=20,
            ),
            stick_y=_to_int(
                data.get("preferences/stick_y"),
                defaults.stick_y,
                min_val=1,
                max_val=20,
            ),
            histo_nbins=_to_int(
                data.get("preferences/histo_nbins"),
                defaults.histo_nbins,
                min_val=10,
                max_val=90,
            ),
            auto_threshold_method=auto_thr,
            hist_log_scale=_to_bool(
                data.get("analysis/hist_log_scale"), defaults.hist_log_scale
            ),
            roi_shape=roi_shape,
            theme_mode=theme_mode,
            recent_paths=_to_str_list(data.get("paths/recent"))[:MAX_RECENT_ITEMS],
        )


class SettingsStore:
    """Thin ``QSettings`` wrapper for loading and saving :class:`AppSettings`."""

    def __init__(
        self,
        organization: str = SETTINGS_ORG,
        application: str = SETTINGS_APP,
        *,
        backend: Any = None,
    ) -> None:
        self._org = organization
        self._app = application
        self._backend = backend

    def _qsettings(self) -> Any:
        if self._backend is not None:
            return self._backend
        from PySide6.QtCore import QSettings

        return QSettings(self._org, self._app)

    def load(self) -> AppSettings:
        """Load persisted preferences from ``QSettings`` (falling back to defaults)."""
        try:
            qs = self._qsettings()
            keys = AppSettings().to_mapping().keys()
            raw = {key: qs.value(key) for key in keys if qs.contains(key)}
            return AppSettings.from_mapping(raw)
        except Exception as exc:
            logger.warning("Could not load saved settings: %s", exc)
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        """Persist ``settings`` to ``QSettings``."""
        try:
            qs = self._qsettings()
            for key, value in settings.to_mapping().items():
                qs.setValue(key, value)
            qs.sync()
        except Exception as exc:
            logger.warning("Could not save settings: %s", exc)

    def save_recent_paths(self, paths: Sequence[str]) -> None:
        """Persist only the recent-files list immediately."""
        try:
            qs = self._qsettings()
            qs.setValue("paths/recent", json.dumps(list(paths[:MAX_RECENT_ITEMS])))
            qs.sync()
        except Exception as exc:
            logger.warning("Could not save recent paths: %s", exc)
