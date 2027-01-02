"""File writers and batch data-merging utilities for PyPOLAR."""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import tempfile
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import roifile
import tifffile
from PIL import Image
from scipy.io import loadmat, savemat
from scipy.ndimage import rotate

from pypolar.config import MERGEABLE_VARIABLES, __version__
from pypolar.core.analysis import (
    AnalysisParams,
    compute_statistics_row,
    format_excel_results,
    get_slice_roi,
)
from pypolar.core.math_utils import adjust, clamp_crop_limits
from pypolar.core.models import DataStack, Stack, Variable

logger = logging.getLogger(__name__)

PYROI_FORMAT = "pypolar-pyroi"
PYREG_FORMAT = "pypolar-pyreg"


def _atomic_write_bytes(target: Path, data: bytes, prefix: str = ".pypolar_tmp_") -> Path:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(target.parent),
            prefix=prefix,
            suffix=target.suffix,
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            tf.write(data)
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return target


def _serialize_roi_entry(roi: Dict[str, Any], default_indx: int) -> Dict[str, Any]:
    verts = roi.get("vertices")
    verts_list = (
        np.asarray(verts, dtype=float).tolist() if verts is not None else [[], []]
    )
    lbl = roi.get("label")
    lbl_list = list(lbl) if isinstance(lbl, (tuple, list)) else None
    raw_ilow = roi.get("ILow", "")
    ilow_val: Any = (
        raw_ilow if isinstance(raw_ilow, (int, float)) else str(raw_ilow or "")
    )
    entry: Dict[str, Any] = {
        "indx": int(roi.get("indx", default_indx)),
        "label": lbl_list,
        "vertices": verts_list,
        "ILow": ilow_val,
        "label 1": str(roi.get("label 1", "")),
        "label 2": str(roi.get("label 2", "")),
        "label 3": str(roi.get("label 3", "")),
        "select": bool(roi.get("select", True)),
    }
    if "shape" in roi and roi["shape"] is not None:
        entry["shape"] = str(roi["shape"])
    if "angle" in roi and roi["angle"] is not None:
        entry["angle"] = float(roi["angle"])
    return entry


def save_mask_png(array: np.ndarray, file: Path) -> None:
    """Save a non-empty uint8 mask array as a ``.png`` file."""
    if np.any(array):
        Image.fromarray(array).save(Path(file).with_suffix(".png"))


