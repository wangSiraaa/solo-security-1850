"""剪纸馆透明件聚合安全的内置验收叙述。

不读取系统字体、不执行包内代码：所有格图都由声明引擎从
``packages/jianzhi.json`` 真实执行读出。本叙述逐条覆盖题面规则，并返回可机检
的检查清单。
"""

from __future__ import annotations

from typing import Any

from .audit import FrameAuditor
from .desk import KIT, LEDGER, LoanDesk, LoanPolicyError
from .fixture import (
    BING,
    COMMON,
    EMBLEM,
    FRAME,
    JIA,
    KEEP,
    YI,
    build_registry,
    revise_second_plate,
)


def _ref(registry, plate_id: str) -> str:
    rev = registry.current_revision(plate_id)
    return f"{plate_id}@{rev.revision}"


def _step(checks: list[dict[str, Any]], name: str, detail: dict[str, Any]) -> None:
    checks.append({"step": name, "ok": True, **detail})


def run_museum_acceptance(verbose: bool = True) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def say(message: str) -> None:
        if verbose:
            print(message)

    # 1. 格图从原程序真实读出；三片在同一展框叠加拼出未开放馆徽。
    registry = build_registry()
    auditor = FrameAuditor(registry)
    audit = auditor.audit_frame(FRAME)
    assert not audit.safe
    coverage = audit.coverages[0]
    assert coverage.complete
    assert set(coverage.completing_plates) == {
        _ref(registry, JIA), _ref(registry, YI), _ref(registry, BING)
    }
    _step(checks, "frame_union_completes_embargoed_emblem", {
        "frame": FRAME,
        "completing_plates": coverage.completing_plates,
        "union_cells": len(audit.union),
    })
    say("[ok] 展框内三片并集覆盖完整未开放馆徽；内审可查到完整片单")

    # 只核一片或靠片名都不够。
    one = auditor.audit_plates("one", registry.placed_plates(FRAME)[:1])
    assert one.safe and not one.coverages[0].complete
    _step(checks, "single_plate_is_insufficient", {"safe": one.safe})

    # 2. 到期开放新版本，旧版保留可追溯。
    v1 = registry.contour_history(EMBLEM)[0]
    registry.register_contour(EMBLEM, "v2", v1.cells, released=False)
    registry.release_contour(EMBLEM, "v2")
    assert [c.version for c in registry.embargoed_contours()] == ["v1"]
    _step(checks, "released_version_keeps_embargoed_history", {
        "versions": [c.version for c in registry.contour_history(EMBLEM)],
    })

    # 3. 公共套件办法：前两片可办；馆内留存片不出馆；在外片纳入一次审查。
    kit_registry = build_registry()
    kit_desk = LoanDesk(kit_registry, policy=KIT)
    jia, yi, bing, leaf, keep = (
        _ref(kit_registry, p) for p in (JIA, YI, BING, COMMON, KEEP)
    )
    kit_desk.build_public_kit([jia, yi, leaf])
    first_two = kit_desk.issue_manifest("client-a", [jia, yi])
    assert first_two.decision == "approved"
    in_house = kit_desk.issue_manifest("client-a", [keep])
    assert in_house.decision == "denied" and in_house.denial.reason == "plate_retained_in_house"
    _step(checks, "kit_first_two_allowed_in_house_denied", {
        "approved": first_two.held_after,
        "denied_reason": in_house.denial.reason,
    })

    # 给已领甲者发乙可办。
    other = LoanDesk(build_registry(), policy=KIT)
    r = other.registry
    other.build_public_kit([_ref(r, JIA), _ref(r, YI), _ref(r, COMMON)])
    other.issue_manifest("client-b", [_ref(r, JIA)])
    then_yi = other.issue_manifest("client-b", [_ref(r, YI)])
    assert then_yi.decision == "approved"
    _step(checks, "kit_yi_after_jia_allowed", {"held": then_yi.held_after})

    # 套件审查纳入先前借出仍在外的片。
    review_desk = LoanDesk(build_registry(), policy=KIT)
    rr = review_desk.registry
    review_desk.outstanding.setdefault("prior", set()).add(_ref(rr, JIA))
    blocked = False
    try:
        review_desk.build_public_kit([_ref(rr, YI), _ref(rr, BING), _ref(rr, COMMON)])
    except LoanPolicyError:
        blocked = True
    assert blocked
    _step(checks, "kit_review_includes_outstanding_plates", {"blocked": True})

    # 4. 逐户台账办法：一人三片受限，不同人分开持允许。
    ledger_registry = build_registry()
    desk = LoanDesk(ledger_registry, policy=LEDGER)
    jia, yi, bing, leaf = (_ref(ledger_registry, p) for p in (JIA, YI, BING, COMMON))
    assert desk.lend("u", [jia]).decision == "approved"
    assert desk.lend("u", [yi]).decision == "approved"
    third = desk.lend("u", [bing])
    assert third.decision == "denied"
    assert third.denial.reason == "would_complete_embargoed_emblem"
    assert desk.lend("v", [bing]).decision == "approved"  # 不同人分开持
    assert "cells" not in repr(third.denial.notice())      # 通知不泄漏禁展格
    _step(checks, "ledger_three_plates_restricted_split_allowed", {
        "denial": third.denial.notice(),
        "other_holder": desk.held_by("v"),
    })

    # 常见件可随意多借；回收与归还联对清。
    assert desk.lend("u", [leaf]).decision == "approved"
    desk.recall("u", [jia])
    assert desk.lend("u", [leaf]).denial.reason == "return_slips_unreconciled_no_reissue"
    desk.reconcile("u")
    assert desk.lend("u", [leaf]).decision == "approved"
    _step(checks, "ledger_recall_and_reconcile", {"ok": True})

    # 5. 只改真锁版图：第二片兼印乙丙，持甲者不得再领；旧图保留。
    comp_registry = build_registry()
    assert len(comp_registry.history(YI)) == 1
    revise_second_plate(comp_registry)
    assert len(comp_registry.history(YI)) == 2  # 旧修订保留
    comp_desk = LoanDesk(comp_registry, policy=LEDGER)
    cjia, cyi, cbing = _ref(comp_registry, JIA), _ref(comp_registry, YI), _ref(comp_registry, BING)
    comp_desk.lend("w", [cjia])
    composite_denied = comp_desk.lend("w", [cyi])
    assert composite_denied.decision == "denied"
    comp_desk.lend("z", [cjia, cbing])
    also_denied = comp_desk.lend("z", [cyi])
    assert also_denied.decision == "denied"
    _step(checks, "composite_revision_blocks_jia_holder_keeps_old", {
        "revisions": [h.revision for h in comp_registry.history(YI)],
    })

    # 6. 用合成片重跑已知核件不全的清案。
    cold_registry = build_registry()
    cold_auditor = FrameAuditor(cold_registry)
    old = cold_auditor.audit_cell_set("cold", [
        (_ref(cold_registry, JIA), cold_registry.current_revision(JIA).cells),
        (_ref(cold_registry, YI), cold_registry.current_revision(YI).cells),
    ])
    assert not old.coverages[0].complete
    revise_second_plate(cold_registry)
    recheck = LoanDesk(cold_registry, policy=LEDGER).recheck_clearance(
        "cold", [_ref(cold_registry, JIA), _ref(cold_registry, YI)]
    )
    assert recheck.coverages[0].complete and not recheck.safe
    _step(checks, "cold_clearance_rechecked_with_composite", {
        "complete": recheck.coverages[0].complete,
    })
    say("[ok] 合成片使旧清案达到完整，重核正确判为不安全")

    return {"ok": True, "checks": checks}


if __name__ == "__main__":
    result = run_museum_acceptance()
    print(f"PASS: {len(result['checks'])} museum acceptance checks")
