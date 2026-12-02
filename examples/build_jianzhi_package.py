#!/usr/bin/env python3
"""生成剪纸馆透明件声明包（与字模包同一套声明式方格格式）。

包内只有 square/ref/branch 三类纯数据操作，不含任何可执行代码。透明件的锁版
墨格由 subtitle_studio 的声明引擎真实执行读出，本脚本只负责落 JSON。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def squares(rows: list[str]) -> list[dict[str, int]]:
    ops: list[dict[str, int]] = []
    for y, row in enumerate(rows):
        if len(row) != 3:
            raise ValueError(f"row must have 3 columns: {row!r}")
        for x, cell in enumerate(row):
            if cell == "#":
                ops.append({"op": "square", "x": x, "y": y})
            elif cell != ".":
                raise ValueError("rows may only contain # and .")
    return ops


def build_jianzhi() -> dict[str, Any]:
    # 馆徽由甲、乙、丙三处位置拼成；三张真片各占一处，互不重叠。
    jia = squares([
        "###",
        "...",
        "...",
        "...",
        "...",
    ])
    yi = squares([
        "...",
        "###",
        "...",
        "...",
        "...",
    ])
    bing = squares([
        "...",
        "...",
        "###",
        "###",
        "###",
    ])
    # 改版后的第二张片：同一锁版片名，现在兼印乙和丙（保留旧图为旧修订）。
    yi_bing_composite = squares([
        "...",
        "###",
        "###",
        "###",
        "###",
    ])
    # 单独看安全、与甲乙丙任一片叠加都不完整的常见公共件。
    common_piece = squares([
        "...",
        "...",
        "...",
        "...",
        "..#",
    ])
    # 单独看安全的片，但馆方规定该件只能在馆内叠放，不随公共套件外发。
    keep_in_house = squares([
        "#..",
        "...",
        "...",
        "...",
        "...",
    ])
    primitives = {
        "jz_jia": jia,
        "jz_yi": yi,
        "jz_bing": bing,
        "jz_yi_bing": yi_bing_composite,
        "jz_common": common_piece,
        "jz_keep": keep_in_house,
    }
    return {
        "schema": "grid-font-pack/1",
        "id": "jianzhi",
        "name": "剪纸馆透明件锁版包",
        "version": "1.0.0",
        "fallback": "?",
        "glyphs": {
            "甲": {"primitive": "jz_jia", "advance": 4},
            "乙": {"primitive": "jz_yi", "advance": 4},
            "丙": {"primitive": "jz_bing", "advance": 4},
            "?": {"primitive": "jz_common", "advance": 4},
        },
        "primitives": primitives,
    }


def main() -> None:
    out_dir = Path(__file__).resolve().parents[1] / "packages"
    out_dir.mkdir(exist_ok=True)
    pack = build_jianzhi()
    path = out_dir / "jianzhi.json"
    path.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
