"""Shared follow-up responsibility and participant-scoped hosting invitations."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, model_validator

from agent_harness.business_lookup import ApplicationNumber, HostingLookupOutcome, HostingRecord
from agent_harness.hosting_acceptance import AcceptanceDecision, AcceptanceSnapshot, CompositeAcceptanceSnapshot
from agent_harness.validation import FrozenModel, NonblankString


EmployeeID = Annotated[str, Field(pattern=r"^E-[0-9]{3}$")]
ShortNote = Annotated[NonblankString, Field(max_length=300)]
type HandoffDecision = Literal["accept", "decline"]


class HandoffDenied(ValueError):
    """An identified participant lacks current authority."""


class HandoffNotFound(ValueError):
    """The resource is absent or outside the current participant's scope."""


class HandoffConflict(ValueError):
    """The shared responsibility or invitation has changed."""


def recipient_from(prompt: str) -> str | None:
    matches = {value.upper() for value in re.findall(r"(?<![a-z0-9_-])E-[0-9]{3}(?![a-z0-9_-])", prompt, re.I)}
    return next(iter(matches)) if len(matches) == 1 else None


def handoff_note(prompt: str) -> str | None:
    marker = re.search(r"(?:备注\s*[：:]|待办\s*[：:]|[，,]\s*请)\s*(.+)$", prompt)
    value = marker[1].strip() if marker else ""
    return value if 0 < len(value) <= 300 else None


class Employee(FrozenModel):
    employee_id: EmployeeID
    name: NonblankString = Field(max_length=80)


class SharedHostingCase(HostingRecord):
    responsible: EmployeeID
    revision: int = Field(default=1, ge=1)
    readers: tuple[EmployeeID, ...]
    senders: tuple[EmployeeID, ...]
    receivers: tuple[EmployeeID, ...]
    implementation_revision: int | None = Field(default=None, ge=1)
    acceptance_decision: AcceptanceDecision | None = None
    composite_acceptance: CompositeAcceptanceSnapshot | None = None

    def business_record(self) -> HostingRecord:
        return HostingRecord.model_validate(self.model_dump(include=set(HostingRecord.model_fields)))

    def permits(self, sender: str, recipient: str) -> bool:
        return (sender != recipient and self.responsible == sender and sender in self.senders
                and recipient in self.receivers and {sender, recipient} <= set(self.readers))


class HandoffFixture(FrozenModel):
    employees: tuple[Employee, ...]
    applications: tuple[SharedHostingCase, ...]

    @model_validator(mode="after")
    def validate_directory(self):
        employees = {employee.employee_id for employee in self.employees}
        numbers = {application.application_number for application in self.applications}
        if len(employees) != len(self.employees) or len(numbers) != len(self.applications):
            raise ValueError("Duplicate employee or application.")
        for item in self.applications:
            if not set((item.responsible, *item.readers, *item.senders, *item.receivers)) <= employees:
                raise ValueError("Application grants reference an unknown employee.")
        return self


