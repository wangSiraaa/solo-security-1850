"""剪纸馆透明件、禁展馆徽与领片安全审查。

本子包在既有声明式方格引擎之上建模三件事：

1. 每张锁版透明件的真实墨格由 ``subtitle_studio.engine`` 执行包内声明读出，
   不按片名猜测、不内置硬编码图形；
2. 展框内多片透片按各自公布的摆放位置取并集，核对是否覆盖某个完整的
   未开放馆徽轮廓，并保留使轮廓完整的具体片单与轮廓版本；
3. 领片席按所选真实发片办法（公共套件 / 逐户台账）发放透明件，任何单个人
   持有的并集都不得拼出未经批准的完整馆徽。
"""

from .audit import FrameAudit, FrameAuditor
from .desk import Denial, LoanDesk, LoanResult
from .grid import CellSet, GridPlate, render_plate_cells
from .registry import (
    ContourVersion,
    PlateRevision,
    Registry,
    SecurityRegistry,
)

__all__ = [
    "CellSet",
    "GridPlate",
    "render_plate_cells",
    "ContourVersion",
    "PlateRevision",
    "Registry",
    "SecurityRegistry",
    "FrameAudit",
    "FrameAuditor",
    "LoanDesk",
    "LoanResult",
    "Denial",
]
