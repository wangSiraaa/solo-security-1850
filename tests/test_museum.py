from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from subtitle_studio.museum.audit import FrameAuditor  # noqa: E402
from subtitle_studio.museum.desk import KIT, LEDGER, LoanDesk, LoanPolicyError  # noqa: E402
from subtitle_studio.museum.fixture import (  # noqa: E402
    BING,
    COMMON,
    EMBLEM,
    FRAME,
    JIA,
    KEEP,
    YI,
    build_registry,
    load_jianzhi_package,
    revise_second_plate,
)
from subtitle_studio.museum.grid import ascii_render, render_grid  # noqa: E402


def ref(registry, plate_id):
    rev = registry.current_revision(plate_id)
    return f"{plate_id}@{rev.revision}"


class GridReadoutTests(unittest.TestCase):
    def test_plate_cells_come_from_real_declaration_engine(self):
        # 格图必须从原程序真实读出，而不是按片名硬编码。
        package = load_jianzhi_package()
        jia_cells = render_grid(package.primitives["jz_jia"], package=package)
        self.assertEqual(jia_cells, frozenset({(0, 0), (1, 0), (2, 0)}))
        registry = build_registry()
        self.assertEqual(registry.current_revision(JIA).cells, jia_cells)

    def test_content_hash_changes_when_lock_art_changes(self):
        registry = build_registry()
        before = registry.current_revision(YI).content_hash
        revise_second_plate(registry)
        after = registry.current_revision(YI).content_hash
        self.assertNotEqual(before, after)

    def test_ascii_render_round_trip(self):
        registry = build_registry()
        art = ascii_render(registry.current_revision(JIA).cells)
        self.assertEqual(art, "###")


class RegistryVersionTests(unittest.TestCase):
    def test_revision_keeps_old_lock_art_for_traceability(self):
        registry = build_registry()
        history_before = registry.history(YI)
        self.assertEqual(len(history_before), 1)
        revise_second_plate(registry)
        history = registry.history(YI)
        self.assertEqual(len(history), 2)
        self.assertTrue(history[0].retired)  # 旧图保留但退役
        self.assertFalse(history[1].retired)
        self.assertEqual(len(history[0].cells), 3)   # 旧：仅乙
        self.assertEqual(len(history[1].cells), 12)  # 新：乙+丙

    def test_contour_release_keeps_old_version_and_lifts_embargo(self):
        registry = build_registry()
        v1 = registry.contour_history(EMBLEM)[0]
        registry.register_contour(EMBLEM, "v2", v1.cells, released=False)
        registry.release_contour(EMBLEM, "v2")
        versions = registry.contour_history(EMBLEM)
        self.assertEqual([c.version for c in versions], ["v1", "v2"])
        self.assertFalse(versions[0].released)  # 旧版仍禁展、可追溯
        self.assertTrue(versions[1].released)
        self.assertEqual([c.version for c in registry.embargoed_contours()], ["v1"])


class FrameAuditTests(unittest.TestCase):
    def setUp(self):
        self.registry = build_registry()
        self.auditor = FrameAuditor(self.registry)

    def test_three_overlapping_plates_complete_embargoed_emblem(self):
        audit = self.auditor.audit_frame(FRAME)
        self.assertFalse(audit.safe)
        coverage = audit.coverages[0]
        self.assertTrue(coverage.complete)
        # 内审能查到具体哪几片使其完整。
        self.assertEqual(
            sorted(coverage.completing_plates),
            sorted([ref(self.registry, JIA), ref(self.registry, YI), ref(self.registry, BING)]),
        )
        # 每个轮廓格都有见证片。
        self.assertEqual(len(coverage.cell_witnesses), coverage.total_cells)

    def test_single_plate_or_name_is_not_enough(self):
        # 只核一张片：不构成完整轮廓。
        only_jia = self.registry.placed_plates(FRAME)[:1]
        audit = self.auditor.audit_plates("one-plate", only_jia)
        self.assertTrue(audit.safe)
        self.assertFalse(audit.coverages[0].complete)
        self.assertEqual(audit.coverages[0].completing_plates, [])

    def test_partial_overlap_reports_missing_cells_but_is_safe(self):
        jia = self.registry.current_revision(JIA)
        yi = self.registry.current_revision(YI)
        audit = self.auditor.audit_cell_set(
            "partial",
            [(ref(self.registry, JIA), jia.cells), (ref(self.registry, YI), yi.cells)],
        )
        coverage = audit.coverages[0]
        self.assertFalse(coverage.complete)
        self.assertTrue(audit.safe)
        self.assertEqual(len(coverage.missing_cells), 9)  # 丙的 3x3 仍缺

    def test_audit_uses_content_not_title(self):
        # 改版后同名片内容不同：两片（甲 + 合成乙）即可完整。
        revise_second_plate(self.registry)
        audit = self.auditor.audit_cell_set(
            "composite",
            [
                (ref(self.registry, JIA), self.registry.current_revision(JIA).cells),
                (ref(self.registry, YI), self.registry.current_revision(YI).cells),
            ],
        )
        self.assertFalse(audit.safe)
        self.assertEqual(
            sorted(audit.coverages[0].completing_plates),
            sorted([ref(self.registry, JIA), ref(self.registry, YI)]),
        )


