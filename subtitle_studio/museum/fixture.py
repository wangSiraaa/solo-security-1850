"""把剪纸馆声明包装成题面甲乙丙场景的登记处与展框。

所有透明件与馆徽轮廓的格图都从 ``packages/jianzhi.json`` 的声明真实执行读出；
本模块只负责登记“身份/修订/摆放/开放状态”，不内置任何格坐标。
"""

from __future__ import annotations

from pathlib import Path

from ..package import load_package_file
from ..profiles import ImportLimits
from .registry import Registry

PACKAGE_PATH = Path(__file__).resolve().parents[2] / "packages" / "jianzhi.json"

JIA = "jia"
YI = "yi"
BING = "bing"
COMMON = "leaflet"
KEEP = "vault"  # 馆内留存件：单独安全，但不随套件外发
EMBLEM = "museum_emblem"
FRAME = "main_frame"


def load_jianzhi_package():
    return load_package_file(PACKAGE_PATH, ImportLimits())


def build_registry() -> Registry:
    """登记三张真片（当前修订）、常见件，以及未开放的馆徽轮廓 v1。"""

    package = load_jianzhi_package()
    registry = Registry("papercut")

    registry.register_plate_from_primitive(JIA, package, "jz_jia", title="甲片")
    registry.register_plate_from_primitive(YI, package, "jz_yi", title="乙片（初版）")
    registry.register_plate_from_primitive(BING, package, "jz_bing", title="丙片")
    registry.register_plate_from_primitive(COMMON, package, "jz_common",
                                           common=True, title="常见公共件")
    registry.register_plate_from_primitive(KEEP, package, "jz_keep",
                                           retained_in_house=True, title="馆内留存件")

    # 馆徽 = 甲∪乙∪丙，三处位置登记为未开放（禁展）轮廓 v1。
    emblem_cells = frozenset(
        registry.current_revision(JIA).cells
        | registry.current_revision(YI).cells
        | registry.current_revision(BING).cells
    )
    registry.register_contour(EMBLEM, "v1", emblem_cells, released=False)

    # 三张真片在主展框中同框、同原点摆放（公布位置）。
    registry.publish_placement(FRAME, JIA)
    registry.publish_placement(FRAME, YI)
    registry.publish_placement(FRAME, BING)
    return registry


def revise_second_plate(registry: Registry) -> str:
    """只改真锁版图：第二张片现在兼印乙和丙；旧图以旧修订保留。

    沿用同一片名 ``yi`` 出新修订，因此旧的“仅乙”修订仍在历史中可追溯，
    而当前发出版本变成乙丙合成片。
    """

    package = load_jianzhi_package()
    revision = registry.register_plate_from_primitive(
        YI, package, "jz_yi_bing", title="乙丙合成片（改版）"
    ).revision
    return revision
