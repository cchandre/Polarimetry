"""Headless command-line batch runner for PyPOLAR (zero Qt/GUI dependency)."""

from __future__ import annotations

import argparse
import csv
from dataclasses import replace
import math
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from pypolar.config import POLARIMETRY_METHODS, __version__, __version_date__
from pypolar.core.analysis import build_summary_rows
from pypolar.core.batch import (
    BatchJobConfig,
    ProcessedStackResult,
    process_single_stack,
    validate_batch_matching_files,
)
from pypolar.core.calibration import Calibration
from pypolar.core.presets import AnalysisPreset, load_preset, save_preset
from pypolar.core.registration import build_4polar_order_map
from pypolar.core.thresholding import AUTO_THRESHOLD_METHODS
from pypolar.io.readers import list_tiff_files, load_registration


def parse_ilow_spec(raw: str) -> Tuple[Optional[float], Optional[str]]:
    """Parse ``--ilow`` value: numeric threshold or ``auto:<method>`` (e.g. ``auto:otsu``)."""
    text = raw.strip()
    if text.lower().startswith("auto:"):
        method_name = text.split(":", 1)[1].strip()
        for valid in AUTO_THRESHOLD_METHODS:
            if valid.lower() == method_name.lower():
                return None, valid
        choices = ", ".join(AUTO_THRESHOLD_METHODS)
        raise ValueError(
            f"Unknown auto-threshold method {method_name!r}. Valid options: {choices}"
        )
    try:
        val = float(text)
    except ValueError as exc:
        raise ValueError(
            f"Invalid --ilow value {raw!r}: expected a number or 'auto:<method>'."
        ) from exc
    if not math.isfinite(val):
        raise ValueError(
            f"Invalid --ilow value {raw!r}: expected a finite number or 'auto:<method>'."
        )
    return val, None


def resolve_batch_files(inputs: Sequence[str]) -> List[Path]:
    """Expand file and directory paths into a deduplicated, sorted list of TIFF stacks."""
    seen: set = set()
    files: List[Path] = []
    for raw in inputs:
        p = Path(raw).expanduser()
        if p.is_dir():
            candidates = list_tiff_files(p)
        elif p.is_file():
            candidates = [p]
        else:
            raise FileNotFoundError(f"Input path not found: {p}")
        for cand in candidates:
            resolved = cand.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(cand)
    return files


