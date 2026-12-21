"""Matplotlib plotting, zoom-linking, and Qt toolbar components for PyPOLAR."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pypolar.plotting.colorbar import (
        COLORBAR_VARIABLES,
        ColorbarSpec,
        ColorbarVariableInfo,
        build_colorbar_figure,
        save_colorbar_figure,
    )
    from pypolar.plotting.figures import (
        PlotOptions,
        add_roi_patches,
        build_sticks_collection,
        fit_axes_to_image,
        plot_calibration_results,
        plot_composite,
        plot_histogram,
        plot_individual_fit,
        plot_intensity,
        plot_registration_quality,
        plot_sticks,
        update_histogram_bins_on_figures,
    )
    from pypolar.plotting.links import FigureLinkManager
    from pypolar.plotting.toolbar import PyPOLARCanvasWidget, PyPOLARToolbar

__all__ = [
    "COLORBAR_VARIABLES",
    "ColorbarSpec",
    "ColorbarVariableInfo",
    "FigureLinkManager",
    "PlotOptions",
    "PyPOLARCanvasWidget",
    "PyPOLARToolbar",
    "add_roi_patches",
    "build_colorbar_figure",
    "build_sticks_collection",
    "fit_axes_to_image",
    "plot_calibration_results",
    "plot_composite",
    "plot_histogram",
    "plot_individual_fit",
    "plot_intensity",
    "plot_registration_quality",
    "plot_sticks",
    "save_colorbar_figure",
    "update_histogram_bins_on_figures",
]

_LAZY_IMPORTS = {
    "COLORBAR_VARIABLES": "pypolar.plotting.colorbar",
    "ColorbarSpec": "pypolar.plotting.colorbar",
    "ColorbarVariableInfo": "pypolar.plotting.colorbar",
    "build_colorbar_figure": "pypolar.plotting.colorbar",
    "save_colorbar_figure": "pypolar.plotting.colorbar",
    "FigureLinkManager": "pypolar.plotting.links",
    "PlotOptions": "pypolar.plotting.figures",
    "add_roi_patches": "pypolar.plotting.figures",
    "build_sticks_collection": "pypolar.plotting.figures",
    "fit_axes_to_image": "pypolar.plotting.figures",
    "plot_calibration_results": "pypolar.plotting.figures",
    "plot_composite": "pypolar.plotting.figures",
    "plot_histogram": "pypolar.plotting.figures",
    "plot_individual_fit": "pypolar.plotting.figures",
    "plot_intensity": "pypolar.plotting.figures",
    "plot_registration_quality": "pypolar.plotting.figures",
    "plot_sticks": "pypolar.plotting.figures",
    "update_histogram_bins_on_figures": "pypolar.plotting.figures",
    "PyPOLARCanvasWidget": "pypolar.plotting.toolbar",
    "PyPOLARToolbar": "pypolar.plotting.toolbar",
}


def __getattr__(name: str) -> Any:
    module_name = _LAZY_IMPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    module = importlib.import_module(module_name)
    return getattr(module, name)
