"""File readers for TIFF stacks, segmentation masks, ROIs, figures, and CSV/registration files."""

from __future__ import annotations

import csv
import io
import json
import pickle
import zipfile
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
    is_rgb_tiff: Optional[bool] = None
    try:
        import tifffile

        with tifffile.TiffFile(str(file)) as tf:
            arr = np.asarray(tf.asarray())
            if tf.pages:
                first_page = tf.pages[0]
                is_rgb_tiff = (
                    first_page.photometric == tifffile.PHOTOMETRIC.RGB
                    and int(getattr(first_page, "samplesperpixel", 1)) in (3, 4)
                    and len(tf.pages) == 1
                )
    except Exception:
        import cv2

        ok, frames = cv2.imreadmulti(str(file), [], cv2.IMREAD_ANYDEPTH)
        if not ok or not frames:
            raise ValueError(f"Could not read TIFF stack from {file}")
        arr = np.asarray(frames)

    if arr.ndim == 2:
        arr = arr[np.newaxis, :, :]
    elif arr.ndim == 3:
        # Collapse true RGB/RGBA single-frame TIFFs to luminance without corrupting
        # 3- or 4-angle monochrome polarization stacks.
        collapse_rgb = (
            is_rgb_tiff
            if is_rgb_tiff is not None
            else (arr.shape[2] in (3, 4) and arr.shape[0] > 4 and arr.shape[1] > 4)
        )
        if collapse_rgb and arr.shape[2] in (3, 4):
            rgb = arr[..., :3].astype(np.float64)
            arr = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2])[
                np.newaxis, :, :
            ]
    else:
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


def list_mask_files(folder: Path) -> List[Path]:
    """Return all non-hidden ``.png`` mask files in ``folder`` sorted case-insensitively."""
    return sorted(
        (
            p
            for p in Path(folder).iterdir()
            if p.is_file()
            and not p.name.startswith(".")
            and p.suffix.lower() == ".png"
        ),
        key=lambda p: p.name.lower(),
    )


def list_roi_files(folder: Path) -> List[Path]:
    """Return all non-hidden ROI files (``.pyroi``, ``.roi``, ``.zip``) in ``folder``."""
    return sorted(
        (
            p
            for p in Path(folder).iterdir()
            if p.is_file()
            and not p.name.startswith(".")
            and p.suffix.lower() in ROI_SUFFIXES
        ),
        key=lambda p: p.name.lower(),
    )


def load_mask_from_file(mask_file: Path) -> np.ndarray:
    """Load and normalize a ``.png`` segmentation mask from ``mask_file``."""
    with Image.open(Path(mask_file)) as im:
        if im.mode == "P":
            im = im.convert("RGB")
        elif im.mode == "LA":
            im = im.convert("L")
        im_binarized = np.asarray(im, dtype=np.float64)
    if im_binarized.ndim == 3:
        im_binarized = im_binarized[..., 0]
    peak = float(np.amax(im_binarized))
    return im_binarized / peak if peak > 0 else np.zeros_like(im_binarized)


def load_and_validate_mask_file(
    mask_file: Path, expected_shape: Tuple[int, int]
) -> np.ndarray:
    """Load a ``.png`` mask and verify it is a valid binary mask matching ``expected_shape``.

    Raises :class:`ValueError` with a user-facing explanation if the file is
    unreadable, not a binary segmentation mask, empty, or has mismatched
    dimensions compared to ``expected_shape = (height, width)``.
    """
    path = Path(mask_file)
    try:
        with Image.open(path) as im:
            if im.mode == "P":
                im = im.convert("RGB")
            elif im.mode == "LA":
                im = im.convert("L")
            raw = np.asarray(im)
    except Exception as exc:
        raise ValueError(
            f"'{path.name}' could not be read as a valid PNG image:\n{exc}"
        ) from exc

    if raw.ndim == 2:
        plane = raw.astype(np.float64)
    elif raw.ndim == 3 and raw.shape[2] in (3, 4):
        if not (
            np.array_equal(raw[..., 0], raw[..., 1])
            and np.array_equal(raw[..., 0], raw[..., 2])
        ):
            raise ValueError(
                f"'{path.name}' is a color image, not a binary segmentation mask."
            )
        plane = raw[..., 0].astype(np.float64)
    else:
        raise ValueError(
            f"'{path.name}' has unsupported image shape {raw.shape} for a 2D mask."
        )

    expected_h, expected_w = int(expected_shape[0]), int(expected_shape[1])
    if plane.shape != (expected_h, expected_w):
        raise ValueError(
            f"Mask dimensions ({plane.shape[1]} \u00D7 {plane.shape[0]} px) do not match "
            f"the opened stack ({expected_w} \u00D7 {expected_h} px)."
        )

    if not np.all(np.isfinite(plane)):
        raise ValueError(f"'{path.name}' contains non-finite pixel values.")

    unique_vals = np.unique(plane)
    if unique_vals.size > 2:
        raise ValueError(
            f"'{path.name}' is not a binary mask (found {unique_vals.size} distinct "
            "pixel values; expected at most 2)."
        )
    if unique_vals.size == 2 and float(unique_vals[0]) != 0.0:
        raise ValueError(
            f"'{path.name}' is not a binary mask (background pixels must be 0, "
            f"found values {unique_vals[0]:g} and {unique_vals[1]:g})."
        )

    peak = float(np.amax(plane))
    if peak <= 0.0:
        raise ValueError(
            f"'{path.name}' is empty (contains no non-zero foreground pixels)."
        )
    return plane / peak


