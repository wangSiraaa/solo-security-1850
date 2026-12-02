"""透明件锁版墨格的真实读取。

核件方要求“从原程序真实读出格图”：透明件的墨格永远来自对声明式包的执行
（``subtitle_studio.engine.execute_declaration``），而不是根据片名或注释推断。
摆放位置（展框位移）与锁版图形分离登记，这样同一张片在不同展框中的落点
可以不同，而图形本身仍以内容哈希为准。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, FrozenSet, Iterable, Tuple

from ..conditions import ConditionContext
from ..engine import execute_declaration
from ..package import Package
from ..profiles import LayoutProfile, MachinePolicy

# 一个格用整数坐标 (x, y) 表示；一张片的墨格是坐标的有限集合。
Cell = Tuple[int, int]
CellSet = FrozenSet[Cell]


def union_cells(sets: Iterable[CellSet]) -> CellSet:
    out: set[Cell] = set()
    for cells in sets:
        out.update(cells)
    return frozenset(out)


def render_grid(
    ops: list[dict[str, Any]],
    *,
    package: Package,
    profile: LayoutProfile | None = None,
    policy: MachinePolicy | None = None,
) -> CellSet:
    """执行一份声明式图元，返回其真实写入的格坐标集合。

    分支按传入的真实展出版面（``profile``）选择；解析器只解析同一个自足包
    内的图元引用，与排版引擎走的是同一条执行路径。
    """

    profile = profile or LayoutProfile(text="", line_width=16)
    policy = policy or MachinePolicy(canvas_width=64, canvas_height=64,
                                     work_budget=4096, cell_budget=2048)

    def resolver(pid: str) -> list[dict[str, Any]]:
        return package.primitives[pid]

    result = execute_declaration(
        "__museum_grid__",
        ops,
        resolver,
        ConditionContext(profile),
        policy,
    )
    if not result.ok:
        raise ValueError(
            f"grid declaration failed to render: {result.failure_reason}: {result.failure_message}"
        )
    return frozenset(result.stage.keys())


@dataclass(frozen=True)
class GridPlate:
    """一张已锁版的透明件：身份、内容修订、墨格与允许的外借属性。

    ``cells`` 是该张片在自身原点下的锁版墨格；在展框中的实际落点由登记的
    摆放位置（位移）另行决定，图形本身不带展框坐标。
    """

    plate_id: str
    revision: str
    content_hash: str
    cells: CellSet
    common: bool = False  # 已核清、可随意借还的常见公共件
    retained_in_house: bool = False  # 即使在公共套件中也必须留在馆内的片
    title: str = ""

    def placed_cells(self, dx: int = 0, dy: int = 0) -> CellSet:
        return frozenset((x + dx, y + dy) for (x, y) in self.cells)

    def to_manifest(self) -> dict[str, Any]:
        """外发明细只写身份与修订，绝不写出禁展轮廓的格坐标。"""

        return {
            "plate_id": self.plate_id,
            "revision": self.revision,
            "content_hash": self.content_hash,
            "title": self.title,
            "common": self.common,
            "retained_in_house": self.retained_in_house,
            "cell_count": len(self.cells),
        }


@dataclass(frozen=True)
class PlacedPlate:
    """一张透明件在某个展框中的一次公布摆放。"""

    plate: GridPlate
    frame_id: str
    dx: int = 0
    dy: int = 0

    @property
    def cells(self) -> CellSet:
        return self.plate.placed_cells(self.dx, self.dy)


def render_plate_cells(
    plate_id: str,
    ops: list[dict[str, Any]],
    *,
    package: Package,
    profile: LayoutProfile | None = None,
    policy: MachinePolicy | None = None,
    offset: tuple[int, int] = (0, 0),
) -> CellSet:
    """供测试/工具直接从一份声明读出某张片在展框中的格。"""

    dx, dy = offset
    return frozenset((x + dx, y + dy) for (x, y) in render_grid(ops, package=package,
                                                                profile=profile, policy=policy))


def ascii_render(cells: CellSet, *, filled: str = "#", empty: str = ".") -> str:
    """把一个格集合画成 ASCII 图，便于内审肉眼复核。"""

    if not cells:
        return ""
    min_x = min(x for x, _ in cells)
    max_x = max(x for x, _ in cells)
    min_y = min(y for _, y in cells)
    max_y = max(y for _, y in cells)
    lines = []
    for y in range(min_y, max_y + 1):
        lines.append("".join(filled if (x, y) in cells else empty
                             for x in range(min_x, max_x + 1)))
    return "\n".join(lines)
