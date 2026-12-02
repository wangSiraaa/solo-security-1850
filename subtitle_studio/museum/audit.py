"""展框核件：透片并集是否拼出完整的未开放馆徽。

核件方不看片名，只看每张片在展框中的真实墨格并集：

* 单张片核对没有意义——禁展轮廓由多片叠加才可能完整；
* 名称也不能作为依据——合成片、改版片与旧片可能同名不同图，一切以修订内容
  哈希与真实格集合为准；
* 内审报告必须能直接查到“哪几片使轮廓完整”，以及每个轮廓格由谁覆盖。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .grid import Cell, CellSet, PlacedPlate, union_cells
from .registry import ContourVersion, Registry


@dataclass
class ContourCoverage:
    emblem_id: str
    version: str
    released: bool
    total_cells: int
    covered_cells: int
    missing_cells: list[Cell]
    complete: bool
    # 使该轮廓达到完整所需的片（按 plate_id@revision 记录），不完整时为空。
    completing_plates: list[str] = field(default_factory=list)
    # 每个轮廓格 -> 覆盖它的片清单，供内审逐格追溯。
    cell_witnesses: dict[Cell, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "emblem_id": self.emblem_id,
            "version": self.version,
            "released": self.released,
            "total_cells": self.total_cells,
            "covered_cells": self.covered_cells,
            "missing_cells": sorted(self.missing_cells),
            "complete": self.complete,
            "completing_plates": list(self.completing_plates),
            "cell_witnesses": {
                f"{x},{y}": list(witnesses)
                for (x, y), witnesses in sorted(self.cell_witnesses.items())
            },
        }


@dataclass
class FrameAudit:
    frame_id: str
    union: CellSet
    plate_revisions: list[str]
    coverages: list[ContourCoverage]
    embargoed_completed: list[ContourCoverage]

    @property
    def safe(self) -> bool:
        """没有任何未开放轮廓被并集完整覆盖，才允许出展。"""

        return not self.embargoed_completed

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "safe": self.safe,
            "plate_revisions": list(self.plate_revisions),
            "union_cell_count": len(self.union),
            "embargoed_completed": [c.emblem_id + "@" + c.version for c in self.embargoed_completed],
            "coverages": [c.to_dict() for c in self.coverages],
        }


class FrameAuditor:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry

    def audit_plates(
        self,
        frame_id: str,
        placed: list[PlacedPlate],
        *,
        include_released: bool = False,
    ) -> FrameAudit:
        """直接核对一组已摆放透片（不依赖登记处的公布记录）。"""

        plate_revisions = sorted({f"{p.plate.plate_id}@{p.plate.revision}" for p in placed})
        per_plate: dict[str, CellSet] = {
            f"{p.plate.plate_id}@{p.plate.revision}": p.cells for p in placed
        }
        union = union_cells(p.cells for p in placed)

        # 默认只把未开放轮廓当作禁展目标；旧场追溯时可连同已开放历史版本核对。
        contours = (
            self.registry.all_contours() if include_released
            else self.registry.embargoed_contours()
        )

        coverages = [self._coverage(cv, per_plate, union) for cv in contours]
        embargoed_completed = [c for c in coverages if c.complete and not c.released]
        return FrameAudit(frame_id, union, plate_revisions, coverages, embargoed_completed)

    def audit_frame(self, frame_id: str) -> FrameAudit:
        """按登记处已公布的摆放，把该展框中的全部透片归位后核对。"""

        return self.audit_plates(frame_id, self.registry.placed_plates(frame_id))

    def audit_cell_set(
        self,
        frame_id: str,
        holder_plates: list[tuple[str, CellSet]],
    ) -> FrameAudit:
        """领片审查入口：holder_plates 为 (plate@revision, 格集合) 序列。"""

        placed = [
            PlacedPlate(_identity_plate(name, cells), frame_id)
            for name, cells in holder_plates
        ]
        return self.audit_plates(frame_id, placed)

    def _coverage(
        self,
        contour: ContourVersion,
        per_plate: dict[str, CellSet],
        union: CellSet,
    ) -> ContourCoverage:
        witnesses: dict[Cell, list[str]] = {}
        for cell in contour.cells:
            hits = sorted(name for name, cells in per_plate.items() if cell in cells)
            if hits:
                witnesses[cell] = hits
        covered = frozenset(witnesses)
        missing = sorted(set(contour.cells) - covered)
        complete = not missing and len(contour.cells) > 0

        completing = self._minimum_cover(contour.cells, per_plate) if complete else []
        return ContourCoverage(
            emblem_id=contour.emblem_id,
            version=contour.version,
            released=contour.released,
            total_cells=len(contour.cells),
            covered_cells=len(covered),
            missing_cells=missing,
            complete=complete,
            completing_plates=completing,
            cell_witnesses=witnesses,
        )

    @staticmethod
    def _minimum_cover(cells: CellSet, per_plate: dict[str, CellSet]) -> list[str]:
        """求覆盖全部轮廓格的最小片单（集合并集覆盖，NP 难但数据量小）。

        优先选覆盖剩余格最多的片；同数时按片名字典序，保证内审结论确定。
        若多片同样可完成，返回的是确定的一个最小片单。
        """

        remaining = set(cells)
        chosen: list[str] = []
        candidates = sorted(per_plate)
        while remaining:
            best: str | None = None
            best_gain = 0
            for name in candidates:
                gain = len(remaining & per_plate[name])
                if gain > best_gain or (gain == best_gain and gain > 0 and
                                        (best is None or name < best)):
                    best, best_gain = name, gain
            if best is None or best_gain == 0:
                return []  # 理论不可达：调用方已确认完整
            chosen.append(best)
            remaining -= per_plate[best]
        return chosen


def _identity_plate(name: str, cells: CellSet):
    """把领片人名下的一份格集合包装成最小透明件，仅供审查取格。"""

    from .grid import GridPlate

    plate_id, _, revision = name.partition("@")
    return GridPlate(
        plate_id=plate_id,
        revision=revision or "current",
        content_hash="",
        cells=frozenset(cells),
    )
