"""PyPOLAR: Analysis of polarization-resolved microscopy data."""

from __future__ import annotations

import sys
from typing import Optional, Sequence

from pypolar.config import __version__, __version_date__

__all__ = ["__version__", "__version_date__", "main"]


def main(argv: Optional[Sequence[str]] = None) -> None:
    """Launch the PyPOLAR desktop GUI, or run headless CLI mode when CLI flags are passed."""
    args = list(sys.argv[1:] if argv is None else argv)
    from pypolar.cli import run_cli, should_use_cli

    if should_use_cli(args):
        raise SystemExit(run_cli(args))

    from pypolar.ui.app import main as _run_app

    _run_app()
