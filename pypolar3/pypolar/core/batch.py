"""Headless polarimetry stack processing pipeline safe to run on worker threads."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from pypolar.core.analysis import (
    AnalysisParams,
    bin_field,
    compute_contour_orientation_map,
    compute_fields,
    compute_roi_map,
    extract_contours_from_binary,
)
from pypolar.core.models import DataStack, Stack
from pypolar.core.registration import slice_4polar_stack
from pypolar.core.thresholding import compute_auto_threshold


@dataclass(frozen=True)
class BatchJobConfig:
    """Immutable snapshot of all settings required to process stack(s) off the GUI thread."""

    params: AnalysisParams
    analysis_option: str = "Thresholding"
    manual_dark: bool = False
    auto_threshold_method: Optional[str] = None
    override_roi_ilow: bool = False
    per_roi: bool = False
    calibration: Any = None
    registration: Optional[Dict[str, Any]] = None
    polar_order_indices: Optional[Tuple[int, ...]] = None
    mask_folder: Optional[Path] = None
    mask_file: Optional[Path] = None
    roi_folder: Optional[Path] = None
    roi_file: Optional[Path] = None
    use_stack_parent_sidecars: bool = False
    enforce_sidecar_match: bool = False
    # Edge detection settings (None when disabled)
    edge_method: Optional[str] = None
    edge_mask: Optional[np.ndarray] = None
    canny_low: float = 60.0
    canny_high: float = 100.0
    canny_min_length: int = 100
    canny_window: int = 20
    layer_distance: int = 0
    layer_width: int = 10
    # Non-figure export flags
    save_csv: bool = False
    save_mat: bool = False
    save_excel: bool = False
    save_gif: bool = False
    is_folder_batch: bool = False
    gif_contrast: float = 1.0
    crop_limits: Optional[Tuple[int, int, int, int]] = None


@dataclass
class ProcessedStackResult:
    """Computed polarimetry artifacts returned from a worker thread to the GUI thread."""

    stack: Stack
    datastack: DataStack
    roi_map: np.ndarray
    edge_contours: Optional[List[np.ndarray]] = None
    params: Optional[AnalysisParams] = None
    per_roi: bool = False
    base_mask: Optional[np.ndarray] = None


def _compute_contours_for_stack(
    intensity: np.ndarray,
    ilow: float,
    config: BatchJobConfig,
) -> Optional[List[np.ndarray]]:
    if config.edge_method is None:
        return None
    import cv2

    if config.edge_method == "compute":
        field = intensity.copy()
        field[field <= ilow] = 0.0
        peak = float(np.amax(field))
        field_u8 = (
            (field / peak * 255).astype(np.uint8)
            if peak > 0
            else np.zeros_like(field, dtype=np.uint8)
        )
        blurred = cv2.GaussianBlur(field_u8, (5, 5), 0)
        edges = cv2.Canny(
            image=blurred,
            threshold1=config.canny_low,
            threshold2=config.canny_high,
        )
        return extract_contours_from_binary(
            edges, config.canny_min_length, config.canny_window, is_canny=True
        )
    if config.edge_method == "download" and config.edge_mask is not None:
        mask_u8 = (
            config.edge_mask
            if config.edge_mask.dtype == np.uint8
            else ((config.edge_mask > 0).astype(np.uint8) * 255)
        )
        return extract_contours_from_binary(
            mask_u8, config.canny_min_length, config.canny_window, is_canny=False
        )
    return None


def validate_batch_matching_files(
    files: Sequence[Path], config: BatchJobConfig
) -> List[str]:
    """Verify matching mask / ROI filenames exist for every stack in a batch folder job.

    Matching filenames are enforced when ``config.is_folder_batch`` is ``True`` and
    a folder with multiple (or zero) masks/ROIs is selected. Single mask files,
    single ROI files (or folders containing only one mask/ROI file), and single-stack
    analyses do not enforce matching names.
    """
    if not config.is_folder_batch or not files:
        return []
    from pypolar.io.readers import resolve_mask_for_stack, resolve_rois_for_stack

    errors: List[str] = []
    if (
        config.analysis_option == "Mask"
        and config.mask_file is None
        and config.mask_folder is not None
    ):
        for stack_path in files:
            try:
                resolve_mask_for_stack(
                    config.mask_folder, stack_path.name, enforce_match=True
                )
            except FileNotFoundError as exc:
                errors.append(str(exc))
    elif (
        config.analysis_option == "ROI"
        and config.roi_file is None
        and config.roi_folder is not None
    ):
        for stack_path in files:
            try:
                resolve_rois_for_stack(
                    config.roi_folder, stack_path.name, enforce_match=True
                )
            except FileNotFoundError as exc:
                errors.append(str(exc))
    return errors


def process_single_stack(
    file: Path,
    config: BatchJobConfig,
    *,
    preloaded_stack: Optional[Stack] = None,
    preloaded_rois: Optional[List[Dict[str, Any]]] = None,
    preloaded_mask: Optional[np.ndarray] = None,
    preloaded_contours: Optional[List[np.ndarray]] = None,
) -> ProcessedStackResult:
    """Load (or use preloaded), compute polarimetry fields, and write data exports.

    This function performs zero Qt or Matplotlib GUI calls and is safe to
    execute inside a background thread.
    """
    from pypolar.io.readers import (
        load_mask_from_file,
        load_rois_from_file,
        load_tiff_stack,
        resolve_mask_for_stack,
        resolve_rois_for_stack,
    )
    from pypolar.io.writers import (
        append_stats_excel,
        save_stack_csv,
        save_stack_gif,
        save_stack_mat,
    )

    params = config.params

    if preloaded_stack is not None:
        stack = preloaded_stack
        dark = params.dark
        if (
            stack.intensity.size == 0
            or not np.isclose(float(stack.dark), float(dark), rtol=0.0, atol=1e-9)
        ):
            stack.dark = dark
            stack.intensity = stack.get_intensity(
                dark=dark, bin_size=(params.bin_width, params.bin_height)
            )
    else:
        stack = load_tiff_stack(file)
        if params.method.startswith("4POLAR"):
            if not config.registration or not config.polar_order_indices:
                if stack.values.ndim != 3 or stack.values.shape[0] != 4:
                    raise ValueError(
                        f"{params.method} requires a 4POLAR registration (.pyreg) "
                        f"to slice '{file.name}' (shape {stack.values.shape})."
                    )
            else:
                stack = slice_4polar_stack(
                    stack, config.registration, config.polar_order_indices
                )
        dark = params.dark if config.manual_dark else stack.compute_dark()
        stack.dark = dark
        stack.intensity = stack.get_intensity(
            dark=dark, bin_size=(params.bin_width, params.bin_height)
        )

    datastack = DataStack(stack)
    datastack.method = params.method
    datastack.dark = dark

    # Resolve mask & ROIs (enforce matching names for batch multi-file folders only)
    if preloaded_mask is not None:
        base_mask = preloaded_mask
    elif config.analysis_option == "Mask":
        mask_source = (
            config.mask_file
            or config.mask_folder
            or (file.parent if config.use_stack_parent_sidecars else None)
        )
        if mask_source is not None:
            resolved_mask = resolve_mask_for_stack(
                mask_source,
                datastack.name,
                enforce_match=bool(
                    (config.is_folder_batch or config.enforce_sidecar_match)
                    and config.mask_file is None
                ),
            )
            loaded_mask = (
                load_mask_from_file(resolved_mask) if resolved_mask is not None else None
            )
            if loaded_mask is not None and loaded_mask.shape != (
                datastack.height,
                datastack.width,
            ):
                raise ValueError(
                    f"Mask for '{datastack.name}' has shape {loaded_mask.shape}, "
                    f"expected {(datastack.height, datastack.width)}."
                )
            base_mask = (
                loaded_mask
                if loaded_mask is not None
                else np.ones((datastack.height, datastack.width))
            )
        else:
            base_mask = np.ones((datastack.height, datastack.width))
    else:
        base_mask = np.ones((datastack.height, datastack.width))

    if preloaded_rois is not None:
        datastack.rois = preloaded_rois
    elif config.analysis_option == "ROI":
        roi_source = (
            config.roi_file
            or config.roi_folder
            or (file.parent if config.use_stack_parent_sidecars else None)
        )
        if roi_source is not None:
            resolved_roi = resolve_rois_for_stack(
                roi_source,
                datastack.name,
                enforce_match=bool(
                    (config.is_folder_batch or config.enforce_sidecar_match)
                    and config.roi_file is None
                ),
            )
            datastack.rois = (
                load_rois_from_file(resolved_roi) if resolved_roi is not None else []
            )
        else:
            datastack.rois = []
    else:
        datastack.rois = []

    effective_ilow = params.ilow
    if config.auto_threshold_method:
        mask_for_thrsh = base_mask > 0 if config.analysis_option == "Mask" else None
        effective_ilow = compute_auto_threshold(
            stack.intensity,
            method=config.auto_threshold_method,
            mask=mask_for_thrsh,
        )

    effective_per_roi = config.per_roi and any(
        r.get("select") for r in datastack.rois
    )
    override_roi_ilow = bool(config.override_roi_ilow or config.auto_threshold_method)
    if override_roi_ilow and datastack.rois:
        for roi in datastack.rois:
            if roi.get("select"):
                roi["ILow"] = effective_ilow
    roi_map, mask = compute_roi_map(
        datastack,
        base_mask,
        effective_ilow,
        effective_per_roi,
        override_roi_ilow=override_roi_ilow,
    )

    # Pre-process 3D stack
    field = np.maximum(
        stack.values.astype(float) - (dark + params.removed_intensity), 0.0
    )
    if params.method == "CARS":
        field = np.sqrt(field)
    elif params.method.startswith("4POLAR"):
        if field.ndim != 3 or field.shape[0] != 4:
            raise ValueError(
                f"{params.method} requires a 4-channel registered stack, got shape {field.shape}."
            )
        field[[1, 2]] = field[[2, 1]]

    field = bin_field(
        field,
        (params.bin_width, params.bin_height),
        filter_mode=params.bin_filter,
    )

    # Optional edge contours
    contours = (
        preloaded_contours
        if preloaded_contours is not None
        else _compute_contours_for_stack(stack.intensity, effective_ilow, config)
    )
    edge_contours_map: Optional[np.ndarray] = None
    if contours is not None:
        edge_contours_map, datastack.xct, datastack.yct = (
            compute_contour_orientation_map(
                contours,
                (stack.height, stack.width),
                distance=config.layer_distance,
                layer_width=config.layer_width,
            )
        )

    global_mask = np.any(mask, axis=0) if mask.ndim == 3 else mask
    run_params = AnalysisParams(
        method=params.method,
        polar_dir=params.polar_dir,
        offset_angle=params.offset_angle,
        dark=dark,
        removed_intensity=params.removed_intensity,
        bin_width=params.bin_width,
        bin_height=params.bin_height,
        stick_rotation=params.stick_rotation,
        figure_rotation=params.figure_rotation,
        reference_angle=params.reference_angle,
        ilow=effective_ilow,
        calibration_name=params.calibration_name,
        polar_order=params.polar_order,
        beads_name=params.beads_name,
        contrast_threshold=params.contrast_threshold,
        sigma=params.sigma,
        bin_filter=params.bin_filter,
        poisson_irls=params.poisson_irls,
        gain=params.gain,
    )

    compute_fields(
        field,
        datastack,
        global_mask,
        method=run_params.method,
        polar_dir=run_params.polar_dir,
        offset_angle=run_params.offset_angle,
        calibration=config.calibration,
        edge_contours=edge_contours_map,
        reference_angle=run_params.reference_angle,
        rotation=run_params.stick_rotation,
        for_calib=False,
        poisson_irls=run_params.poisson_irls,
        gain=run_params.gain,
    )

    # Headless data exports (safe off the GUI thread)
    has_edges = contours is not None
    if effective_per_roi:
        for roi in datastack.rois:
            if roi.get("select"):
                if config.save_mat:
                    save_stack_mat(
                        datastack,
                        roi_map,
                        run_params.method,
                        has_edge_contours=has_edges,
                        roi=roi,
                    )
                if config.save_csv:
                    save_stack_csv(
                        datastack,
                        roi_map,
                        run_params.method,
                        has_edge_contours=has_edges,
                        roi=roi,
                    )
    else:
        if config.save_mat:
            save_stack_mat(
                datastack,
                roi_map,
                run_params.method,
                has_edge_contours=has_edges,
                roi=None,
            )
        if config.save_csv:
            save_stack_csv(
                datastack,
                roi_map,
                run_params.method,
                has_edge_contours=has_edges,
                roi=None,
            )

    if config.save_excel:
        suffix = "_Stats_c.xlsx" if has_edges else "_Stats.xlsx"
        if config.is_folder_batch:
            excel_file = stack.folder / f"{stack.folder.stem}{suffix}"
            title = stack.folder.stem
        else:
            excel_file = stack.file.with_name(f"{stack.stem}{suffix}")
            title = stack.stem
        append_stats_excel(
            excel_file,
            title,
            datastack,
            roi_map,
            run_params,
            per_roi=effective_per_roi,
        )

    if config.save_gif:
        save_stack_gif(
            stack,
            contrast=config.gif_contrast,
            rotation=run_params.figure_rotation,
            xylim=config.crop_limits,
        )

    return ProcessedStackResult(
        stack=stack,
        datastack=datastack,
        roi_map=roi_map,
        edge_contours=contours,
        params=run_params,
        per_roi=effective_per_roi,
        base_mask=base_mask,
    )


def run_batch_sequence(
    files: Sequence[Path],
    config: BatchJobConfig,
    *,
    should_cancel: Optional[Callable[[], bool]] = None,
    on_result: Optional[Callable[[int, int, ProcessedStackResult], None]] = None,
) -> Tuple[int, bool]:
    """Process a sequence of stack files with cooperative cancellation.

    Returns ``(completed_count, was_cancelled)``.
    """
    total = len(files)
    completed = 0
    for idx, file in enumerate(files, start=1):
        if should_cancel is not None and should_cancel():
            return completed, True
        result = process_single_stack(file, config)
        completed = idx
        if on_result is not None:
            on_result(idx, total, result)
    return completed, False


def clone_preloaded_inputs(
    stack: Stack,
    rois: List[Dict[str, Any]],
    mask: np.ndarray,
    contours: Optional[List[np.ndarray]],
) -> Tuple[Stack, List[Dict[str, Any]], np.ndarray, Optional[List[np.ndarray]]]:
    """Deep-copy live GUI objects before handing them to a background worker thread."""
    return (
        copy.deepcopy(stack),
        copy.deepcopy(rois),
        mask.copy(),
        copy.deepcopy(contours) if contours is not None else None,
    )
