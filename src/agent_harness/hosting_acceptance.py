"""Read-only interpretation of version-bound hosting acceptance records."""

from typing import Literal

from pydantic import Field, field_validator, model_validator

from agent_harness.business_lookup import ApplicationNumber, HostingRecord
from agent_harness.validation import FrozenModel, NonblankString


class AcceptanceDecision(FrozenModel):
    id: NonblankString = Field(max_length=64)
    application_number: ApplicationNumber
    implementation_revision: int = Field(ge=1)
    outcome: Literal["passed", "returned"]
    basis: NonblankString = Field(max_length=500)
    correction: NonblankString | None = Field(default=None, max_length=500)
    recorded_at: NonblankString

    @field_validator("recorded_at")
    @classmethod
    def has_timezone(cls, value: str) -> str:
        return HostingRecord.has_timezone(value)

    @model_validator(mode="after")
    def correction_requires_return(self):
        if self.outcome == "passed" and self.correction is not None:
            raise ValueError("A passed decision cannot request a correction.")
        return self


type ChildID = Literal["rack_installation", "network_connectivity"]
CHILD_LABELS: dict[ChildID, str] = {
    "rack_installation": "指定机位安装确认",
    "network_connectivity": "网络连通确认",
}


class ChildDecision(FrozenModel):
    id: NonblankString = Field(max_length=64)
    application_number: ApplicationNumber
    child_id: ChildID
    work_revision: int = Field(ge=1)
    outcome: Literal["passed", "returned"]
    basis: NonblankString = Field(max_length=500)
    correction: NonblankString | None = Field(default=None, max_length=500)
    recorded_at: NonblankString

    @field_validator("recorded_at")
    @classmethod
    def has_timezone(cls, value: str) -> str:
        return HostingRecord.has_timezone(value)

    @model_validator(mode="after")
    def correction_requires_return(self):
        if self.outcome == "passed" and self.correction is not None:
            raise ValueError("A passed decision cannot request a correction.")
        return self


class ChildWork(FrozenModel):
    child_id: ChildID
    work_revision: int = Field(ge=1)
    decision: ChildDecision | None = None
    available: bool = True


class ChildPassBinding(FrozenModel):
    child_id: ChildID
    work_revision: int = Field(ge=1)
    decision_id: NonblankString = Field(max_length=64)


class ParentDecision(FrozenModel):
    id: NonblankString = Field(max_length=64)
    application_number: ApplicationNumber
    source: NonblankString = Field(max_length=160)
    basis: NonblankString = Field(max_length=500)
    recorded_at: NonblankString
    bindings: tuple[ChildPassBinding, ...] = Field(min_length=2, max_length=2)

    @field_validator("recorded_at")
    @classmethod
    def has_timezone(cls, value: str) -> str:
        return HostingRecord.has_timezone(value)

    @model_validator(mode="after")
    def bind_both_children(self):
        if {binding.child_id for binding in self.bindings} != CHILD_LABELS.keys():
            raise ValueError("A parent decision must bind exactly the two required children.")
        return self


class CompositeAcceptanceSnapshot(FrozenModel):
    children: tuple[ChildWork, ...] = Field(max_length=2)
    parent_decision: ParentDecision | None = None

    @model_validator(mode="after")
    def unique_children(self):
        if len({child.child_id for child in self.children}) != len(self.children):
            raise ValueError("Duplicate acceptance child.")
        return self


class ChildResult(FrozenModel):
    child_id: ChildID
    status: Literal["passed", "returned", "pending", "stale", "unavailable"]
    decision: ChildDecision | None = None

    def display(self) -> str:
        label = CHILD_LABELS[self.child_id]
        if self.status == "stale":
            return f"{label}：仅有旧版本验收结果，当前版本暂无法核实。"
        if self.status == "unavailable":
            return f"{label}：暂无法核实。"
        if self.status == "pending":
            return f"{label}：待验收。"
        decision = self.decision
        assert decision is not None
        if self.status == "passed":
            return f"{label}：已通过。{decision.basis}"
        correction = decision.correction or "业务记录未提供具体补正要求。"
        return f"{label}：已退回。原因：{decision.basis}。补正：{correction}"


class AcceptanceSnapshot(FrozenModel):
    application: HostingRecord
    implementation_revision: int | None = Field(default=None, ge=1)
    decision: AcceptanceDecision | None = None
    composite: CompositeAcceptanceSnapshot | None = None


