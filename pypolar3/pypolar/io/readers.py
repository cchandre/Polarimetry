"""File readers for TIFF stacks, segmentation masks, ROIs, figures, and CSV/registration files."""

from __future__ import annotations

import csv
import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import joblib
import numpy as np
import roifile
from PIL import Image

from pypolar.core.models import DataStack, Stack, roi_imagej_to_pypolar


def load_tiff_stack(file: Path, default_dark: Optional[float] = None) -> Stack:
    """Load a multi-page (or single-frame) TIFF file into a :class:`Stack`.

    Floating-point images are linearly rescaled to 16-bit unsigned integers
    matching PyPOLAR's original normalization behavior.
    """
    file = Path(file)
    try:
        import cv2

        ok, frames = cv2.imreadmulti(str(file), [], cv2.IMREAD_ANYDEPTH)
        if not ok or not frames:
            raise ValueError(f"OpenCV could not read TIFF stack from {file}")
        arr = np.asarray(frames)
    except Exception:
        import tifffile

        arr = np.asarray(tifffile.imread(str(file)))

    if arr.ndim == 2:
        arr = arr[np.newaxis, :, :]
    elif arr.ndim != 3:
        raise ValueError(f"Expected 2D or 3D TIFF stack, got shape {arr.shape}")

    nangle, height, width = arr.shape
    if not np.issubdtype(arr.dtype, np.integer):
        arr_f = np.asarray(arr, dtype=np.float64)
        finite = arr_f[np.isfinite(arr_f)]
        if finite.size:
            vmin = float(np.min(finite))
            vmax = float(np.max(finite))
            span = vmax - vmin
            if span > 0:
                clean = np.nan_to_num(arr_f, nan=vmin, posinf=vmax, neginf=vmin)
                stack_vals = np.clip(
                    65535.0 * (clean - vmin) / span, 0.0, 65535.0
                ).astype(np.uint16)
            else:
                stack_vals = np.zeros_like(arr, dtype=np.uint16)
        else:
            stack_vals = np.zeros_like(arr, dtype=np.uint16)
    else:
        stack_vals = arr

    stack = Stack(file)
    stack.values = stack_vals
    stack.height = int(height)
    stack.width = int(width)
    stack.nangle = int(nangle)
    stack.display = "{:.0f}"
    if default_dark is not None:
        stack.dark = float(default_dark)
    return stack


def load_mask_file(mask_folder: Path, datastack: DataStack) -> Optional[np.ndarray]:
    """Load and normalize a ``.png`` segmentation mask matching ``datastack.name``."""
    mask_file = (Path(mask_folder) / datastack.name).with_suffix(".png")
    if not mask_file.exists():
        return None
    with Image.open(mask_file) as im:
        im_binarized = np.asarray(im, dtype=np.float64)
    if im_binarized.ndim == 3:
        im_binarized = im_binarized[..., 0]
    peak = float(np.amax(im_binarized))
    return im_binarized / peak if peak > 0 else np.zeros_like(im_binarized)


def load_rois_from_file(file: Path) -> List[Dict[str, Any]]:
    """Load ROIs from a ``.pyroi``, ImageJ ``.zip``, or ImageJ ``.roi`` file."""
    file = Path(file)
    suffix = file.suffix.lower()
    if suffix == ".pyroi":
        with file.open("rb") as fh:
            return list(pickle.load(fh))
    if suffix == ".zip":
        rois_imagej = roifile.roiread(file)
        if not isinstance(rois_imagej, list):
            rois_imagej = [rois_imagej]
        return [
            roi_imagej_to_pypolar(roi, idx + 1)
            for idx, roi in enumerate(rois_imagej)
        ]
    if suffix == ".roi":
        return [roi_imagej_to_pypolar(roifile.ImagejRoi.fromfile(file), 1)]
    return []


def load_rois_for_stack(
    roi_folder: Path, stack_name: str
) -> Optional[List[Dict[str, Any]]]:
    """Find and load ROIs matching ``stack_name`` (``.pyroi``, ``.zip``, or ``.roi``)."""
    base = Path(roi_folder) / stack_name
    for suffix in (".pyroi", ".zip", ".roi"):
        candidate = base.with_suffix(suffix)
        if candidate.exists():
            return load_rois_from_file(candidate)
    return None


