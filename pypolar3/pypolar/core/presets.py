"""Shareable JSON analysis parameters for reproducible PyPOLAR lab protocols."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from pypolar.config import POLARIMETRY_METHODS, __version__
from pypolar.core.analysis import AnalysisParams
from pypolar.core.thresholding import AUTO_THRESHOLD_METHODS

PRESET_SCHEMA_VERSION = 1


def _to_bool(val: Any, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    return default


def _to_float(val: Any, default: float) -> float:
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _to_int(
    val: Any,
    default: int,
    *,
    min_val: Optional[int] = None,
    max_val: Optional[int] = None,
) -> int:
    try:
        fval = float(val)
        if not math.isfinite(fval):
            return default
        parsed = int(fval)
    except (TypeError, ValueError, OverflowError):
        return default
    if min_val is not None:
        parsed = max(min_val, parsed)
    if max_val is not None:
        parsed = min(max_val, parsed)
    return parsed


def _to_bool4(val: Any, default: Tuple[bool, bool, bool, bool]) -> Tuple[bool, bool, bool, bool]:
    if isinstance(val, (list, tuple)) and len(val) == 4:
        return tuple(_to_bool(v, d) for v, d in zip(val, default))  # type: ignore[return-value]
    return default


@dataclass
class AnalysisPreset:
    """Complete, JSON-serializable experimental protocol for GUI and headless CLI runs."""

    name: str = "PyPOLAR Parameters"
    notes: str = ""
    method: str = "1PF"
    dark: float = 0.0
    manual_dark: bool = False
    removed_intensity: float = 0.0
    bin_width: int = 1
    bin_height: int = 1
    bin_filter: str = "box"
    poisson_irls: bool = False
    gain: float = 1.0
    polar_dir: str = "clockwise"
    offset_angle: float = 0.0
    manual_offset_angle: bool = False
    stick_rotation: float = 0.0
    figure_rotation: float = 0.0
    reference_angle: float = 0.0
    calibration_label: str = "no distortions"
    calibration_path: str = ""
    polar_order: str = ""
    registration_path: str = ""
    analysis_option: str = "Thresholding"
    ilow: float = 0.0
    auto_threshold_method: str = ""
    pixel_size: int = 0
    per_roi: bool = False
    edge_detection: bool = False
    canny_low: float = 60.0
    canny_high: float = 100.0
    canny_min_length: int = 100
    canny_window: int = 20
    layer_distance: int = 0
    layer_width: int = 10
    show_figures: Tuple[bool, bool, bool, bool] = (False, False, False, False)
    save_figures: Tuple[bool, bool, bool, bool] = (False, False, False, False)
    figure_extension: str = ".pdf"
    export_csv: bool = False
    export_mat: bool = False
    export_excel: bool = False
    export_gif: bool = False
    show_axes: bool = True
    show_colorbar: bool = True
    show_scale_bar: bool = False
    scale_bar_length_um: float = 0.0
    scale_bar_location: str = "lower right"
    scale_bar_color: str = "white"
    colorblind: bool = False
    stick_x: int = 1
    stick_y: int = 1
    histo_nbins: int = 60

    def to_dict(self) -> Dict[str, Any]:
        """Convert this preset into a clean, versioned JSON-ready dictionary."""
        payload = asdict(self)
        payload["show_figures"] = list(self.show_figures)
        payload["save_figures"] = list(self.save_figures)
        return {
            "schema_version": PRESET_SCHEMA_VERSION,
            "pypolar_version": __version__,
            **payload,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AnalysisPreset:
        """Parse and validate an :class:`AnalysisPreset` from a JSON dictionary."""
        d = cls()
        def _str(key: str, default: str) -> str:
            val = data.get(key, default)
            return default if val is None else str(val)

        method = _str("method", d.method)
        if method not in POLARIMETRY_METHODS:
            method = d.method

        polar_dir = _str("polar_dir", d.polar_dir).lower()
        if polar_dir not in ("clockwise", "counterclockwise"):
            polar_dir = d.polar_dir

        option = _str("analysis_option", d.analysis_option)
        if option not in ("Thresholding", "Mask", "ROI"):
            option = d.analysis_option

        auto_thrsh = _str("auto_threshold_method", d.auto_threshold_method).strip()
        if auto_thrsh:
            match = next(
                (m for m in AUTO_THRESHOLD_METHODS if m.lower() == auto_thrsh.lower()),
                "",
            )
            auto_thrsh = match

        sb_loc = _str("scale_bar_location", d.scale_bar_location).strip().lower()
        if sb_loc not in ("lower right", "lower left", "upper right", "upper left"):
            sb_loc = d.scale_bar_location
        sb_color = _str("scale_bar_color", d.scale_bar_color).strip() or d.scale_bar_color
        bin_filter = _str("bin_filter", d.bin_filter).strip().lower()
        if bin_filter not in ("box", "gaussian"):
            bin_filter = d.bin_filter
        gain_val = _to_float(data.get("gain"), d.gain)
        if gain_val <= 0.0:
            gain_val = d.gain

        return cls(
            name=_str("name", d.name),
            notes=_str("notes", d.notes),
            method=method,
            dark=_to_float(data.get("dark"), d.dark),
            manual_dark=_to_bool(data.get("manual_dark"), d.manual_dark),
            removed_intensity=_to_float(
                data.get("removed_intensity"), d.removed_intensity
            ),
            bin_width=_to_int(data.get("bin_width"), d.bin_width, min_val=1, max_val=20),
            bin_height=_to_int(
                data.get("bin_height"), d.bin_height, min_val=1, max_val=20
            ),
            bin_filter=bin_filter,
            poisson_irls=_to_bool(data.get("poisson_irls"), d.poisson_irls),
            gain=gain_val,
            polar_dir=polar_dir,
            offset_angle=_to_float(data.get("offset_angle"), d.offset_angle),
            manual_offset_angle=_to_bool(
                data.get("manual_offset_angle"), d.manual_offset_angle
            ),
            stick_rotation=_to_float(data.get("stick_rotation"), d.stick_rotation),
            figure_rotation=_to_float(data.get("figure_rotation"), d.figure_rotation),
            reference_angle=_to_float(data.get("reference_angle"), d.reference_angle),
            calibration_label=_str("calibration_label", d.calibration_label),
            calibration_path=_str("calibration_path", d.calibration_path),
            polar_order=_str("polar_order", d.polar_order),
            registration_path=_str("registration_path", d.registration_path),
            analysis_option=option,
            ilow=_to_float(data.get("ilow"), d.ilow),
            auto_threshold_method=auto_thrsh,
            pixel_size=_to_int(data.get("pixel_size"), d.pixel_size, min_val=0),
            per_roi=_to_bool(data.get("per_roi"), d.per_roi),
            edge_detection=_to_bool(data.get("edge_detection"), d.edge_detection),
            canny_low=_to_float(data.get("canny_low"), d.canny_low),
            canny_high=_to_float(data.get("canny_high"), d.canny_high),
            canny_min_length=_to_int(
                data.get("canny_min_length"), d.canny_min_length, min_val=1
            ),
            canny_window=_to_int(data.get("canny_window"), d.canny_window, min_val=1),
            layer_distance=_to_int(data.get("layer_distance"), d.layer_distance),
            layer_width=_to_int(data.get("layer_width"), d.layer_width, min_val=1),
            show_figures=_to_bool4(data.get("show_figures"), d.show_figures),
            save_figures=_to_bool4(data.get("save_figures"), d.save_figures),
            figure_extension=_str("figure_extension", d.figure_extension),
            export_csv=_to_bool(data.get("export_csv"), d.export_csv),
            export_mat=_to_bool(data.get("export_mat"), d.export_mat),
            export_excel=_to_bool(data.get("export_excel"), d.export_excel),
            export_gif=_to_bool(data.get("export_gif"), d.export_gif),
            show_axes=_to_bool(data.get("show_axes"), d.show_axes),
            show_colorbar=_to_bool(data.get("show_colorbar"), d.show_colorbar),
            show_scale_bar=_to_bool(data.get("show_scale_bar"), d.show_scale_bar),
            scale_bar_length_um=max(
                0.0, _to_float(data.get("scale_bar_length_um"), d.scale_bar_length_um)
            ),
            scale_bar_location=sb_loc,
            scale_bar_color=sb_color,
            colorblind=_to_bool(data.get("colorblind"), d.colorblind),
            stick_x=_to_int(data.get("stick_x"), d.stick_x, min_val=1, max_val=20),
            stick_y=_to_int(data.get("stick_y"), d.stick_y, min_val=1, max_val=20),
            histo_nbins=_to_int(
                data.get("histo_nbins"), d.histo_nbins, min_val=10, max_val=90
            ),
        )

    def to_analysis_params(
        self,
        *,
        calibration_name: str = "",
        beads_name: str = "",
    ) -> AnalysisParams:
        """Build an :class:`AnalysisParams` snapshot from this preset."""
        return AnalysisParams(
            method=self.method,
            polar_dir=self.polar_dir,
            offset_angle=self.offset_angle,
            dark=self.dark,
            removed_intensity=self.removed_intensity,
            bin_width=self.bin_width,
            bin_height=self.bin_height,
            bin_filter=self.bin_filter,
            poisson_irls=self.poisson_irls,
            gain=self.gain,
            stick_rotation=self.stick_rotation,
            figure_rotation=self.figure_rotation,
            reference_angle=self.reference_angle,
            ilow=self.ilow,
            calibration_name=calibration_name or self.calibration_label,
            polar_order=self.polar_order,
            beads_name=beads_name,
        )


def save_preset(preset: AnalysisPreset, file: Path) -> Path:
    """Write ``preset`` to a formatted ``.json`` file."""
    out_path = Path(file)
    if out_path.suffix.lower() != ".json":
        out_path = out_path.with_name(out_path.name + ".json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(preset.to_dict(), indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return out_path


def load_preset(file: Path) -> AnalysisPreset:
    """Read and validate an :class:`AnalysisPreset` from a ``.json`` file."""
    raw = json.loads(Path(file).read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError(f"Expected JSON object in parameters file: {file}")
    return AnalysisPreset.from_dict(raw)
