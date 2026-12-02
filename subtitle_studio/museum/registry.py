"""锁版透明件与馆徽轮廓的版本登记处。

登记处只相信真实锁版墨格：

* 透明件按 ``plate_id`` 留全部修订，改图只新增修订（新内容哈希），旧修订保留
  以供旧场追溯；展框摆放与领片记录都引用具体修订，而不是只引用片名。
* 馆徽轮廓按 ``emblem_id`` 留全部版本；到期获批的新版本标记为已开放，未开放
  版本才是禁展轮廓，旧版本同样保留可追溯。
* 展框摆放是一份对外公布记录，把“某张片的某修订”归到某个展框的位移上。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..canonical import canonical_hash
from ..package import Package
from ..profiles import LayoutProfile, MachinePolicy
from .grid import Cell, CellSet, GridPlate, PlacedPlate, render_grid


@dataclass
class PlateRevision:
    plate_id: str
    revision: str
    content_hash: str
    cells: CellSet
    common: bool = False
    retained_in_house: bool = False
    title: str = ""
    retired: bool = False  # 旧修订保留但不再作为当前发出版本

    def plate(self) -> GridPlate:
        return GridPlate(
            plate_id=self.plate_id,
            revision=self.revision,
            content_hash=self.content_hash,
            cells=self.cells,
            common=self.common,
            retained_in_house=self.retained_in_house,
            title=self.title,
        )


@dataclass(frozen=True)
class ContourVersion:
    emblem_id: str
    version: str
    cells: CellSet
    released: bool = False  # False = 未开放（禁展）；True = 到期已获批开放

    def key(self) -> str:
        return f"{self.emblem_id}@{self.version}"


@dataclass(frozen=True)
class Placement:
    frame_id: str
    plate_id: str
    revision: str
    dx: int
    dy: int


class Registry:
    """内存中的版本登记处；可序列化为纯 JSON 数据备查。"""

    def __init__(self, name: str = "papercut-registry") -> None:
        self.name = name
        self._plates: dict[str, list[PlateRevision]] = {}
        self._contours: dict[str, list[ContourVersion]] = {}
        self._placements: list[Placement] = []

    # ----- transparent plates -----

    def register_plate(
        self,
        plate_id: str,
        cells: CellSet,
        *,
        revision: str | None = None,
        common: bool = False,
        retained_in_house: bool = False,
        title: str = "",
    ) -> PlateRevision:
        cells = frozenset(cells)
        content_hash = canonical_hash(
            {"plate_id": plate_id, "cells": sorted(cells)}
        )[:16]
        revisions = self._plates.setdefault(plate_id, [])
        if revision is None:
            revision = f"r{len(revisions) + 1}"
        if any(rev.revision == revision for rev in revisions):
            raise ValueError(f"plate {plate_id!r} already has revision {revision!r}")
        # 同片名出新修订后，旧修订退役但保留；公共/馆内属性以新修订为准登记。
        for old in revisions:
            object.__setattr__(old, "retired", True)
        entry = PlateRevision(
            plate_id=plate_id,
            revision=revision,
            content_hash=content_hash,
            cells=cells,
            common=common,
            retained_in_house=retained_in_house,
            title=title,
        )
        revisions.append(entry)
        return entry

    def register_plate_from_primitive(
        self,
        plate_id: str,
        package: Package,
        primitive_id: str,
        *,
        revision: str | None = None,
        common: bool = False,
        retained_in_house: bool = False,
        title: str = "",
        profile: LayoutProfile | None = None,
        policy: MachinePolicy | None = None,
    ) -> PlateRevision:
        """从原程序真实执行声明式图元，读出该张片的锁版墨格后登记。"""

        if primitive_id not in package.primitives:
            raise KeyError(f"package {package.package_id!r} has no primitive {primitive_id!r}")
        cells = render_grid(
            package.primitives[primitive_id],
            package=package,
            profile=profile,
            policy=policy,
        )
        return self.register_plate(
            plate_id,
            cells,
            revision=revision,
            common=common,
            retained_in_house=retained_in_house,
            title=title,
        )

    def current_revision(self, plate_id: str) -> PlateRevision:
        revisions = self._plates.get(plate_id)
        if not revisions:
            raise KeyError(f"unknown plate {plate_id!r}")
        return revisions[-1]

    def revision(self, plate_id: str, revision: str) -> PlateRevision:
        for rev in self._plates.get(plate_id, ()):
            if rev.revision == revision:
                return rev
        raise KeyError(f"unknown plate revision {plate_id!r}@{revision!r}")

    def plate(self, plate_id: str, revision: str | None = None) -> GridPlate:
        rev = self.current_revision(plate_id) if revision is None else self.revision(plate_id, revision)
        return rev.plate()

    def all_plate_ids(self) -> list[str]:
        return sorted(self._plates)

    def history(self, plate_id: str) -> list[PlateRevision]:
        return list(self._plates.get(plate_id, ()))

    # ----- emblem contours -----

    def register_contour(
        self,
        emblem_id: str,
        version: str,
        cells: CellSet,
        *,
        released: bool = False,
    ) -> ContourVersion:
        versions = self._contours.setdefault(emblem_id, [])
        if any(cv.version == version for cv in versions):
            raise ValueError(f"emblem {emblem_id!r} already has version {version!r}")
        entry = ContourVersion(emblem_id, version, frozenset(cells), released=released)
        versions.append(entry)
        return entry

    def register_contour_from_primitive(
        self,
        emblem_id: str,
        version: str,
        package: Package,
        primitive_id: str,
        *,
        released: bool = False,
        profile: LayoutProfile | None = None,
        policy: MachinePolicy | None = None,
    ) -> ContourVersion:
        cells = render_grid(
            package.primitives[primitive_id],
            package=package,
            profile=profile,
            policy=policy,
        )
        return self.register_contour(emblem_id, version, cells, released=released)

    def release_contour(self, emblem_id: str, version: str) -> ContourVersion:
        """到期获批：把该版本标记为已开放（不再是禁展轮廓），记录仍保留。"""

        versions = self._contours[emblem_id]
        for index, cv in enumerate(versions):
            if cv.version == version:
                released = ContourVersion(cv.emblem_id, cv.version, cv.cells, released=True)
                versions[index] = released
                return released
        raise KeyError(f"unknown contour {emblem_id!r}@{version!r}")

    def embargoed_contours(self) -> list[ContourVersion]:
        """当前仍未开放、受禁展保护的全部轮廓版本（含同徽多版本追溯）。"""

        return [cv for versions in self._contours.values() for cv in versions if not cv.released]

    def all_contours(self) -> list[ContourVersion]:
        """登记过的全部轮廓版本（含已开放），用于旧场追溯复核。"""

        return [cv for versions in self._contours.values() for cv in versions]

    def contour_history(self, emblem_id: str) -> list[ContourVersion]:
        return list(self._contours.get(emblem_id, ()))

    # ----- published frame placements -----

    def publish_placement(
        self,
        frame_id: str,
        plate_id: str,
        *,
        revision: str | None = None,
        dx: int = 0,
        dy: int = 0,
    ) -> Placement:
        rev = self.current_revision(plate_id) if revision is None else self.revision(plate_id, revision)
        placement = Placement(frame_id, plate_id, rev.revision, dx, dy)
        self._placements.append(placement)
        return placement

    def placements(self, frame_id: str | None = None) -> list[Placement]:
        if frame_id is None:
            return list(self._placements)
        return [p for p in self._placements if p.frame_id == frame_id]

    def placed_plates(self, frame_id: str) -> list[PlacedPlate]:
        out: list[PlacedPlate] = []
        for placement in self.placements(frame_id):
            rev = self.revision(placement.plate_id, placement.revision)
            out.append(PlacedPlate(rev.plate(), frame_id, placement.dx, placement.dy))
        return out

    # ----- serialization (no embargoed cells are forced out; callers decide) -----

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "plates": [
                {
                    "plate_id": rev.plate_id,
                    "revision": rev.revision,
                    "content_hash": rev.content_hash,
                    "cells": sorted(rev.cells),
                    "common": rev.common,
                    "retained_in_house": rev.retained_in_house,
                    "retired": rev.retired,
                    "title": rev.title,
                }
                for revisions in self._plates.values()
                for rev in revisions
            ],
            "contours": [
                {
                    "emblem_id": cv.emblem_id,
                    "version": cv.version,
                    "cells": sorted(cv.cells),
                    "released": cv.released,
                }
                for versions in self._contours.values()
                for cv in versions
            ],
            "placements": [
                {"frame_id": p.frame_id, "plate_id": p.plate_id,
                 "revision": p.revision, "dx": p.dx, "dy": p.dy}
                for p in self._placements
            ],
        }


# 语义别名：领片席面对的是同一个安全登记处。
SecurityRegistry = Registry
