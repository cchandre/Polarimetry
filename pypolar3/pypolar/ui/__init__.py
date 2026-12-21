"""PySide6 graphical user interface components and main application entry point."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pypolar.ui.app import Polarimetry, main
    from pypolar.ui.colorbar_dialog import ColorbarDialog, ColorbarFigureWindow
    from pypolar.ui.dialogs import (
        CalibrationDialog,
        CalibrationMatrixDialog,
        CalibrationWorker,
        CropManagerDialog,
        RegistrationParamsDialog,
        RegistrationQualityDialog,
    )
    from pypolar.ui.results_panel import DockedFiguresWidget, SummaryTableWidget
    from pypolar.ui.roi_dialogs import (
        EnlargeROIDialog,
        RotateROIDialog,
        ScaleROIDialog,
        SpecifyROIDialog,
        TranslateROIDialog,
    )
    from pypolar.ui.roi_manager import ROIManager
    from pypolar.ui.settings import AppSettings, SettingsStore
    from pypolar.ui.widgets import (
        ActionPromptDialog,
        CardFrame,
        ColormapSwatch,
        IconRegistry,
        IconToolButton,
        IntensityHistogramWidget,
        SectionLabel,
        ToggleSwitch,
        load_tinted_icon,
        prompt_action,
    )
    from pypolar.ui.workers import (
        BatchAnalysisWorker,
        RegistrationOptimizeWorker,
    )

__all__ = [
    "ActionPromptDialog",
    "AppSettings",
    "BatchAnalysisWorker",
    "CalibrationDialog",
    "CalibrationMatrixDialog",
    "CalibrationWorker",
    "CardFrame",
    "ColorbarDialog",
    "ColorbarFigureWindow",
    "ColormapSwatch",
    "CropManagerDialog",
    "DockedFiguresWidget",
    "EnlargeROIDialog",
    "IconRegistry",
    "IconToolButton",
    "IntensityHistogramWidget",
    "Polarimetry",
    "ROIManager",
    "RegistrationOptimizeWorker",
    "RegistrationParamsDialog",
    "RegistrationQualityDialog",
    "RotateROIDialog",
    "ScaleROIDialog",
    "SectionLabel",
    "SettingsStore",
    "SpecifyROIDialog",
    "SummaryTableWidget",
    "ToggleSwitch",
    "TranslateROIDialog",
    "load_tinted_icon",
    "main",
    "prompt_action",
]

_LAZY_IMPORTS = {
    "Polarimetry": "pypolar.ui.app",
    "main": "pypolar.ui.app",
    "ColorbarDialog": "pypolar.ui.colorbar_dialog",
    "ColorbarFigureWindow": "pypolar.ui.colorbar_dialog",
    "CalibrationDialog": "pypolar.ui.dialogs",
    "CalibrationMatrixDialog": "pypolar.ui.dialogs",
    "CalibrationWorker": "pypolar.ui.dialogs",
    "CropManagerDialog": "pypolar.ui.dialogs",
    "RegistrationParamsDialog": "pypolar.ui.dialogs",
    "RegistrationQualityDialog": "pypolar.ui.dialogs",
    "DockedFiguresWidget": "pypolar.ui.results_panel",
    "SummaryTableWidget": "pypolar.ui.results_panel",
    "EnlargeROIDialog": "pypolar.ui.roi_dialogs",
    "RotateROIDialog": "pypolar.ui.roi_dialogs",
    "ScaleROIDialog": "pypolar.ui.roi_dialogs",
    "SpecifyROIDialog": "pypolar.ui.roi_dialogs",
    "TranslateROIDialog": "pypolar.ui.roi_dialogs",
    "ROIManager": "pypolar.ui.roi_manager",
    "AppSettings": "pypolar.ui.settings",
    "SettingsStore": "pypolar.ui.settings",
    "BatchAnalysisWorker": "pypolar.ui.workers",
    "RegistrationOptimizeWorker": "pypolar.ui.workers",
    "ActionPromptDialog": "pypolar.ui.widgets",
    "CardFrame": "pypolar.ui.widgets",
    "ColormapSwatch": "pypolar.ui.widgets",
    "IconRegistry": "pypolar.ui.widgets",
    "IconToolButton": "pypolar.ui.widgets",
    "IntensityHistogramWidget": "pypolar.ui.widgets",
    "SectionLabel": "pypolar.ui.widgets",
    "ToggleSwitch": "pypolar.ui.widgets",
    "load_tinted_icon": "pypolar.ui.widgets",
    "prompt_action": "pypolar.ui.widgets",
}


def __getattr__(name: str) -> Any:
    module_name = _LAZY_IMPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    module = importlib.import_module(module_name)
    return getattr(module, name)
