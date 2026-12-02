"""Restricted declarative grid-font importer and safe subtitle compositor."""

from .errors import (
    BudgetExceeded,
    CanvasOverflow,
    CycleDetected,
    PackageFormatError,
    PackageQuotaError,
    StaleAdmissionError,
    StudioError,
)
from .studio import FontStudio

# Descriptive aliases for integrators looking for an importer/compositor.
FontImporter = FontStudio
SubtitleCompositor = FontStudio
from .profiles import LayoutProfile, MachinePolicy

# 剪纸馆透明件聚合安全子系统（格图仍由声明引擎真实读出）。
from .museum import (
    CellSet,
    ContourVersion,
    Denial,
    FrameAudit,
    FrameAuditor,
    GridPlate,
    LoanDesk,
    LoanResult,
    PlateRevision,
    Registry,
)

__all__ = [
    "FontStudio",
    "FontImporter",
    "SubtitleCompositor",
    "LayoutProfile",
    "MachinePolicy",
    "StudioError",
    "PackageFormatError",
    "PackageQuotaError",
    "StaleAdmissionError",
    "BudgetExceeded",
    "CanvasOverflow",
    "CycleDetected",
    "CellSet",
    "GridPlate",
    "ContourVersion",
    "PlateRevision",
    "Registry",
    "FrameAudit",
    "FrameAuditor",
    "LoanDesk",
    "LoanResult",
    "Denial",
]

__version__ = "1.0.0"