def has_mask_or_roi(stack_path: Path) -> bool:
    """Return ``True`` if a sidecar mask (``.png``) or ROI file exists for ``stack_path``."""
    return any(
        stack_path.with_suffix(ext).exists()
        for ext in (".png", ".roi", ".pyroi", ".zip")
    )


def load_pyfig(file: Path) -> Any:
    """Deserialize a saved PyPOLAR ``.pyfig`` Matplotlib figure."""
    with Path(file).open("rb") as fh:
        return pickle.load(fh)


def load_registration(file: Path) -> Dict[str, Any]:
    """Load a 4POLAR ``.pyreg`` registration file saved with ``joblib``."""
    with Path(file).open("rb") as fh:
        return joblib.load(fh)


def read_csv(file: Path) -> Tuple[List[str], List[List[str]]]:
    """Read a CSV file and return ``(header, rows)``."""
    with Path(file).open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        rows = list(reader)
    return header, rows


TIFF_SUFFIXES = frozenset({".tif", ".tiff"})
ROI_SUFFIXES = frozenset({".pyroi", ".roi", ".zip"})


@dataclass(frozen=True)
class DropPayload:
    """Classification of local filesystem paths dropped onto the PyPOLAR window."""

    kind: str
    paths: List[Path] = field(default_factory=list)
    source: Optional[Path] = None


def list_tiff_files(folder: Path) -> List[Path]:
    """Return all ``.tif`` / ``.tiff`` files in ``folder`` sorted case-insensitively."""
    return sorted(
        (
            p
            for p in Path(folder).iterdir()
            if p.is_file()
            and not p.name.startswith(".")
            and p.suffix.lower() in TIFF_SUFFIXES
        ),
        key=lambda p: p.name.lower(),
    )


def classify_dropped_paths(paths: Sequence[Path]) -> DropPayload:
    """Classify one or more dropped filesystem paths into a PyPOLAR load action.

    Supported payloads:
    - A single directory containing TIFF stacks -> ``'tiff_folder'`` (or ``'empty_folder'``)
    - One TIFF file -> ``'tiff_file'``
    - Multiple TIFF files -> ``'tiff_files'``
    - A ``.pyfig`` file -> ``'pyfig'``
    - A ``.pyroi``, ``.roi``, or ``.zip`` file -> ``'roi_file'``
    - A ``.pyreg`` file -> ``'pyreg'``
    - A ``.json`` parameters file -> ``'parameters'``
    """
    existing = [Path(p) for p in paths if Path(p).exists()]
    if not existing:
        return DropPayload(kind="unsupported")

    # Directory drop (take the first dropped directory)
    dirs = [p for p in existing if p.is_dir()]
    if dirs:
        folder = dirs[0]
        tiffs = list_tiff_files(folder)
        if tiffs:
            return DropPayload(kind="tiff_folder", paths=tiffs, source=folder)
        return DropPayload(kind="empty_folder", paths=[], source=folder)

    # TIFF stack(s)
    tiffs = sorted(p for p in existing if p.suffix.lower() in TIFF_SUFFIXES)
    if len(tiffs) == 1:
        return DropPayload(kind="tiff_file", paths=tiffs, source=tiffs[0])
    if len(tiffs) > 1:
        return DropPayload(kind="tiff_files", paths=tiffs, source=tiffs[0].parent)

    first = existing[0]
    suffix = first.suffix.lower()
    if suffix == ".pyfig":
        return DropPayload(kind="pyfig", paths=[first], source=first)
    if suffix in ROI_SUFFIXES:
        return DropPayload(kind="roi_file", paths=[first], source=first)
    if suffix == ".pyreg":
        return DropPayload(kind="pyreg", paths=[first], source=first)
    if suffix == ".json":
        return DropPayload(kind="parameters", paths=[first], source=first)

    return DropPayload(kind="unsupported", paths=existing, source=first)