def save_rois_pyroi(rois: Sequence[Dict[str, Any]], file: Path) -> None:
    """Serialize ROIs atomically to a portable JSON ``.pyroi`` file."""
    valid_rois = [r for r in rois if r]
    if not valid_rois:
        return
    payload = {
        "format": PYROI_FORMAT,
        "format_version": 1,
        "pypolar_version": __version__,
        "rois": [
            _serialize_roi_entry(r, idx)
            for idx, r in enumerate(valid_rois, start=1)
        ],
    }
    out_path = Path(file).with_suffix(".pyroi")
    _atomic_write_bytes(
        out_path,
        (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        prefix=".pyroi_tmp_",
    )


def roi_pypolar_to_imagej(
    roi: Dict[str, Any], name: Optional[str] = None
) -> roifile.ImagejRoi:
    """Convert a PyPOLAR ROI dictionary to an :class:`roifile.ImagejRoi` object."""
    verts = np.asarray(roi["vertices"], dtype=float)
    points = np.column_stack((verts[0], verts[1]))
    if name is None:
        lbl = str(roi.get("label 1", "")).strip()
        indx = int(roi.get("indx", 1))
        name = lbl if lbl else f"ROI_{indx:04d}"
    clean_name = name.replace("/", "_").replace("\\", "_").strip() or "ROI"
    return roifile.ImagejRoi.frompoints(points, name=clean_name)


def save_rois_imagej(
    rois: Sequence[Dict[str, Any]],
    file: Path,
    *,
    selected_only: bool = False,
) -> Optional[Path]:
    """Export PyPOLAR ROIs to an ImageJ ``.zip`` ROI set (or single ``.roi`` file).

    If ``file`` ends with ``.roi`` and multiple ROIs are provided, the output
    automatically uses ``.zip`` so all ROIs are preserved.
    """
    target_rois = [
        r for r in rois if r and (not selected_only or r.get("select", True))
    ]
    if not target_rois:
        return None

    used_names: Dict[str, int] = {}
    ij_rois: List[roifile.ImagejRoi] = []
    for pos, roi in enumerate(target_rois, start=1):
        lbl = str(roi.get("label 1", "")).strip()
        indx = int(roi.get("indx", pos))
        base = (lbl if lbl else f"ROI_{indx:04d}").replace("/", "_").replace("\\", "_")
        count = used_names.get(base, 0) + 1
        used_names[base] = count
        unique_name = base if count == 1 else f"{base}_{count}"
        ij_rois.append(roi_pypolar_to_imagej(roi, name=unique_name))

    out_path = Path(file)
    suffix = out_path.suffix.lower()
    if suffix == ".roi" and len(ij_rois) == 1:
        roifile.roiwrite(out_path, ij_rois[0])
        return out_path

    if suffix != ".zip":
        out_path = out_path.with_suffix(".zip")
    roifile.roiwrite(out_path, ij_rois, mode="w")
    return out_path


def save_registration(registration: Dict[str, Any], file: Path) -> None:
    """Save a 4POLAR registration dictionary atomically as a portable ZIP ``.pyreg`` file."""
    out_path = Path(file).with_suffix(".pyreg")
    centers = np.asarray(registration["centers"], dtype=np.float64)
    homographies = [
        np.asarray(h, dtype=np.float64) for h in registration["homographies"]
    ]
    manifest: Dict[str, Any] = {
        "format": PYREG_FORMAT,
        "format_version": 1,
        "pypolar_version": __version__,
        "name_beads": str(registration.get("name_beads", "")),
        "radius": int(np.asarray(registration["radius"]).item()),
        "homography_count": len(homographies),
    }
    arrays: Dict[str, np.ndarray] = {"centers": centers}
    for idx, h in enumerate(homographies):
        arrays[f"homography_{idx}"] = h

    npz_buf = io.BytesIO()
    np.savez(npz_buf, **arrays)
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(
        zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zf:
        zf.writestr(
            "manifest.json",
            json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"),
        )
        zf.writestr("arrays.npz", npz_buf.getvalue())
    _atomic_write_bytes(out_path, zip_buf.getvalue(), prefix=".pyreg_tmp_")


def normalize_figure_extension(extension: str) -> str:
    """Normalize a UI/CLI figure export extension to an actual file suffix.

    Maps ``'.tif (ImageJ)'`` to ``'.tif'`` for non-composite Matplotlib figures
    (Composite figures handle ``'.tif (ImageJ)'`` separately via
    :func:`save_imagej_composite_tif`).
    """
    ext = (extension or "").strip().lower()
    if ext in (".tif (imagej)", "tif (imagej)"):
        return ".tif"
    if ext and not ext.startswith("."):
        ext = f".{ext}"
    return ext


def save_figure(fig: Any, file: Path, extension: str) -> None:
    """Save a Matplotlib figure as an image/PDF or a portable ``.pyfig`` archive."""
    from pypolar.io.pyfig import save_pyfig

    file = Path(file)
    ext = normalize_figure_extension(extension)
    if file.name.lower().endswith(".tif (imagej)"):
        file = file.with_name(file.name[: -len(".tif (imagej)")] + ".tif")
    if ext in (".pdf", ".png", ".jpeg", ".jpg", ".tif", ".tiff", ".svg"):
        fig.savefig(file, bbox_inches="tight")
    elif ext == ".pyfig":
        save_pyfig(fig, file)
    else:
        raise ValueError(f"Unsupported figure export extension: {extension!r}")


def save_imagej_composite_tif(
    datastack: DataStack,
    var: Variable,
    colorblind: bool = False,
) -> Path:
    """Export an ImageJ-compatible 2-channel composite TIFF (intensity + variable)."""
    import matplotlib.pyplot as plt

    file = datastack.file.with_name(
        f"{datastack.stem}_{var.name}Composite_ImageJ.tif"
    )
    cmap1 = plt.get_cmap("gray")
    cmap2 = var.get_colormap(colorblind)
    values = np.linspace(0, 1, 256)
    rgb1 = (cmap1(values)[:, :3].T * 255).astype(np.uint8)
    rgb2 = (cmap2(values)[:, :3].T * 255).astype(np.uint8)
    data = np.asarray([datastack.intensity, var.values], dtype=np.float32)
    tifffile.imwrite(
        file,
        data,
        imagej=True,
        metadata={
            "axes": "CYX",
            "Labels": ["intensity", var.name],
            "LUTs": [rgb1, rgb2],
        },
    )
    return file


def save_stack_csv(
    datastack: DataStack,
    roi_map: np.ndarray,
    method: str,
    *,
    has_edge_contours: bool = False,
    roi: Optional[Dict[str, Any]] = None,
) -> List[Path]:
    """Export pixel-wise variable values to ``.csv`` (and contour ``.csv`` if enabled)."""
    mask = get_slice_roi(roi_map, roi["indx"] if roi else None)
    header = (
        f"{method}, file: {datastack.file}, "
        f"date: {date.today().strftime('%B %d %Y')}"
    )

    std_filter = (
        mask & np.isfinite(datastack.vars[0].values)
        if datastack.vars
        else mask
    )
    list_vars: List[str] = ["X", "Y"]
    data_vars: List[List[Any]] = [
        format_excel_results(datastack.xmap[std_filter].astype(np.uint32)),
        format_excel_results(datastack.ymap[std_filter].astype(np.uint32)),
    ]

    ct_filter: Optional[np.ndarray] = None
    list_ct_vars: List[str] = ["X_ct", "Y_ct"]
    data_ct_vars: List[List[Any]] = []
    if has_edge_contours:
        rho_ct = datastack.get_var("Rho_contour")
        if rho_ct is not None:
            ct_filter = mask & np.isfinite(rho_ct.values)
            data_ct_vars = [
                format_excel_results(datastack.xct[ct_filter].astype(np.uint32)),
                format_excel_results(datastack.yct[ct_filter].astype(np.uint32)),
            ]

    for var in datastack.vars:
        if "_contour" in var.name:
            if ct_filter is not None:
                data_ct_vars.append(format_excel_results(var.values[ct_filter]))
                list_ct_vars.append(var.name)
        else:
            data_vars.append(format_excel_results(var.values[std_filter]))
            list_vars.append(var.name)

    written: List[Path] = []
    suffix = f"_ROI{roi['indx']}" if roi else ""
    main_file = datastack.file.with_name(f"{datastack.stem}{suffix}.csv")
    with main_file.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow([header])
        writer.writerow(list_vars)
        writer.writerows(zip(*data_vars))
    written.append(main_file)

    if has_edge_contours and ct_filter is not None:
        ct_file = datastack.file.with_name(
            f"{datastack.stem}{suffix}_contour.csv"
        )
        with ct_file.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, delimiter=",", quoting=csv.QUOTE_MINIMAL)
            writer.writerow([header])
            writer.writerow(list_ct_vars)
            writer.writerows(zip(*data_ct_vars))
        written.append(ct_file)

    return written


def save_stack_mat(
    datastack: DataStack,
    roi_map: np.ndarray,
    method: str,
    *,
    has_edge_contours: bool = False,
    roi: Optional[Dict[str, Any]] = None,
) -> Path:
    """Export pixel-wise variable arrays and coordinates to a MATLAB ``.mat`` file."""
    mask = get_slice_roi(roi_map, roi["indx"] if roi else None)
    std_filter = (
        mask & np.isfinite(datastack.vars[0].values)
        if datastack.vars
        else mask
    )
    payload: Dict[str, Any] = {
        "polarimetry": method,
        "file": str(datastack.file),
        "date": date.today().strftime("%B %d, %Y"),
        "X": datastack.xmap[std_filter].astype(np.uint32),
        "Y": datastack.ymap[std_filter].astype(np.uint32),
    }

    ct_filter: Optional[np.ndarray] = None
    if has_edge_contours:
        rho_ct = datastack.get_var("Rho_contour")
        if rho_ct is not None:
            ct_filter = mask & np.isfinite(rho_ct.values)
            payload["X_contour"] = datastack.xct[ct_filter].astype(np.uint32)
            payload["Y_contour"] = datastack.yct[ct_filter].astype(np.uint32)

    for var in datastack.vars:
        if "_contour" in var.name:
            if ct_filter is not None:
                payload[var.name] = var.values[ct_filter].astype(np.float32)
        else:
            payload[var.name] = var.values[std_filter].astype(np.float32)

    suffix = f"_ROI{roi['indx']}" if roi else ""
    out_file = datastack.file.with_name(f"{datastack.stem}{suffix}.mat")
    savemat(str(out_file), payload)
    return out_file


_INVALID_EXCEL_SHEET_CHARS = re.compile(r"[\\/*?:\[\]]")


def _sanitize_excel_sheet_title(title: str, fallback: str = "Stats") -> str:
    """Sanitize and truncate an openpyxl worksheet title to <= 31 legal characters."""
    cleaned = _INVALID_EXCEL_SHEET_CHARS.sub("_", str(title or "")).strip()
    cleaned = cleaned.strip("'")[:31].strip()
    return cleaned or fallback


def append_stats_excel(
    file: Path,
    title: str,
    datastack: DataStack,
    roi_map: np.ndarray,
    params: AnalysisParams,
    *,
    per_roi: bool = False,
) -> Path:
    """Create or append summary statistics rows to an Excel ``.xlsx`` workbook."""
    import openpyxl

    file = Path(file)
    safe_title = _sanitize_excel_sheet_title(title)
    expected_header = [
        "File",
        "ROI",
        "label 1",
        "label 2",
        "label 3",
        "MeanRho",
        "StdRho",
        "MeanDeltaRho",
    ] + compute_statistics_row(datastack, roi_map, params)[1]
    if file.exists():
        workbook = openpyxl.load_workbook(file)
        worksheet = workbook.active
        existing_header = [cell.value for cell in worksheet[1]] if worksheet.max_row >= 1 else []
        if existing_header and existing_header != expected_header:
            new_title = _sanitize_excel_sheet_title(f"{safe_title}_{params.method}")
            suffix_idx = 2
            while new_title in workbook.sheetnames:
                new_title = _sanitize_excel_sheet_title(f"{safe_title}_{suffix_idx}")
                suffix_idx += 1
            worksheet = workbook.create_sheet(title=new_title)
            worksheet.append(expected_header)
        else:
            worksheet.title = safe_title
            if not existing_header:
                worksheet.append(expected_header)
    else:
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.title = safe_title
        worksheet.append(expected_header)

    selected_rois = [roi for roi in datastack.rois if roi.get("select")]
    if per_roi and selected_rois:
        for roi in selected_rois:
            row, _ = compute_statistics_row(
                datastack, roi_map, params, roi=roi
            )
            worksheet.append(row)
    else:
        row, _ = compute_statistics_row(datastack, roi_map, params, roi=None)
        worksheet.append(row)

    center = openpyxl.styles.Alignment(horizontal="center", vertical="center")
    for row_cells in worksheet.iter_rows():
        for cell in row_cells:
            cell.alignment = center
    workbook.save(file)
    return file


def save_stack_gif(
    stack: Stack,
    contrast: float,
    rotation: float = 0.0,
    xylim: Optional[Tuple[int, int, int, int]] = None,
) -> Path:
    """Export the raw stack frames as an animated ``.gif`` movie."""
    out_file = stack.file.with_suffix(".gif")
    if stack.nangle <= 0 or stack.values.size == 0:
        return out_file

    images: List[Image.Image] = []
    vmin = float(np.amin(stack.values))
    vmax = float(np.amax(stack.values))
    span = vmax - vmin

    for idx in range(stack.nangle):
        frame = stack.values[idx]
        im = adjust(frame, contrast, vmin, vmax, sharpen=False)
        if rotation != 0:
            im = rotate(im, rotation, reshape=False, mode="constant", cval=vmin)
        if xylim is not None:
            x0, x1, y0, y1 = clamp_crop_limits(
                xylim[0], xylim[1], xylim[2], xylim[3], im.shape[1], im.shape[0]
            )
            im = im[y0:y1, x0:x1]
        if span > 0:
            im_u8 = np.clip(255.0 * (im - vmin) / span, 0, 255).astype(np.uint8)
        else:
            im_u8 = np.zeros_like(im, dtype=np.uint8)
        images.append(Image.fromarray(im_u8, mode="L"))

    if images:
        images[0].save(
            out_file,
            save_all=True,
            append_images=images[1:],
            optimize=False,
            duration=200,
            loop=0,
        )
    return out_file


def save_calibration_csv(
    file: Path, data: Sequence[Sequence[Any]], header: Sequence[str]
) -> Path:
    """Write 1PF calibration summary results to a CSV file."""
    file = Path(file)
    with file.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(header)
        writer.writerows(data)
    return file


def save_calibration_excel(
    file: Path,
    data: Sequence[Sequence[Any]],
    header: Sequence[str],
    title: Optional[str] = None,
) -> Path:
    """Write 1PF calibration summary results to an Excel workbook."""
    import openpyxl

    file = Path(file)
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = _sanitize_excel_sheet_title(title or file.stem, fallback="Calibration")
    center = openpyxl.styles.Alignment(horizontal="center", vertical="center")

    worksheet.append(list(header))
    for cell in worksheet[1]:
        cell.alignment = center
    for row_data in data:
        worksheet.append(list(row_data))
        for cell in worksheet[worksheet.max_row]:
            cell.alignment = center
    workbook.save(file)
    return file


def merge_mat_files(
    folder: Path, method: str
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Concatenate polarimetry ``.mat`` files in ``folder`` and save ``*_ConcatHisto.mat``."""
    folder = Path(folder)
    goodvars = set(MERGEABLE_VARIABLES)
    data: Dict[str, List[float]] = defaultdict(list)
    vars_collected: List[str] = []

    for mat_file in sorted(folder.glob("*.mat")):
        if mat_file.name.startswith(".") or mat_file.name.endswith("_ConcatHisto.mat"):
            continue
        try:
            tempdata = loadmat(str(mat_file))
        except Exception as exc:
            logger.warning("Skipping unreadable .mat file '%s': %s", mat_file.name, exc)
            continue
        for var, vals in tempdata.items():
            if var in goodvars:
                try:
                    flat_vals = np.asarray(vals, dtype=float).ravel()
                except (TypeError, ValueError):
                    continue
                if var not in data:
                    vars_collected.append(var)
                data[var].extend(flat_vals.tolist())

    merged = {var: np.array(data[var], dtype=float) for var in vars_collected}
    if vars_collected:
        mat_dict: Dict[str, Any] = {"polarimetry": method, "folder": str(folder)}
        mat_dict.update(merged)
        savemat(str(folder / f"{folder.stem}_ConcatHisto.mat"), mat_dict)
    return merged, vars_collected


def merge_csv_files(folder: Path) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Concatenate polarimetry ``.csv`` files in ``folder`` and save ``*_ConcatData.csv``."""
    folder = Path(folder)
    goodvars = set(MERGEABLE_VARIABLES)
    csv_files = [
        f
        for f in sorted(folder.glob("*.csv"))
        if not f.name.startswith(".")
        and not f.name.endswith("_ConcatData.csv")
        and not f.name.endswith("_contour.csv")
    ]
    if not csv_files:
        return {}, []

    file_rows_list: List[Tuple[List[str], np.ndarray]] = []
    common_vars: Optional[set] = None
    for csv_file in csv_files:
        try:
            with csv_file.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.reader(fh)
                next(reader, None)  # skip metadata header line
                var_names = next(reader, None)
                rows = list(reader)
        except Exception as exc:
            logger.warning("Skipping unreadable .csv file '%s': %s", csv_file.name, exc)
            continue
        if not (var_names and rows):
            continue
        valid_vars = set(var_names) & goodvars
        if not valid_vars:
            continue
        try:
            arr = np.array(rows, dtype=float)
        except ValueError:
            continue
        if arr.ndim != 2 or arr.shape[1] != len(var_names):
            continue
        file_rows_list.append((var_names, arr))
        common_vars = (
            valid_vars
            if common_vars is None
            else common_vars.intersection(valid_vars)
        )

    if not common_vars:
        return {}, []

    csv_vars = [v for v in MERGEABLE_VARIABLES if v in common_vars]
    data: Dict[str, List[float]] = defaultdict(list)
    for var_names, arr in file_rows_list:
        for var_name in csv_vars:
            idx = var_names.index(var_name)
            data[var_name].extend(arr[:, idx].tolist())

    concat_csv = folder / f"{folder.stem}_ConcatData.csv"
    with concat_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(
            [
                f"Concatenated data for folder: {folder.name}, "
                f"date: {date.today().strftime('%B %d %Y')}"
            ]
        )
        writer.writerow(csv_vars)
        writer.writerows(zip(*(data[v] for v in csv_vars)))

    merged = {var: np.array(data[var], dtype=float) for var in csv_vars}
    return merged, csv_vars
