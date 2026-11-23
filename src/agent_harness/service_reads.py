"""Read-only service contracts and the offline VPN incident adapter."""

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, TypeAdapter, field_validator, model_validator

from agent_harness.business_lookup import BusinessNumber, HostingLookupOutcome, HostingRecord
from agent_harness.validation import FrozenModel, NonblankString


class ServiceRecord(FrozenModel):
    service_id: NonblankString
    application_number: BusinessNumber
    status: NonblankString = Field(max_length=100)
    updated_at: NonblankString = Field(max_length=64)
    next_step: NonblankString | None = Field(default=None, max_length=240)
    source: NonblankString = Field(max_length=100)

    @field_validator("updated_at")
    @classmethod
    def has_timezone(cls, value: str) -> str:
        return HostingRecord.has_timezone(value)


class ServiceReadOutcome(FrozenModel):
    status: Literal["found", "not_found", "unavailable"]
    record: ServiceRecord | None = None

    @model_validator(mode="after")
    def record_only_on_match(self):
        if (self.record is not None) != (self.status == "found"):
            raise ValueError("Only a found outcome carries a record.")
        return self

    def display(self) -> str:
        if self.status == "not_found":
            return "未找到当前账号可查看的记录，请核对编号。"
        if self.status == "unavailable":
            return "暂时无法核实当前进度，请稍后重试。"
        record = self.record
        assert record is not None
        text = (f"{record.application_number}：{record.status}。\n\n"
                f"来源：{record.source} · 记录更新时间：{record.updated_at}")
        return text + (f"\n\n下一步：{record.next_step}。" if record.next_step else "")


type ReadOutcome = HostingLookupOutcome | ServiceReadOutcome


@dataclass(frozen=True)
class ServiceReader:
    lookup: Callable[[str, str], Coroutine[Any, Any, ReadOutcome]]
    outcome: type[HostingLookupOutcome] | type[ServiceReadOutcome] = ServiceReadOutcome


class SimulatedVPNIncident(FrozenModel):
    record: ServiceRecord
    visible_to: tuple[NonblankString, ...]

    @model_validator(mode="after")
    def vpn_reference(self):
        if self.record.service_id != "vpn" or not self.record.application_number.startswith("VPN-"):
            raise ValueError("Expected a VPN incident reference.")
        return self


_RECORDS = TypeAdapter(tuple[SimulatedVPNIncident, ...])


class SimulatedVPNLookup:
    def __init__(self, records: tuple[SimulatedVPNIncident, ...]):
        self._records = {item.record.application_number: item for item in records}
        if len(self._records) != len(records):
            raise ValueError("Duplicate VPN incident number.")

    @classmethod
    def from_file(cls, path: Path):
        return cls(_RECORDS.validate_json(path.read_bytes()))

    async def lookup(self, number: str, principal: str) -> ServiceReadOutcome:
        incident = self._records.get(number)
        if incident is None or principal not in incident.visible_to:
            return ServiceReadOutcome(status="not_found")
        return ServiceReadOutcome(status="found", record=incident.record)
