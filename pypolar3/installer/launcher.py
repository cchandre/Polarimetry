"""Frozen-app entry point used by PyInstaller to launch PyPOLAR."""

from __future__ import annotations

import multiprocessing

from pypolar import main

if __name__ == "__main__":
    # Required on Windows/macOS frozen bundles if multiprocessing is ever spawned
    multiprocessing.freeze_support()
    main()