class KitPolicyTests(unittest.TestCase):
    def setUp(self):
        self.registry = build_registry()
        self.desk = LoanDesk(self.registry, policy=KIT)
        self.jia, self.yi, self.bing, self.leaf, self.keep = (
            ref(self.registry, p) for p in (JIA, YI, BING, COMMON, KEEP)
        )

    def test_manifest_for_first_two_plates_is_allowed(self):
        self.desk.build_public_kit([self.jia, self.yi, self.leaf])
        result = self.desk.issue_manifest("client-a", [self.jia, self.yi])
        self.assertEqual(result.decision, "approved")
        self.assertEqual(set(result.held_after), {self.jia, self.yi})

    def test_yi_to_a_holder_who_already_has_jia_is_allowed(self):
        self.desk.build_public_kit([self.jia, self.yi, self.leaf])
        self.assertEqual(self.desk.issue_manifest("client-b", [self.jia]).decision, "approved")
        second = self.desk.issue_manifest("client-b", [self.yi])
        self.assertEqual(second.decision, "approved")
        self.assertEqual(set(second.held_after), {self.jia, self.yi})

    def test_in_house_plate_never_leaves_even_if_solo_safe(self):
        self.desk.build_public_kit([self.jia, self.yi, self.leaf])
        result = self.desk.issue_manifest("client-b", [self.keep])
        self.assertEqual(result.decision, "denied")
        self.assertEqual(result.denial.reason, "plate_retained_in_house")

    def test_manifest_does_not_reissue_held_nor_omit_existing(self):
        self.desk.build_public_kit([self.jia, self.yi, self.leaf])
        self.desk.issue_manifest("client-a", [self.jia])
        again = self.desk.issue_manifest("client-a", [self.jia, self.leaf])
        # 已保管的甲不重复发，但仍完整出现在持有清单中（不漏记）。
        self.assertEqual(again.issued, [self.leaf])
        self.assertEqual(set(again.held_after), {self.jia, self.leaf})

    def test_kit_review_includes_plates_still_outstanding(self):
        # 本发行范围先前借出仍在外的甲，必须纳入同一次套件审查。
        self.desk.outstanding.setdefault("prior", set()).add(self.jia)
        with self.assertRaises(LoanPolicyError):
            self.desk.build_public_kit([self.yi, self.bing, self.leaf])
        # 不含丙的安全套件可以建成，并回报纳入审查的在外清单。
        info = self.desk.build_public_kit([self.jia, self.yi, self.leaf])
        self.assertIn("prior", info["outstanding_reviewed"])

    def test_default_kit_uses_only_common_non_retained_plates(self):
        info = self.desk.build_public_kit()
        self.assertEqual(info["kit"], [self.leaf])
        self.assertEqual(info["retained_in_house"], [])

    def test_request_outside_reviewed_kit_is_denied(self):
        self.desk.build_public_kit([self.leaf])
        result = self.desk.issue_manifest("client-c", [self.jia])
        self.assertEqual(result.decision, "denied")
        self.assertEqual(result.denial.reason, "plate_not_in_reviewed_public_kit")


