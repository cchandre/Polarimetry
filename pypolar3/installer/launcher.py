"""Frozen-app entry point used by PyInstaller to launch PyPOLAR."""

from __future__ import annotations

import multiprocessing
import os
import sys

from pypolar import main


def _ensure_frozen_stdio() -> None:
    """Ensure ``sys.stdout`` / ``sys.stderr`` are writable in Windows GUI-frozen builds."""
    if not (sys.platform.startswith("win") and getattr(sys, "frozen", False)):
        return
    if sys.stdout is not None and sys.stderr is not None:
        return
    attached = False
    try:
        import ctypes

        attached = bool(ctypes.windll.kernel32.AttachConsole(-1))  # type: ignore[attr-defined]
    except Exception:
        attached = False
    target = "CONOUT$" if attached else os.devnull
    if sys.stdout is None:
        try:
            sys.stdout = open(target, "w", encoding="utf-8", errors="replace")
        except OSError:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        try:
            sys.stderr = open(target, "w", encoding="utf-8", errors="replace")
        except OSError:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")


if __name__ == "__main__":
    # Required on Windows/macOS frozen bundles if multiprocessing is ever spawned
    multiprocessing.freeze_support()
    _ensure_frozen_stdio()
    main()
