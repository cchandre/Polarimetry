"""Background ``QThread`` workers keeping the PyPOLAR UI responsive."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
from PySide6.QtCore import QThread, Signal

from pypolar.core.batch import (
    BatchJobConfig,
    ProcessedStackResult,
    process_single_stack,
)
from pypolar.core.models import Stack
from pypolar.core.registration import (
    AlignmentResult,
    optimize_quadrant_alignment,
)

logger = logging.getLogger(__name__)


class BatchAnalysisWorker(QThread):
    """Run single-file or folder batch polarimetry analysis off the GUI thread.

    Matplotlib figures are never created inside this worker; instead each
    completed :class:`ProcessedStackResult` is emitted via
    :attr:`stack_processed` so the main Qt thread can safely plot/save figures.
    """

    progress = Signal(int, int, str)
    stack_processed = Signal(object)
    stack_failed = Signal(str, str)
    finished_batch = Signal(int, int, bool)

    def __init__(
        self,
        files: Sequence[Path],
        config: BatchJobConfig,
        *,
        preloaded_stack: Optional[Stack] = None,
        preloaded_rois: Optional[List[Dict[str, Any]]] = None,
        preloaded_mask: Optional[np.ndarray] = None,
        preloaded_contours: Optional[List[np.ndarray]] = None,
        parent: Optional[Any] = None,
    ) -> None:
        super().__init__(parent)
        self._files = list(files)
        self._config = config
        self._preloaded_stack = preloaded_stack
        self._preloaded_rois = preloaded_rois
        self._preloaded_mask = preloaded_mask
        self._preloaded_contours = preloaded_contours
        self._cancelled = False

    def cancel(self) -> None:
        """Request cooperative cancellation before the next stack starts."""
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self) -> None:
        total = len(self._files)
        completed = 0
        emitted = False
        try:
            for idx, file in enumerate(self._files, start=1):
                if self._cancelled:
                    emitted = True
                    self.finished_batch.emit(completed, total, True)
                    return

                self.progress.emit(idx - 1, total, f"Analyzing {idx}/{total}: {file.name}")
                try:
                    use_preloaded = idx == 1 and self._preloaded_stack is not None
                    result: ProcessedStackResult = process_single_stack(
                        file,
                        self._config,
                        preloaded_stack=self._preloaded_stack if use_preloaded else None,
                        preloaded_rois=self._preloaded_rois if use_preloaded else None,
                        preloaded_mask=self._preloaded_mask if use_preloaded else None,
                        preloaded_contours=(
                            self._preloaded_contours if use_preloaded else None
                        ),
                    )
                except Exception as exc:
                    logger.exception("Analysis failed for %s: %s", file, exc)
                    self.stack_failed.emit(file.name, str(exc))
                    continue

                completed += 1
                self.stack_processed.emit(result)
                self.progress.emit(idx, total, f"Finished {idx}/{total}: {file.name}")

            emitted = True
            self.finished_batch.emit(completed, total, self._cancelled)
        except Exception as exc:
            logger.exception("Unexpected error in BatchAnalysisWorker: %s", exc)
            self.stack_failed.emit("Batch", str(exc))
        finally:
            if not emitted:
                self.finished_batch.emit(completed, total, self._cancelled)


class RegistrationOptimizeWorker(QThread):
    """Run 2-stage 4POLAR SIFT + homography optimization off the GUI thread."""

    progress = Signal(int, int, str)
    finished_ok = Signal(object)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(
        self,
        quadrant_images: Sequence[np.ndarray],
        beads_stem: str,
        radius: int,
        centers: np.ndarray,
        *,
        refine_homographies: bool = True,
        parent: Optional[Any] = None,
    ) -> None:
        super().__init__(parent)
        self._quadrant_images = list(quadrant_images)
        self._beads_stem = beads_stem
        self._radius = int(radius)
        self._centers = centers
        self._refine = refine_homographies
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            result: AlignmentResult = optimize_quadrant_alignment(
                self._quadrant_images,
                beads_stem=self._beads_stem,
                radius=self._radius,
                centers=self._centers,
                refine_homographies=self._refine,
                progress_callback=lambda cur, tot, msg: self.progress.emit(
                    cur, tot, msg
                ),
                should_cancel=lambda: self._cancelled,
            )
            if self._cancelled:
                self.cancelled.emit()
                return
            self.finished_ok.emit(result)
        except Exception as exc:
            if self._cancelled:
                self.cancelled.emit()
                return
            logger.warning("4POLAR registration optimization failed: %s", exc)
            self.failed.emit(str(exc))
