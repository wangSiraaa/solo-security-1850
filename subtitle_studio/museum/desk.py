"""领片席：两种真实发片办法下的安全聚合控制。

聚合问题不是单片问题：任何单张透明件都不承载完整馆徽，但某一个人持有的若干
张片叠加后可能拼出未开放馆徽。本模块提供教材中的两类真实对策，由建席时选定：

``kit`` —— 公共套件办法（提升数据级别 + 一次性清册）
    出展前把已核清、可随意叠放的常见件组成公共套件，路线上只签一次出片清册；
    本发行范围先前借出仍在外的片全部纳入同一次审查。某些单独看安全的片因聚合
    风险被标为馆内留存，不进套件。清册不得声称已发出的片可取回，也不得漏掉该
    户已知现存的其它获准外借片。

``ledger`` —— 逐户台账办法（按人跟踪已领历史）
    为每位领片者另管已领集合，按实际借出/回收逐案允发，平时可以多借；归还联未
    到、单据未对清的领片者不能补发。

两路共同规则：已借片只有真实收回才从在外清单扣除；拒批通知只写身份与原因，
绝不写出任何未公开轮廓的格坐标。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .audit import FrameAudit, FrameAuditor
from .grid import CellSet
from .registry import PlateRevision, Registry

KIT = "kit"
LEDGER = "ledger"
POLICIES = (KIT, LEDGER)


class LoanPolicyError(ValueError):
    """发片办法选择或请求本身不合法。"""


@dataclass
class Denial:
    holder: str
    requested: list[str]
    reason: str
    completing_plates: list[str] = field(default_factory=list)
    emblems: list[str] = field(default_factory=list)
    # 对外通知刻意不含任何禁展轮廓格坐标；只给非敏感的拒绝原因与片单。
    sanitized: bool = True

    @property
    def emblem(self) -> str | None:
        return self.emblems[0] if self.emblems else None

    def notice(self) -> dict[str, Any]:
        return {
            "decision": "denied",
            "holder": self.holder,
            "requested": list(self.requested),
            "reason": self.reason,
            "emblems": list(self.emblems),
            "completing_plates": list(self.completing_plates),
        }

    @staticmethod
    def from_completed(holder: str, requested: list[str], audit: FrameAudit) -> "Denial":
        emblems = [c.emblem_id + "@" + c.version for c in audit.embargoed_completed]
        completing = sorted({
            plate
            for coverage in audit.embargoed_completed
            for plate in coverage.completing_plates
        })
        return Denial(
            holder=holder,
            requested=list(requested),
            reason="would_complete_embargoed_emblem",
            completing_plates=completing,
            emblems=emblems,
        )


@dataclass
class LoanResult:
    decision: str  # approved | denied
    holder: str
    issued: list[str] = field(default_factory=list)
    held_after: list[str] = field(default_factory=list)
    denial: Denial | None = None
    audit: FrameAudit | None = None
    manifest_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "holder": self.holder,
            "issued": list(self.issued),
            "held_after": list(self.held_after),
            "manifest_id": self.manifest_id,
            "denial": self.denial.notice() if self.denial else None,
            "audit": self.audit.to_dict() if self.audit else None,
        }


class LoanDesk:
    def __init__(self, registry: Registry, *, policy: str = KIT) -> None:
        if policy not in POLICIES:
            raise LoanPolicyError(f"policy must be one of {POLICIES}, got {policy!r}")
        self.registry = registry
        self.policy = policy
        self.auditor = FrameAuditor(registry)
        # holder -> 当前在外（由其保管、尚未真实收回）的 plate@revision 集合。
        self.outstanding: dict[str, set[str]] = {}
        # holder -> 未对清的归还联数量；未对清期间不能补发。
        self._unreconciled: dict[str, int] = {}
        self._manifests: dict[str, dict[str, Any]] = {}
        # 公共套件清册（仅 kit 办法）：plate@revision -> 可随意叠放。
        self._kit: set[str] = set()
        self._kit_sealed = False

    # ---------- 共用查询 ----------

    def held_by(self, holder: str) -> list[str]:
        return sorted(self.outstanding.get(holder, ()))

    def all_outstanding(self) -> dict[str, list[str]]:
        return {holder: sorted(plates) for holder, plates in self.outstanding.items() if plates}

    def _cells_of(self, plate_ref: str) -> CellSet:
        plate_id, _, revision = plate_ref.partition("@")
        rev = self.registry.current_revision(plate_id) if not revision else \
            self.registry.revision(plate_id, revision)
        return rev.cells

    def _rev(self, plate_ref: str) -> PlateRevision:
        plate_id, _, revision = plate_ref.partition("@")
        return self.registry.current_revision(plate_id) if not revision else \
            self.registry.revision(plate_id, revision)

    def _evaluate(self, holder: str, plate_refs: list[str]) -> FrameAudit:
        """把该人现存外借片与申请片合并，核是否能拼出未开放完整馆徽。"""

        combined = set(self.held_by(holder)) | set(plate_refs)
        holder_plates = [(ref, self._cells_of(ref)) for ref in sorted(combined)]
        return self.auditor.audit_cell_set(f"holder:{holder}", holder_plates)

    # ---------- kit：公共套件办法 ----------

    def build_public_kit(self, plate_refs: list[str] | None = None) -> dict[str, Any]:
        """出展前组建公共套件。

        不传片单时，默认收纳所有已核清的常见件（``common=True``）中并非馆内
        留存的当前修订。馆内留存片不得入套；套件还要连同本发行范围所有仍在外
        的片一起做一次安全审查——任何领片人拿到套件后都不能拼出未开放馆徽。
        """

        if self.policy != KIT:
            raise LoanPolicyError("public kits are only available under the 'kit' policy")
        if plate_refs is None:
            plate_refs = [
                self._ref_of(rev)
                for plate_id in self.registry.all_plate_ids()
                for rev in [self.registry.current_revision(plate_id)]
                if rev.common and not rev.retained_in_house
            ]
        kit: set[str] = set()
        rejected_in_house: list[str] = []
        for ref in plate_refs:
            rev = self._rev(ref)
            if rev.retained_in_house:
                rejected_in_house.append(self._ref_of(rev))
                continue
            kit.add(self._ref_of(rev))

        # 一次性安全审查：套件 ∪ 每位领片人现存外借片。
        violations: list[dict[str, Any]] = []
        holders = set(self.outstanding) | {""}  # "" 代表无任何外借片的普通观众
        for holder in sorted(holders):
            combined = kit | set(self.held_by(holder))
            audit = self.auditor.audit_cell_set(
                f"kit-review:{holder or 'walk-in'}",
                [(ref, self._cells_of(ref)) for ref in sorted(combined)],
            )
            if not audit.safe:
                for coverage in audit.embargoed_completed:
                    violations.append({
                        "holder": holder or None,
                        "emblem": coverage.emblem_id + "@" + coverage.version,
                        "completing_plates": coverage.completing_plates,
                    })
        if violations:
            raise LoanPolicyError(f"public kit fails aggregation review: {violations}")

        self._kit = kit
        self._kit_sealed = True
        return {
            "kit": sorted(kit),
            "retained_in_house": sorted(rejected_in_house),
            "outstanding_reviewed": self.all_outstanding(),
        }

    def issue_manifest(
        self,
        holder: str,
        requested: list[str],
        *,
        manifest_id: str | None = None,
    ) -> LoanResult:
        """签一次出片清册；此后共享同一套件的后续请求可直接办。"""

        if self.policy != KIT:
            raise LoanPolicyError("issue_manifest is only available under the 'kit' policy")
        if not self._kit_sealed:
            raise LoanPolicyError("the public kit has not been built and reviewed")

        # 馆内留存片永远不外发，即使单独看安全。
        in_house = [ref for ref in requested if self._rev(ref).retained_in_house]
        if in_house:
            return self._deny(holder, requested, "plate_retained_in_house", in_house)

        unknown_outside = [ref for ref in requested if ref not in self._kit]
        if unknown_outside:
            return self._deny(holder, requested, "plate_not_in_reviewed_public_kit",
                              unknown_outside)

        audit = self._evaluate(holder, requested)
        if not audit.safe:
            return LoanResult("denied", holder,
                              denial=Denial.from_completed(holder, requested, audit),
                              audit=audit)

        issued: set[str] = set()
        for ref in requested:
            # 清册不得把已由该户保管的片当作新发，也不得漏记其现存外借片。
            if ref not in self.outstanding.setdefault(holder, set()):
                self.outstanding[holder].add(ref)
                issued.add(ref)
        manifest_id = manifest_id or f"manifest_{len(self._manifests) + 1}"
        record = {
            "manifest_id": manifest_id,
            "holder": holder,
            "issued": sorted(issued),
            "already_held": self.held_by(holder),
            "kit": sorted(self._kit),
        }
        self._manifests[manifest_id] = record
        return LoanResult(
            "approved", holder,
            issued=sorted(issued),
            held_after=self.held_by(holder),
            audit=audit,
            manifest_id=manifest_id,
        )

    # ---------- ledger：逐户台账办法 ----------

    def lend(self, holder: str, requested: list[str]) -> LoanResult:
        """逐案允发：按该领片者实际已领集合核对后借出。"""

        if self.policy != LEDGER:
            raise LoanPolicyError("lend is only available under the 'ledger' policy")
        if self._unreconciled.get(holder, 0) > 0:
            return self._deny(holder, requested, "return_slips_unreconciled_no_reissue")

        in_house = [ref for ref in requested if self._rev(ref).retained_in_house]
        if in_house:
            return self._deny(holder, requested, "plate_retained_in_house", in_house)

        audit = self._evaluate(holder, requested)
        if not audit.safe:
            return LoanResult("denied", holder,
                              denial=Denial.from_completed(holder, requested, audit),
                              audit=audit)

        issued = [ref for ref in requested
                  if ref not in self.outstanding.setdefault(holder, set())]
        self.outstanding[holder].update(requested)
        return LoanResult("approved", holder, issued=issued,
                          held_after=self.held_by(holder), audit=audit)

    def recall(self, holder: str, plate_refs: list[str]) -> dict[str, Any]:
        """真实收回：归还联到达并对清后，才从在外清单扣除。"""

        held = self.outstanding.setdefault(holder, set())
        returned = [ref for ref in plate_refs if ref in held]
        held.difference_update(plate_refs)
        # 每张归还联先挂账，等 reconcile 后才算对清。
        self._unreconciled[holder] = self._unreconciled.get(holder, 0) + len(returned)
        return {"holder": holder, "returned": returned,
                "unreconciled_slips": self._unreconciled[holder],
                "still_outstanding": self.held_by(holder)}

    def reconcile(self, holder: str, slips: int | None = None) -> dict[str, Any]:
        """对清归还联；未对清期间该户不能补发。"""

        pending = self._unreconciled.get(holder, 0)
        clear = pending if slips is None else min(slips, pending)
        self._unreconciled[holder] = pending - clear
        return {"holder": holder, "cleared": clear,
                "unreconciled_slips": self._unreconciled[holder]}

    def unreconciled(self, holder: str) -> int:
        return self._unreconciled.get(holder, 0)

    # ---------- 共用 ----------

    @staticmethod
    def _ref_of(rev: PlateRevision) -> str:
        return f"{rev.plate_id}@{rev.revision}"

    def _deny(self, holder: str, requested: list[str], reason: str,
              plates: list[str] | None = None) -> LoanResult:
        denial = Denial(holder=holder, requested=list(requested), reason=reason,
                        completing_plates=list(plates or []))
        return LoanResult("denied", holder, denial=denial)

    def recheck_clearance(self, holder: str, candidate_refs: list[str]) -> FrameAudit:
        """用（可能含合成片的）给定片单，重跑一次已知核件不全的清案。"""

        return self._evaluate(holder, candidate_refs)
