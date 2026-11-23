"""Read-only status observations for the simulated hosting service."""

from datetime import datetime
from pathlib import Path
import re
from typing import Annotated, Literal, Protocol

from pydantic import Field, TypeAdapter, field_validator, model_validator

from agent_harness.validation import FrozenModel, NonblankString


ApplicationNumber = Annotated[str, Field(pattern=r"^HT-[0-9]{4}$")]
BusinessNumber = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9]{0,15}-[0-9]{4}$")]
_NUMBER = TypeAdapter(ApplicationNumber)
_SOURCE = "模拟网上办事大厅"


def resolve_application_number(prompt: str, *, same_matter: bool, active: str | None) -> str | None:
    return resolve_business_number(prompt, prefix="HT", known_prefixes=("HT",), same_matter=same_matter, active=active)


def resolve_business_number(prompt: str, *, prefix: str, known_prefixes: tuple[str, ...],
                            same_matter: bool, active: str | None) -> str | None:
    tokens = re.findall(r"[A-Za-z0-9_０-９－-]+", prompt)
    prefixes = "|".join(re.escape(value) for value in known_prefixes)
    candidates = {token.upper() for token in tokens if re.search(rf"(?:{prefixes})[-－0-9０-９]", token, re.I)}
    if candidates:
        if len(candidates) == 1:
            number = next(iter(candidates))
            if re.fullmatch(rf"{re.escape(prefix)}-[0-9]{{4}}", number):
                return number
        return None
    return active if same_matter else None


class HostingRecord(FrozenModel):
    application_number: ApplicationNumber
    status: Literal["under_review", "approved"]
    updated_at: NonblankString = Field(max_length=64)
    next_step: NonblankString | None = Field(default=None, max_length=240)
    source: Literal["模拟网上办事大厅"] = _SOURCE

    @field_validator("updated_at")
    @classmethod
    def has_timezone(cls, value: str) -> str:
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError("Record time must include a timezone.")
        return value


class HostingLookupOutcome(FrozenModel):
    status: Literal["found", "not_found", "unavailable"]
    record: HostingRecord | None = None

    @model_validator(mode="after")
    def record_only_on_match(self):
        if (self.record is not None) != (self.status == "found"):
            raise ValueError("Only a found outcome carries a record.")
        return self

    def display(self) -> str:
        if self.status == "not_found":
            return "未找到当前账号可查看的申请，请核对编号。"
        if self.status == "unavailable":
            return "暂时无法核实当前进度，请稍后重试。"
        record = self.record
        assert record is not None
        status = "已审批通过" if record.status == "approved" else "审批中"
        text = (f"申请 {record.application_number}：{status}。\n\n"
                f"来源：{record.source} · 记录更新时间：{record.updated_at}")
        return text + (f"\n\n下一步：{record.next_step}。" if record.next_step else "")


class HostingLookup(Protocol):
    async def lookup_hosting_application(self, application_number: str, principal: str) -> HostingLookupOutcome: ...


class SimulatedHostingRecord(HostingRecord):
    requesting_unit: NonblankString
    visible_to: tuple[NonblankString, ...] = Field(max_length=16)


_RECORDS = TypeAdapter(Annotated[tuple[SimulatedHostingRecord, ...], Field(max_length=200)])


class SimulatedHostingLookup:
    def __init__(self, records: tuple[SimulatedHostingRecord, ...]) -> None:
        self._records = {record.application_number: record for record in records}
        if len(self._records) != len(records):
            raise ValueError("Duplicate hosting application number.")

    @classmethod
    def from_file(cls, path: Path) -> "SimulatedHostingLookup":
        return cls(_RECORDS.validate_json(path.read_bytes()))

    async def lookup_hosting_application(self, application_number: str, principal: str) -> HostingLookupOutcome:
        _NUMBER.validate_python(application_number)
        record = self._records.get(application_number)
        if record is None or principal not in record.visible_to:
            return HostingLookupOutcome(status="not_found")
        view = HostingRecord.model_validate(record.model_dump(exclude={"requesting_unit", "visible_to"}))
        return HostingLookupOutcome(status="found", record=view)