def resolve_mask_for_stack(
    mask_source: Path, stack_name: str, *, enforce_match: bool = False
) -> Optional[Path]:
    """Resolve the ``.png`` mask file for ``stack_name`` from a file or folder.

    - A single mask file (or a folder containing exactly one ``.png`` mask) is
      used directly without requiring its filename to match ``stack_name``.
    - A folder with multiple (or zero) masks looks for ``<stack_stem>.png``;
      when ``enforce_match=True`` (batch analysis), a missing match raises
      :class:`FileNotFoundError`.
    """
    source = Path(mask_source)
    if source.is_file():
        return source
    if not source.is_dir():
        if enforce_match:
            raise FileNotFoundError(
                f"Mask source '{source}' does not exist for stack '{stack_name}'."
            )
        return None
    candidate = (source / stack_name).with_suffix(".png")
    if candidate.exists():
        return candidate
    pngs = list_mask_files(source)
    target_stem = Path(stack_name).stem.lower()
    for p in pngs:
        if p.stem.lower() == target_stem:
            return p
    if len(pngs) == 1:
        return pngs[0]
    if enforce_match:
        raise FileNotFoundError(
            f"No matching mask '{candidate.name}' found in '{source}' for stack '{stack_name}'."
        )
    return None


def load_mask_file(
    mask_folder: Path, datastack: DataStack, *, enforce_match: bool = False
) -> Optional[np.ndarray]:
    """Load and normalize a ``.png`` segmentation mask for ``datastack``."""
    resolved = resolve_mask_for_stack(
        mask_folder, datastack.name, enforce_match=enforce_match
    )
    if resolved is None:
        return None
    return load_mask_from_file(resolved)


def _deserialize_roi_entry(raw: Dict[str, Any], default_indx: int) -> Dict[str, Any]:
    verts = np.asarray(raw.get("vertices", [[], []]), dtype=float)
    raw_lbl = raw.get("label")
    if isinstance(raw_lbl, (list, tuple)) and len(raw_lbl) >= 2:
        lbl = (float(raw_lbl[0]), float(raw_lbl[1]))
    elif verts.ndim == 2 and verts.shape[0] >= 2 and verts.shape[1] >= 1:
        lbl = (float(verts[0, 0]), float(verts[1, 0]))
    else:
        lbl = (0.0, 0.0)
    raw_ilow = raw.get("ILow", "")
    ilow_val: Any = (
        raw_ilow if isinstance(raw_ilow, (int, float)) else str(raw_ilow or "")
    )
    entry: Dict[str, Any] = {
        "indx": int(raw.get("indx", default_indx)),
        "label": lbl,
        "vertices": verts,
        "ILow": ilow_val,
        "label 1": str(raw.get("label 1", "")),
        "label 2": str(raw.get("label 2", "")),
        "label 3": str(raw.get("label 3", "")),
        "select": bool(raw.get("select", True)),
    }
    if "shape" in raw and raw["shape"] is not None:
        entry["shape"] = str(raw["shape"])
    if "angle" in raw and raw["angle"] is not None:
        entry["angle"] = float(raw["angle"])
    return entry


def load_rois_from_file(file: Path) -> List[Dict[str, Any]]:
    """Load ROIs from a ``.pyroi`` (JSON or legacy pickle), ImageJ ``.zip``, or ``.roi`` file."""
    file = Path(file)
    suffix = file.suffix.lower()
    if suffix == ".pyroi":
        raw_bytes = file.read_bytes()
        stripped = raw_bytes.lstrip()
        if stripped.startswith((b"{", b"[")):
            parsed = json.loads(raw_bytes.decode("utf-8"))
            raw_list = parsed.get("rois", []) if isinstance(parsed, dict) else parsed
            if not isinstance(raw_list, list):
                raise ValueError(f"Invalid JSON ROI payload in '{file.name}'.")
            return [
                _deserialize_roi_entry(item, idx)
                for idx, item in enumerate(raw_list, start=1)
                if isinstance(item, dict)
            ]
        return list(pickle.loads(raw_bytes))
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