def build_parser() -> argparse.ArgumentParser:
    """Construct the command-line argument parser for headless PyPOLAR batch runs."""
    parser = argparse.ArgumentParser(
        prog="pypolar",
        description=(
            "PyPOLAR — polarization-resolved microscopy analysis.\n"
            "Run without arguments to launch the desktop GUI, or pass --batch for headless processing."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"PyPOLAR {__version__} ({__version_date__})",
    )
    parser.add_argument(
        "--batch",
        nargs="+",
        metavar="PATH",
        help="One or more TIFF files or folders of TIFF stacks to analyze headlessly.",
    )
    parser.add_argument(
        "--parameters",
        "--preset",
        dest="parameters",
        metavar="FILE.json",
        help="Load a JSON analysis parameters file saved from PyPOLAR.",
    )
    parser.add_argument(
        "--dump-parameters",
        "--dump-preset",
        dest="dump_parameters",
        metavar="FILE.json",
        help="Write a template (or CLI-modified) JSON analysis parameters file and exit.",
    )
    parser.add_argument(
        "--method",
        choices=list(POLARIMETRY_METHODS),
        help="Override polarimetry method.",
    )
    parser.add_argument(
        "--ilow",
        help="Intensity threshold: numeric value (e.g. 120) or auto:<method> (e.g. auto:otsu, auto:p90).",
    )
    parser.add_argument(
        "--dark",
        type=float,
        help="Manual dark level (if omitted, dark is estimated automatically per stack unless parameters specify manual_dark).",
    )
    parser.add_argument(
        "--bin",
        nargs=2,
        type=int,
        metavar=("W", "H"),
        help="Spatial binning width and height in pixels.",
    )
    parser.add_argument(
        "--bin-filter",
        choices=["box", "gaussian"],
        help="Spatial smoothing kernel for --bin ('box' uniform or isotropic 'gaussian').",
    )
    parser.add_argument(
        "--poisson-irls",
        action="store_true",
        help="Refine harmonic fits via vectorized Poisson IRLS (MLE) for low-photon stacks.",
    )
    parser.add_argument(
        "--gain",
        type=float,
        help="Camera gain (e-/ADU) used to normalize Poisson chi-squared goodness-of-fit.",
    )
    parser.add_argument(
        "--calibration",
        metavar="PATH_OR_LABEL",
        help="Calibration file path (.mat / .txt) or built-in label.",
    )
    parser.add_argument(
        "--registration",
        metavar="FILE.pyreg",
        help="4POLAR registration (.pyreg) file path.",
    )
    parser.add_argument(
        "--polar-order",
        help="4POLAR quadrant polarization order string (e.g. 'UL90-UR0-LR135-LL45').",
    )
    parser.add_argument(
        "--roi-folder",
        metavar="DIR",
        help="Folder containing matching .pyroi / .roi / .zip ROI files.",
    )
    parser.add_argument(
        "--mask-folder",
        metavar="DIR",
        help="Folder containing matching .png segmentation masks.",
    )
    parser.add_argument(
        "--per-roi",
        action="store_true",
        help="Compute statistics and exports separately for each selected ROI.",
    )
    parser.add_argument("--csv", action="store_true", help="Export pixel-wise .csv files.")
    parser.add_argument("--mat", action="store_true", help="Export pixel-wise .mat files.")
    parser.add_argument("--excel", action="store_true", help="Export summary .xlsx workbook.")
    parser.add_argument("--gif", action="store_true", help="Export raw stack .gif movie.")
    parser.add_argument(
        "--figures",
        nargs="+",
        choices=["composite", "sticks", "histogram", "intensity"],
        help="Headlessly export selected figure types (composite, sticks, histogram, intensity).",
    )
    parser.add_argument(
        "--figure-format",
        choices=[".pdf", ".png", ".jpeg", ".tif", ".tif (ImageJ)", ".pyfig"],
        help="Output format for --figures export (overrides preset figure_extension).",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Log failing stacks and continue processing remaining files in the batch.",
    )
    parser.add_argument(
        "--summary-csv",
        metavar="FILE.csv",
        help="Write combined per-stack / per-ROI summary statistics to a CSV file.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress progress output.",
    )
    return parser


def _build_preset_from_args(args: argparse.Namespace) -> AnalysisPreset:
    preset = load_preset(Path(args.parameters)) if args.parameters else AnalysisPreset()
    if args.method:
        preset.method = args.method
    if args.dark is not None:
        dark_val = float(args.dark)
        if not math.isfinite(dark_val):
            raise ValueError(f"Invalid --dark value {args.dark!r}: must be finite.")
        preset.dark = dark_val
        preset.manual_dark = True
    if args.bin is not None:
        preset.bin_width = max(1, int(args.bin[0]))
        preset.bin_height = max(1, int(args.bin[1]))
    if args.bin_filter:
        preset.bin_filter = args.bin_filter
    if args.poisson_irls:
        preset.poisson_irls = True
    if args.gain is not None:
        gain_val = float(args.gain)
        if not math.isfinite(gain_val) or gain_val <= 0.0:
            raise ValueError(f"Invalid --gain value {args.gain!r}: must be positive and finite.")
        preset.gain = gain_val
    if args.ilow is not None:
        num_val, auto_method = parse_ilow_spec(args.ilow)
        if auto_method is not None:
            preset.auto_threshold_method = auto_method
        elif num_val is not None:
            preset.ilow = num_val
            preset.auto_threshold_method = ""
    if args.calibration:
        cand = Path(args.calibration).expanduser()
        if cand.exists():
            preset.calibration_path = str(cand)
        else:
            preset.calibration_path = ""
            preset.calibration_label = args.calibration
    if args.registration:
        preset.registration_path = str(Path(args.registration).expanduser())
    if args.polar_order:
        preset.polar_order = args.polar_order
    if args.roi_folder and args.mask_folder:
        raise ValueError("Cannot specify both --roi-folder and --mask-folder.")
    if args.roi_folder:
        preset.analysis_option = "ROI"
    elif args.mask_folder:
        preset.analysis_option = "Mask"
    if args.per_roi:
        preset.per_roi = True
    if args.csv:
        preset.export_csv = True
    if args.mat:
        preset.export_mat = True
    if args.excel:
        preset.export_excel = True
    if args.gif:
        preset.export_gif = True
    if args.figures:
        fig_order = ("composite", "sticks", "histogram", "intensity")
        chosen = {f.lower() for f in args.figures}
        preset.save_figures = tuple(name in chosen for name in fig_order)  # type: ignore[assignment]
    if args.figure_format:
        preset.figure_extension = args.figure_format
    return preset


def run_cli(argv: Optional[Sequence[str]] = None) -> int:
    """Execute PyPOLAR in headless CLI mode and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        preset = _build_preset_from_args(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.dump_parameters:
        try:
            out_path = save_preset(preset, Path(args.dump_parameters).expanduser())
        except Exception as exc:
            print(f"Error: Could not write parameters file: {exc}", file=sys.stderr)
            return 1
        if not args.quiet:
            print(f"Wrote analysis parameters to {out_path}")
        if not args.batch:
            return 0

    if not args.batch:
        parser.print_help()
        return 0

    try:
        files = resolve_batch_files(args.batch)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if not files:
        print("Error: No .tif/.tiff stacks found in the provided --batch path(s).", file=sys.stderr)
        return 1

    # Resolve calibration & registration
    calibration = None
    if preset.method in ("1PF", "4POLAR 2D", "4POLAR 3D"):
        if preset.calibration_path:
            cal_path = Path(preset.calibration_path).expanduser()
            if not cal_path.exists():
                print(f"Error: Calibration file not found: {cal_path}", file=sys.stderr)
                return 2
            calibration = Calibration(
                preset.method,
                file_path=cal_path,
                interactive=False,
            )
        else:
            calibration = Calibration(
                preset.method,
                label=preset.calibration_label,
                interactive=False,
            )
        if preset.method == "1PF" and calibration.RhoPsi is None:
            print(
                f"Error: Could not load 1PF calibration {preset.calibration_path or preset.calibration_label!r}.",
                file=sys.stderr,
            )
            return 2
        if preset.method.startswith("4POLAR") and calibration.invKmat is None:
            print(
                f"Error: Could not load {preset.method} calibration {preset.calibration_path or preset.calibration_label!r}.",
                file=sys.stderr,
            )
            return 2
        if not preset.manual_offset_angle and hasattr(calibration, "offset_default"):
            preset.offset_angle = float(calibration.offset_default)

    registration = None
    polar_indices = None
    resolved_polar_order = preset.polar_order
    if preset.method.startswith("4POLAR"):
        reg_path = Path(preset.registration_path).expanduser() if preset.registration_path else None
        if reg_path is None or not reg_path.exists():
            print(
                "Error: 4POLAR analysis requires a valid --registration (.pyreg) file.",
                file=sys.stderr,
            )
            return 2
        try:
            registration = load_registration(reg_path)
        except Exception as exc:
            print(f"Error: Could not load registration file '{reg_path}': {exc}", file=sys.stderr)
            return 2
        order_map = build_4polar_order_map()
        order_key = preset.polar_order or next(iter(order_map.keys()))
        if order_key not in order_map:
            print(f"Error: Invalid 4POLAR polar order: {order_key!r}", file=sys.stderr)
            return 2
        resolved_polar_order = order_key
        polar_indices = order_map[order_key]

    roi_folder = Path(args.roi_folder).expanduser() if args.roi_folder else None
    mask_folder = Path(args.mask_folder).expanduser() if args.mask_folder else None
    if roi_folder is not None and not roi_folder.exists():
        print(f"Error: ROI path not found: {roi_folder}", file=sys.stderr)
        return 2
    if mask_folder is not None and not mask_folder.exists():
        print(f"Error: Mask path not found: {mask_folder}", file=sys.stderr)
        return 2
    use_stack_parent_sidecars = (
        (roi_folder is None and preset.analysis_option == "ROI")
        or (mask_folder is None and preset.analysis_option == "Mask")
    )

    params = preset.to_analysis_params(
        calibration_name=calibration.name if calibration is not None else "",
        beads_name=str(registration.get("name_beads", "")) if registration else "",
    )
    if resolved_polar_order:
        params = replace(params, polar_order=resolved_polar_order)
    config = BatchJobConfig(
        params=params,
        analysis_option=preset.analysis_option,
        manual_dark=preset.manual_dark,
        auto_threshold_method=preset.auto_threshold_method or None,
        override_roi_ilow=bool(args.ilow is not None or preset.auto_threshold_method),
        per_roi=preset.per_roi,
        calibration=calibration,
        registration=registration,
        polar_order_indices=polar_indices,
        mask_folder=mask_folder if (mask_folder is not None and mask_folder.is_dir()) else None,
        mask_file=mask_folder if (mask_folder is not None and mask_folder.is_file()) else None,
        roi_folder=roi_folder if (roi_folder is not None and roi_folder.is_dir()) else None,
        roi_file=roi_folder if (roi_folder is not None and roi_folder.is_file()) else None,
        use_stack_parent_sidecars=use_stack_parent_sidecars,
        enforce_sidecar_match=bool(args.roi_folder or args.mask_folder),
        edge_method="compute" if preset.edge_detection else None,
        canny_low=preset.canny_low,
        canny_high=preset.canny_high,
        canny_min_length=preset.canny_min_length,
        canny_window=preset.canny_window,
        layer_distance=preset.layer_distance,
        layer_width=preset.layer_width,
        save_csv=preset.export_csv,
        save_mat=preset.export_mat,
        save_excel=preset.export_excel,
        save_gif=preset.export_gif,
        is_folder_batch=len(files) > 1,
    )

    missing_matches = validate_batch_matching_files(files, config)
    if missing_matches and not args.continue_on_error:
        print("Error: Missing matching mask/ROI file(s):", file=sys.stderr)
        for msg in missing_matches:
            print(f"  - {msg}", file=sys.stderr)
        return 2

    save_any_figures = any(preset.save_figures)
    summary_headers: List[str] = []
    summary_rows: List[List[Any]] = []

    def _export_headless_figures(result: ProcessedStackResult) -> None:
        import matplotlib

        matplotlib.use("Agg", force=False)
        from pypolar.plotting.figures import (
            PlotOptions,
            plot_composite,
            plot_histogram,
            plot_intensity,
            plot_sticks,
        )

        opts = PlotOptions(
            figsize=(5.5, 5.5),
            contrast=1.0,
            figure_rotation=preset.figure_rotation,
            colorblind=preset.colorblind,
            show_axes=preset.show_axes,
            show_colorbar=preset.show_colorbar,
            show_scale_bar=preset.show_scale_bar,
            pixel_size_nm=float(preset.pixel_size),
            scale_bar_length_um=preset.scale_bar_length_um,
            scale_bar_location=preset.scale_bar_location,
            scale_bar_color=preset.scale_bar_color,
            nbins=preset.histo_nbins,
            step_x=preset.stick_x,
            step_y=preset.stick_y,
            figure_extension=preset.figure_extension,
        )
        default_bounds = {
            "Rho": (0.0, 180.0),
            "Rho_contour": (0.0, 180.0),
            "Rho_angle": (0.0, 180.0),
            "Psi": (40.0, 180.0),
            "Psi_contour": (40.0, 180.0),
            "Eta": (0.0, 90.0),
            "Eta_contour": (0.0, 90.0),
            "S2": (0.0, 1.0),
            "S2_contour": (0.0, 1.0),
            "S4": (-1.0, 1.0),
            "S4_contour": (-1.0, 1.0),
            "S_SHG": (-1.0, 1.0),
            "S_SHG_contour": (-1.0, 1.0),
        }
        save_comp, save_sticks, save_hist, save_int = preset.save_figures
        if save_int:
            plot_intensity(
                result.datastack,
                opts,
                show_ui=False,
                save_to_disk=True,
                edge_contours=result.edge_contours,
            )
        for var in result.datastack.vars:
            vmin, vmax = default_bounds.get(var.name, (0.0, 180.0))
            if save_comp:
                plot_composite(
                    var, result.datastack, vmin, vmax, opts, show_ui=False, save_to_disk=True
                )
            if save_sticks:
                plot_sticks(
                    var, result.datastack, vmin, vmax, opts, show_ui=False, save_to_disk=True
                )
            if save_hist:
                if result.per_roi and result.datastack.rois:
                    for roi in result.datastack.rois:
                        if roi.get("select"):
                            plot_histogram(
                                var,
                                result.datastack,
                                result.roi_map,
                                vmin,
                                vmax,
                                opts,
                                show_ui=False,
                                save_to_disk=True,
                                roi=roi,
                            )
                else:
                    plot_histogram(
                        var,
                        result.datastack,
                        result.roi_map,
                        vmin,
                        vmax,
                        opts,
                        show_ui=False,
                        save_to_disk=True,
                        roi=None,
                    )

    completed = 0
    failed = 0
    total = len(files)
    for idx, stack_file in enumerate(files, start=1):
        try:
            result = process_single_stack(stack_file, config)
            if save_any_figures:
                _export_headless_figures(result)
        except Exception as exc:
            failed += 1
            print(f"Error [{idx}/{total}] {stack_file.name}: {exc}", file=sys.stderr)
            if not args.continue_on_error:
                return 1
            continue

        completed += 1
        eff_params = result.params or params
        headers, rows = build_summary_rows(
            result.datastack, result.roi_map, eff_params, per_roi=result.per_roi
        )
        if not summary_headers:
            summary_headers = headers
        summary_rows.extend(rows)
        if not args.quiet:
            print(
                f"[{idx}/{total}] {result.datastack.name} "
                f"({len(rows)} row(s), ILow={eff_params.ilow:.1f}, dark={eff_params.dark:.1f})"
            )

    if args.summary_csv and summary_headers:
        out_csv = Path(args.summary_csv).expanduser()
        try:
            out_csv.parent.mkdir(parents=True, exist_ok=True)
            with out_csv.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow(summary_headers)
                writer.writerows(summary_rows)
        except Exception as exc:
            print(f"Error: Could not write summary CSV '{out_csv}': {exc}", file=sys.stderr)
            return 1
        if not args.quiet:
            print(f"Saved summary statistics ({len(summary_rows)} rows) to {out_csv}")

    if not args.quiet:
        suffix = f" ({failed} failed)" if failed else ""
        print(f"Completed headless batch analysis of {completed}/{total} stack(s){suffix}.")
    return 1 if failed else 0


def should_use_cli(argv: Sequence[str]) -> bool:
    """Return ``True`` if ``argv`` requests headless CLI mode instead of the desktop GUI."""
    cli_flags = (
        "--batch",
        "--dump-parameters",
        "--parameters",
        "--dump-preset",
        "--preset",
        "-h",
        "--help",
        "--version",
    )
    return any(
        arg in cli_flags
        or arg.startswith("--batch=")
        or arg.startswith("--parameters=")
        or arg.startswith("--dump-parameters=")
        or arg.startswith("--preset=")
        or arg.startswith("--dump-preset=")
        for arg in argv
    )