class Handoff(FrozenModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    session_id: NonblankString
    application_number: ApplicationNumber
    sender: EmployeeID
    recipient: EmployeeID
    note: ShortNote
    case_revision: int = Field(ge=1)
    status: Literal["preview", "pending", "accepted", "declined"]
    sent_at: str | None = None
    decided_at: str | None = None
    reason: ShortNote | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class HostingHandoffs:
    """Own simulated grants and responsibility in the same SQLite transaction."""

    def __init__(self, root: Path, fixture: HandoffFixture) -> None:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = root / "hosting-handoffs.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS employees (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cases (number TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS handoffs (
                    id TEXT PRIMARY KEY, number TEXT NOT NULL, sender TEXT NOT NULL, recipient TEXT NOT NULL,
                    session TEXT NOT NULL, state TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_handoff ON handoffs(number) WHERE state='pending';
                CREATE TABLE IF NOT EXISTS transfers (
                    handoff_id TEXT PRIMARY KEY, number TEXT NOT NULL, previous TEXT NOT NULL, responsible TEXT NOT NULL,
                    decided_at TEXT NOT NULL);
            """)
            db.executemany("INSERT OR IGNORE INTO employees VALUES (?, ?)",
                           [(item.employee_id, item.model_dump_json()) for item in fixture.employees])
            db.executemany("INSERT OR IGNORE INTO cases VALUES (?, ?)",
                           [(item.application_number, item.model_dump_json()) for item in fixture.applications])

    @classmethod
    def from_file(cls, root: Path, path: Path):
        return cls(root, HandoffFixture.model_validate_json(path.read_bytes()))

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def _employee(db: sqlite3.Connection, employee_id: str) -> Employee | None:
        row = db.execute("SELECT payload FROM employees WHERE id=?", (employee_id,)).fetchone()
        return Employee.model_validate_json(row[0]) if row else None

    def has_employee(self, employee_id: str) -> bool:
        with closing(self._connect()) as db:
            return self._employee(db, employee_id) is not None

    @staticmethod
    def _case(db: sqlite3.Connection, number: str) -> SharedHostingCase | None:
        row = db.execute("SELECT payload FROM cases WHERE number=?", (number,)).fetchone()
        return SharedHostingCase.model_validate_json(row[0]) if row else None

    def register_submission(self, db: sqlite3.Connection, record: HostingRecord, *,
                            principal: str, readers: tuple[str, ...], senders: tuple[str, ...],
                            receivers: tuple[str, ...]) -> None:
        """Enroll a new application inside the simulator's submission transaction."""
        shared = SharedHostingCase(**record.model_dump(), responsible=principal, readers=readers,
                                   senders=senders, receivers=receivers)
        if not set((*senders, *receivers, principal)) <= set(readers) or any(
            self._employee(db, employee) is None for employee in readers
        ):
            raise ValueError("Submitted application grants must reference authorized demo employees.")
        db.execute("INSERT INTO cases VALUES (?, ?)", (record.application_number, shared.model_dump_json()))

    @staticmethod
    def _get(db: sqlite3.Connection, handoff_id: str) -> Handoff | None:
        row = db.execute("SELECT payload FROM handoffs WHERE id=?", (handoff_id,)).fetchone()
        return Handoff.model_validate_json(row[0]) if row else None

    @staticmethod
    def _save(db: sqlite3.Connection, item: Handoff) -> Handoff:
        db.execute("INSERT OR REPLACE INTO handoffs VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (item.id, item.application_number, item.sender, item.recipient, item.session_id,
                    item.status, item.model_dump_json()))
        return item

    @staticmethod
    def _has_pending(db: sqlite3.Connection, number: str) -> bool:
        return db.execute("SELECT 1 FROM handoffs WHERE number=? AND state='pending'", (number,)).fetchone() is not None

    def prepare_handoff(self, application_number: str, recipient_employee_id: str, note: str, principal: str,
                        *, session_id: str) -> Handoff:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            shared = self._case(db, application_number)
            if (shared is None or self._employee(db, recipient_employee_id) is None
                    or not shared.permits(principal, recipient_employee_id)):
                raise HandoffDenied
            if self._has_pending(db, application_number):
                raise HandoffConflict
            preview = Handoff(id=uuid4().hex, session_id=session_id, application_number=application_number,
                              sender=principal, recipient=recipient_employee_id, note=note,
                              case_revision=shared.revision, status="preview")
            db.execute("DELETE FROM handoffs WHERE sender=? AND session=? AND state='preview'", (principal, session_id))
            return self._save(db, preview)

    def confirm_handoff(self, preview_id: str, principal: str, *, session_id: str) -> Handoff:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            item = self._get(db, preview_id)
            if item is None or (item.sender, item.session_id) != (principal, session_id):
                raise HandoffNotFound
            if item.status != "preview":
                return item
            shared = self._case(db, item.application_number)
            if shared is None or not shared.permits(item.sender, item.recipient):
                raise HandoffDenied
            if shared.revision != item.case_revision or self._has_pending(db, item.application_number):
                raise HandoffConflict
            return self._save(db, item.model_copy(update={"status": "pending", "sent_at": _now()}))

    def decide_handoff(self, handoff_id: str, decision: HandoffDecision, principal: str, *,
                       reason: str | None = None) -> Handoff:
        if decision not in {"accept", "decline"}:
            raise ValueError("Unknown handoff decision.")
        status = "accepted" if decision == "accept" else "declined"
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            item = self._get(db, handoff_id)
            if item is None or item.status == "preview" or item.recipient != principal:
                raise HandoffNotFound
            if item.status == status:
                return item
            if item.status != "pending":
                raise HandoffConflict
            now = _now()
            if decision == "accept":
                shared = self._case(db, item.application_number)
                if shared is None or not shared.permits(item.sender, item.recipient):
                    raise HandoffDenied
                if shared.revision != item.case_revision:
                    raise HandoffConflict
                updated = shared.model_copy(update={"responsible": principal, "revision": shared.revision + 1})
                db.execute("UPDATE cases SET payload=? WHERE number=?",
                           (updated.model_dump_json(), item.application_number))
                db.execute("INSERT INTO transfers VALUES (?, ?, ?, ?, ?)",
                           (item.id, item.application_number, item.sender, principal, now))
            return self._save(db, Handoff.model_validate(item.model_dump() | {
                "status": status, "decided_at": now, "reason": reason if decision == "decline" else None,
            }))

    def _view(self, db: sqlite3.Connection, item: Handoff, principal: str) -> dict:
        shared = self._case(db, item.application_number)
        incoming = item.recipient == principal
        pending = item.status == "pending"
        can_accept = bool(incoming and pending and shared and shared.permits(item.sender, item.recipient)
                          and shared.revision == item.case_revision)
        view = {"id": item.id, "status": item.status, "direction": "incoming" if incoming else "outgoing",
                "can_accept": can_accept, "can_decline": incoming and pending}
        visible = (shared is not None and principal in shared.readers
                   and (not incoming or not pending or principal in shared.receivers))
        if visible:
            recipient = self._employee(db, item.recipient)
            view.update(application_number=item.application_number, sender=item.sender, recipient=item.recipient,
                        recipient_name=recipient.name if recipient else item.recipient, note=item.note,
                        responsible=shared.responsible, reason=item.reason, sent_at=item.sent_at,
                        decided_at=item.decided_at)
        return view

    def preview(self, session_id: str, principal: str) -> dict | None:
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT payload FROM handoffs WHERE session=? AND sender=? AND state='preview'",
                             (session_id, principal)).fetchone()
            return self._view(db, Handoff.model_validate_json(row[0]), principal) if row else None

    def list_handoffs(self, principal: str) -> list[dict]:
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            rows = db.execute("""SELECT payload FROM handoffs WHERE state!='preview' AND (sender=? OR recipient=?)
                               ORDER BY rowid DESC LIMIT 50""", (principal, principal))
            return [self._view(db, Handoff.model_validate_json(payload), principal) for (payload,) in rows]

    async def lookup_hosting_application(self, application_number: str, principal: str) -> HostingLookupOutcome:
        with closing(self._connect()) as db:
            item = self._case(db, application_number)
            if item is None or principal not in item.readers:
                return HostingLookupOutcome(status="not_found")
            return HostingLookupOutcome(status="found", record=item.business_record())

    async def lookup_hosting_acceptance(self, application_number: str, principal: str) -> AcceptanceSnapshot | None:
        with closing(self._connect()) as db:
            item = self._case(db, application_number)
            if item is None or principal not in item.readers:
                return None
            return AcceptanceSnapshot(application=item.business_record(),
                                      implementation_revision=item.implementation_revision,
                                      decision=item.acceptance_decision, composite=item.composite_acceptance)