class LedgerPolicyTests(unittest.TestCase):
    def setUp(self):
        self.registry = build_registry()
        self.desk = LoanDesk(self.registry, policy=LEDGER)
        self.jia, self.yi, self.bing, self.leaf, self.keep = (
            ref(self.registry, p) for p in (JIA, YI, BING, COMMON, KEEP)
        )

    def test_three_plates_by_one_person_are_restricted(self):
        self.assertEqual(self.desk.lend("u", [self.jia]).decision, "approved")
        self.assertEqual(self.desk.lend("u", [self.yi]).decision, "approved")
        denied = self.desk.lend("u", [self.bing])
        self.assertEqual(denied.decision, "denied")
        self.assertEqual(denied.denial.reason, "would_complete_embargoed_emblem")
        self.assertEqual(
            set(denied.denial.completing_plates), {self.jia, self.yi, self.bing}
        )

    def test_split_across_distinct_holders_is_allowed(self):
        self.assertEqual(self.desk.lend("u", [self.jia, self.yi]).decision, "approved")
        # 另一个人单独持丙，不构成任何单个人的聚合。
        self.assertEqual(self.desk.lend("v", [self.bing]).decision, "approved")
        self.assertEqual(self.desk.held_by("v"), [self.bing])

    def test_common_pieces_may_be_borrowed_freely(self):
        self.desk.lend("u", [self.jia, self.yi])
        result = self.desk.lend("u", [self.leaf])
        self.assertEqual(result.decision, "approved")
        self.assertIn(self.leaf, result.held_after)

    def test_recall_only_deducts_after_real_return_and_reconcile(self):
        self.desk.lend("u", [self.jia, self.leaf])
        recall = self.desk.recall("u", [self.jia])
        self.assertEqual(recall["returned"], [self.jia])
        self.assertNotIn(self.jia, self.desk.held_by("u"))
        # 归还联未对清前不能补发。
        blocked = self.desk.lend("u", [self.leaf])
        self.assertEqual(blocked.decision, "denied")
        self.assertEqual(blocked.denial.reason, "return_slips_unreconciled_no_reissue")
        self.desk.reconcile("u")
        self.assertEqual(self.desk.lend("u", [self.leaf]).decision, "approved")

    def test_failed_recall_keeps_plate_outstanding(self):
        self.desk.lend("u", [self.jia])
        recall = self.desk.recall("u", [self.bing])  # 并未持有丙
        self.assertEqual(recall["returned"], [])
        self.assertEqual(self.desk.held_by("u"), [self.jia])

    def test_in_house_plate_denied_under_ledger_too(self):
        result = self.desk.lend("u", [self.keep])
        self.assertEqual(result.denial.reason, "plate_retained_in_house")


class CompositeRevisionTests(unittest.TestCase):
    def test_composite_second_plate_blocks_jia_holder(self):
        registry = build_registry()
        revise_second_plate(registry)
        desk = LoanDesk(registry, policy=LEDGER)
        jia, yi = ref(registry, JIA), ref(registry, YI)
        self.assertEqual(desk.lend("w", [jia]).decision, "approved")
        denied = desk.lend("w", [yi])  # 合成乙 + 甲即完整
        self.assertEqual(denied.decision, "denied")
        self.assertEqual(denied.denial.reason, "would_complete_embargoed_emblem")

    def test_holder_with_jia_and_bing_also_refused_composite_yi(self):
        registry = build_registry()
        revise_second_plate(registry)
        desk = LoanDesk(registry, policy=LEDGER)
        jia, yi, bing = ref(registry, JIA), ref(registry, YI), ref(registry, BING)
        desk.lend("z", [jia])
        desk.lend("z", [bing])
        denied = desk.lend("z", [yi])
        self.assertEqual(denied.decision, "denied")

    def test_recheck_cold_clearance_with_composite_plate(self):
        registry = build_registry()
        auditor = FrameAuditor(registry)
        old = auditor.audit_cell_set(
            "cold",
            [
                (ref(registry, JIA), registry.current_revision(JIA).cells),
                (ref(registry, YI), registry.current_revision(YI).cells),
            ],
        )
        self.assertFalse(old.coverages[0].complete)

        revise_second_plate(registry)
        desk = LoanDesk(registry, policy=LEDGER)
        recheck = desk.recheck_clearance("cold", [ref(registry, JIA), ref(registry, YI)])
        self.assertTrue(recheck.coverages[0].complete)
        self.assertFalse(recheck.safe)


class SanitizedNoticeTests(unittest.TestCase):
    def test_denial_notice_never_exposes_embargoed_cells(self):
        registry = build_registry()
        desk = LoanDesk(registry, policy=LEDGER)
        jia, yi, bing = ref(registry, JIA), ref(registry, YI), ref(registry, BING)
        desk.lend("u", [jia, yi])
        notice = desk.lend("u", [bing]).denial.notice()
        serialized = repr(notice)
        self.assertNotIn("cells", serialized)
        self.assertNotIn("(", serialized)  # 不泄漏任何格坐标元组
        self.assertEqual(notice["decision"], "denied")


class MuseumAcceptanceNarrativeTests(unittest.TestCase):
    def test_built_in_museum_acceptance_passes(self):
        from subtitle_studio.museum.acceptance import run_museum_acceptance

        result = run_museum_acceptance(verbose=False)
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(len(result["checks"]), 9)


if __name__ == "__main__":
    unittest.main()