def resolve_rois_for_stack(
    roi_source: Path, stack_name: str, *, enforce_match: bool = False
) -> Optional[Path]:
    """Resolve the ROI file (``.pyroi``/``.zip``/``.roi``) for ``stack_name``.

    - A single ROI file (or a folder containing exactly one ROI file) is used
      directly without requiring its filename to match ``stack_name``.
    - A folder with multiple (or zero) ROI files looks for ``<stack_stem>``
      with ``.pyroi``, ``.zip``, or ``.roi``; when ``enforce_match=True``
      (batch analysis), a missing match raises :class:`FileNotFoundError`.
    """
    source = Path(roi_source)
    if source.is_file():
        return source
    if not source.is_dir():
        if enforce_match:
            raise FileNotFoundError(
                f"ROI source '{source}' does not exist for stack '{stack_name}'."
            )
        return None
    base = source / stack_name
    for suffix in (".pyroi", ".zip", ".roi"):
        candidate = base.with_suffix(suffix)
        if candidate.exists():
            return candidate
    roi_files = list_roi_files(source)
    target_stem = Path(stack_name).stem.lower()
    for suffix in (".pyroi", ".zip", ".roi"):
        for p in roi_files:
            if p.stem.lower() == target_stem and p.suffix.lower() == suffix:
                return p
    if len(roi_files) == 1:
        return roi_files[0]
    if enforce_match:
        stem = Path(stack_name).stem
        raise FileNotFoundError(
            f"No matching ROI file ('{stem}.pyroi/.roi/.zip') found in '{source}' for stack '{stack_name}'."
        )
    return None


def load_rois_for_stack(
    roi_folder: Path, stack_name: str, *, enforce_match: bool = False
) -> Optional[List[Dict[str, Any]]]:
    """Find and load ROIs for ``stack_name`` (``.pyroi``, ``.zip``, or ``.roi``)."""
    resolved = resolve_rois_for_stack(
        roi_folder, stack_name, enforce_match=enforce_match
    )
    if resolved is None:
        return None
    return load_rois_from_file(resolved)


def has_mask_or_roi(stack_path: Path) -> bool:
    """Return ``True`` if a sidecar mask (``.png``) or ROI file exists for ``stack_path``."""
    if any(
        stack_path.with_suffix(ext).exists()
        for ext in (".png", ".roi", ".pyroi", ".zip")
    ):
        return True
    parent = stack_path.parent
    if not parent.is_dir():
        return False
    target_stem = stack_path.stem.lower()
    valid_exts = {".png", ".roi", ".pyroi", ".zip"}
    return any(
        p.is_file() and p.stem.lower() == target_stem and p.suffix.lower() in valid_exts
        for p in parent.iterdir()
    )


def load_pyfig(
    file: Path,
    *,
    docked: bool = False,
    link_manager: Optional[Any] = None,
    theme_mode: Optional[str] = None,
) -> Any:
    """Load a saved PyPOLAR ``.pyfig`` figure (v3 ZIP container or legacy pickle)."""
    from pypolar.io.pyfig import load_pyfig as _load_pyfig

    return _load_pyfig(
        Path(file),
        docked=docked,
        link_manager=link_manager,
        theme_mode=theme_mode,
    )


def load_registration(file: Path) -> Dict[str, Any]:
    """Load a 4POLAR ``.pyreg`` registration file (v3 ZIP container or legacy ``joblib``)."""
    path = Path(file)
    with path.open("rb") as fh:
        magic = fh.read(4)
    if magic == b"PK\x03\x04":
        with zipfile.ZipFile(path, mode="r") as zf:
            if "manifest.json" in zf.namelist():
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                if manifest.get("format") == "pypolar-pyreg":
                    arrays: Dict[str, np.ndarray] = {}
                    if "arrays.npz" in zf.namelist():
                        with np.load(
                            io.BytesIO(zf.read("arrays.npz")), allow_pickle=False
                        ) as npz:
                            for key in npz.files:
                                arrays[key] = npz[key]
                    h_count = int(manifest.get("homography_count", 0))
                    homographies = [
                        arrays[f"homography_{idx}"]
                        for idx in range(h_count)
                        if f"homography_{idx}" in arrays
                    ]
                    return {
                        "name_beads": str(manifest.get("name_beads", "")),
                        "radius": int(manifest["radius"]),
                        "centers": arrays["centers"],
                        "homographies": homographies,
                    }
    with path.open("rb") as fh:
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
    - One or more ``.pyfig`` files -> ``'pyfig'``
    - A ``.pyroi``, ``.roi``, or ``.zip`` file -> ``'roi_file'``
    - A ``.png`` segmentation mask -> ``'mask_file'``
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

    # Saved PyPOLAR figure(s)
    pyfigs = sorted(
        (p for p in existing if p.suffix.lower() == ".pyfig"),
        key=lambda p: p.name.lower(),
    )
    if pyfigs:
        return DropPayload(kind="pyfig", paths=pyfigs, source=pyfigs[0])

    first = existing[0]
    suffix = first.suffix.lower()
    if suffix in ROI_SUFFIXES:
        return DropPayload(kind="roi_file", paths=[first], source=first)
    if suffix == ".png":
        return DropPayload(kind="mask_file", paths=[first], source=first)
    if suffix == ".pyreg":
        return DropPayload(kind="pyreg", paths=[first], source=first)
    if suffix == ".json":
        return DropPayload(kind="parameters", paths=[first], source=first)

    return DropPayload(kind="unsupported", paths=existing, source=first)