class AcceptanceResult(FrozenModel):
    status: Literal["passed", "returned", "pending", "stale", "unavailable", "not_found", "awaiting_parent"]
    snapshot: AcceptanceSnapshot | None = None
    children: tuple[ChildResult, ...] = ()
    parent_decision: ParentDecision | None = None
    stale_parent_decision: bool = False

    def display(self) -> str:
        view = self.snapshot
        if self.status == "not_found":
            return "未找到当前账号可查看的申请，请核对编号。"
        if view is None:
            return "暂时无法核实当前验收结果。"
        number = view.application.application_number
        if self.children:
            return self._display_composite(number)
        if self.status == "stale":
            return f"申请 {number}：验收记录对应旧实施版本，暂无法核实当前版本是否办结。"
        if self.status == "pending":
            progress = "已审批通过" if view.application.status == "approved" else "审批中"
            wait = "尚无实施记录，等待实施后验收" if view.implementation_revision is None else "等待验收"
            return f"申请 {number}：{progress}，{wait}，尚未办结。"
        decision = view.decision
        assert decision is not None
        evidence = f"\n\n来源：{view.application.source} · 验收记录：{decision.id} · 记录时间：{decision.recorded_at}"
        if self.status == "passed":
            return f"申请 {number} 已办结。验收依据：{decision.basis}" + evidence
        correction = decision.correction or "业务记录未提供具体补正要求。"
        return f"申请 {number} 尚未办结。退回原因：{decision.basis}\n\n补正：{correction}" + evidence

    def _display_composite(self, number: str) -> str:
        headings = {
            "passed": "已办结", "returned": "待补正", "pending": "待子事项验收",
            "awaiting_parent": "待整单验收", "unavailable": "暂无法核实当前验收结果",
        }
        text = f"申请 {number}：{headings[self.status]}。\n\n" + "\n".join(
            f"- {child.display()}" for child in self.children)
        if self.stale_parent_decision:
            text += "\n\n现有整单结论未覆盖当前子事项结果，需重新进行整单验收。"
        if self.parent_decision:
            parent = self.parent_decision
            text += (f"\n\n整单验收依据：{parent.basis}\n\n来源：{parent.source} · "
                     f"验收记录：{parent.id} · 记录时间：{parent.recorded_at}")
        return text


def _assess_child(number: str, child_id: ChildID, child: ChildWork | None) -> ChildResult:
    if child is None or not child.available:
        return ChildResult(child_id=child_id, status="unavailable")
    decision = child.decision
    if decision is None:
        return ChildResult(child_id=child_id, status="pending")
    if decision.application_number != number or decision.child_id != child_id:
        return ChildResult(child_id=child_id, status="unavailable")
    if decision.work_revision != child.work_revision:
        return ChildResult(child_id=child_id, status="stale")
    return ChildResult(child_id=child_id, status=decision.outcome, decision=decision)


def _assess_composite(number: str, snapshot: AcceptanceSnapshot,
                      composite: CompositeAcceptanceSnapshot) -> AcceptanceResult:
    work = {child.child_id: child for child in composite.children}
    children = tuple(_assess_child(number, child_id, work.get(child_id)) for child_id in CHILD_LABELS)
    sanitized = snapshot.model_copy(update={"composite": None, "decision": None})
    states = {child.status for child in children}
    if states & {"unavailable", "stale"}:
        return AcceptanceResult(status="unavailable", snapshot=sanitized, children=children)
    if "returned" in states:
        return AcceptanceResult(status="returned", snapshot=sanitized, children=children)
    if "pending" in states or snapshot.application.status != "approved":
        return AcceptanceResult(status="pending", snapshot=sanitized, children=children)
    parent = composite.parent_decision
    current = {(child.child_id, child.decision.work_revision, child.decision.id)
               for child in children if child.decision is not None}
    if (parent is not None and parent.application_number == number
            and current == {(item.child_id, item.work_revision, item.decision_id) for item in parent.bindings}):
        return AcceptanceResult(status="passed", snapshot=sanitized, children=children, parent_decision=parent)
    return AcceptanceResult(status="awaiting_parent", snapshot=sanitized, children=children,
                            stale_parent_decision=parent is not None)


def assess_hosting_acceptance(number: str, snapshot: AcceptanceSnapshot | None) -> AcceptanceResult:
    if snapshot is None:
        return AcceptanceResult(status="not_found")
    if snapshot.application.application_number != number:
        return AcceptanceResult(status="unavailable")
    if snapshot.composite is not None:
        return _assess_composite(number, snapshot, snapshot.composite)
    decision = snapshot.decision
    if decision and decision.application_number != number:
        return AcceptanceResult(status="unavailable")
    if decision is None:
        return AcceptanceResult(status="pending", snapshot=snapshot)
    if snapshot.implementation_revision != decision.implementation_revision:
        return AcceptanceResult(status="stale", snapshot=snapshot.model_copy(update={"decision": None}))
    if snapshot.application.status != "approved":
        return AcceptanceResult(status="unavailable")
    return AcceptanceResult(status=decision.outcome, snapshot=snapshot)
