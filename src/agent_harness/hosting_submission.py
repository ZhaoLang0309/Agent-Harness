"""Offline hosting drafts, authoritative receipts, and guarded submission."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, TypeAdapter, field_validator, model_validator

from agent_harness.business_lookup import ApplicationNumber, HostingLookup, HostingLookupOutcome, HostingRecord
from agent_harness.hosting_handoff import HostingHandoffs
from agent_harness.validation import FrozenModel, NonblankString


DraftID = Annotated[str, Field(pattern=r"^HD-[0-9]{4}$")]
SubmissionID = Annotated[str, Field(pattern=r"^SUB-[0-9a-f]{32}$")]
_REQUIRED = ("purpose", "responsible_contact", "administrator_contact", "device_parameters", "environment")


def submission_target(prompt: str, *, receipt: bool = False) -> str | None:
    pattern = r"SUB-[0-9a-f]{32}" if receipt else r"HD-[0-9]{4}"
    values = set(re.findall(rf"(?<![A-Za-z0-9_-]){pattern}(?![A-Za-z0-9_-])", prompt))
    return next(iter(values)) if len(values) == 1 else None


class DraftPreview(FrozenModel):
    draft_id: DraftID
    revision: int = Field(ge=1)
    unit: NonblankString = Field(max_length=160)
    details: dict[str, str] = Field(max_length=12)


class SimulatedDraft(DraftPreview):
    readers: tuple[NonblankString, ...]
    submitters: tuple[NonblankString, ...]
    handoff_senders: tuple[NonblankString, ...] = ()
    handoff_receivers: tuple[NonblankString, ...] = ()

    def missing(self) -> tuple[str, ...]:
        return tuple(name for name in _REQUIRED if not self.details.get(name, "").strip())

    def preview(self) -> DraftPreview:
        return DraftPreview.model_validate(self.model_dump(include=set(DraftPreview.model_fields)))


class SubmittedApplication(FrozenModel):
    record: HostingRecord
    draft_at_submission: DraftPreview


class Preparation(FrozenModel):
    status: Literal["ready", "denied", "incomplete"]
    preview: DraftPreview | None = None
    missing: tuple[str, ...] = ()


class SubmitRequest(FrozenModel):
    draft_id: DraftID
    revision: int = Field(ge=1)
    submission_id: SubmissionID
    attempt: int = Field(ge=1)


class SubmitReceipt(SubmitRequest):
    status: Literal["accepted", "not_accepted"]
    application_number: ApplicationNumber | None = None
    reason: Literal["permission_changed", "draft_changed", "incomplete", "closed"] | None = None
    received_at: NonblankString

    @field_validator("received_at")
    @classmethod
    def check_timestamp(cls, value: str) -> str:
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError("Receipt time must include a timezone.")
        return value

    @model_validator(mode="after")
    def check_outcome(self):
        accepted = self.status == "accepted"
        if accepted != (self.application_number is not None) or accepted == (self.reason is not None):
            raise ValueError("Receipt outcome does not match its fields.")
        return self

    def matches(self, request: SubmitRequest) -> bool:
        return self.model_dump(include=set(SubmitRequest.model_fields)) == request.model_dump()


_DRAFTS = TypeAdapter(tuple[SimulatedDraft, ...])


def _open(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path, timeout=5)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SimulatedHostingSubmission:
    def __init__(self, root: Path, drafts: tuple[SimulatedDraft, ...], *, fallback: HostingLookup | None = None,
                 handoffs: HostingHandoffs | None = None):
        self.handoffs = handoffs
        self.path = handoffs.path if handoffs else root / "simulated-hosting.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        self.fallback = fallback
        identifiers = {draft.draft_id for draft in drafts}
        if len(identifiers) != len(drafts):
            raise ValueError("Duplicate simulated draft.")
        with closing(_open(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS bindings (
                    id TEXT PRIMARY KEY, draft TEXT UNIQUE NOT NULL, actor TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS applications (
                    number TEXT PRIMARY KEY, draft TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS receipts (
                    id TEXT NOT NULL, attempt INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (id, attempt));
            """)
            db.executemany("INSERT OR IGNORE INTO drafts VALUES (?, ?)",
                           [(draft.draft_id, draft.model_dump_json()) for draft in drafts])

    @classmethod
    def from_file(cls, root: Path, path: Path, *, fallback: HostingLookup | None = None,
                  handoffs: HostingHandoffs | None = None):
        return cls(root, _DRAFTS.validate_json(path.read_bytes()), fallback=fallback, handoffs=handoffs)

    @staticmethod
    def _draft(db: sqlite3.Connection, draft_id: str) -> SimulatedDraft | None:
        row = db.execute("SELECT payload FROM drafts WHERE id=?", (draft_id,)).fetchone()
        return SimulatedDraft.model_validate_json(row[0]) if row else None

    def prepare_hosting_submission(self, draft_id: str, principal: str) -> Preparation:
        with closing(_open(self.path)) as db:
            draft = self._draft(db, draft_id)
            if draft is None or principal not in draft.submitters or principal not in draft.readers:
                return Preparation(status="denied")
            missing = draft.missing()
            if missing:
                return Preparation(status="incomplete", missing=missing)
            return Preparation(status="ready", preview=draft.preview())

    def can_read_draft(self, draft_id: str, principal: str) -> bool:
        with closing(_open(self.path)) as db:
            draft = self._draft(db, draft_id)
            return draft is not None and principal in draft.readers

    @staticmethod
    def _receipt(db: sqlite3.Connection, submission_id: str, attempt: int | None = None) -> SubmitReceipt | None:
        if attempt is not None:
            row = db.execute("SELECT payload FROM receipts WHERE id=? AND attempt=?", (submission_id, attempt)).fetchone()
        else:
            row = db.execute("SELECT payload FROM receipts WHERE id=? ORDER BY attempt DESC LIMIT 1",
                             (submission_id,)).fetchone()
        return SubmitReceipt.model_validate_json(row[0]) if row else None

    async def lookup_submission_receipt(self, submission_id: str, principal: str) -> SubmitReceipt | None:
        with closing(_open(self.path)) as db:
            db.execute("BEGIN")
            binding = db.execute("SELECT draft, actor FROM bindings WHERE id=?", (submission_id,)).fetchone()
            if binding is None or binding[1] != principal:
                return None
            draft = self._draft(db, binding[0])
            if draft is None or principal not in draft.readers:
                return None
            return self._receipt(db, submission_id)

    async def submit_hosting_draft(self, request: SubmitRequest, principal: str) -> SubmitReceipt:
        return self._finish_attempt(request, principal, close=False)

    def close_unaccepted_attempt(self, request: SubmitRequest, principal: str) -> SubmitReceipt:
        """Simulate a terminal business decision that fences the closed attempt."""
        return self._finish_attempt(request, principal, close=True)

    def _finish_attempt(self, request: SubmitRequest, principal: str, *, close: bool) -> SubmitReceipt:
        with closing(_open(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            draft = self._draft(db, request.draft_id)
            if draft is None:
                raise ValueError("Draft unavailable.")
            binding = db.execute("SELECT draft, actor FROM bindings WHERE id=?", (request.submission_id,)).fetchone()
            if binding is None:
                if request.attempt != 1:
                    raise ValueError("First attempt must start at one.")
                db.execute("INSERT INTO bindings VALUES (?, ?, ?)",
                           (request.submission_id, request.draft_id, principal))
            elif binding != (request.draft_id, principal):
                raise ValueError("Submission binding does not match.")
            previous = self._receipt(db, request.submission_id, request.attempt)
            if previous is not None:
                if not previous.matches(request) or (previous.status == "accepted" and principal not in draft.readers):
                    raise ValueError("Attempt receipt unavailable.")
                return previous
            latest = self._receipt(db, request.submission_id)
            if latest is not None and (latest.status != "not_accepted" or latest.attempt + 1 != request.attempt):
                raise ValueError("Previous attempt is not retryable.")
            if close:
                reason = "closed"
            elif principal not in draft.submitters or principal not in draft.readers:
                reason = "permission_changed"
            elif draft.revision != request.revision:
                reason = "draft_changed"
            elif draft.missing():
                reason = "incomplete"
            else:
                reason = None
            now = _now()
            number = None
            if reason is None:
                allocated = 3001 + db.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
                if allocated > 3999:
                    raise ValueError("Simulated application number range is exhausted.")
                number = f"HT-{allocated}"
                record = HostingRecord(application_number=number, status="under_review", updated_at=now)
                application = SubmittedApplication(record=record, draft_at_submission=draft.preview())
                db.execute("INSERT INTO applications VALUES (?, ?, ?)",
                           (number, draft.draft_id, application.model_dump_json()))
                if self.handoffs is not None:
                    self.handoffs.register_submission(db, record, principal=principal, readers=draft.readers,
                                                      senders=draft.handoff_senders, receivers=draft.handoff_receivers)
            receipt = SubmitReceipt(**request.model_dump(), status="accepted" if number else "not_accepted",
                                    application_number=number, reason=reason, received_at=now)
            db.execute("INSERT INTO receipts VALUES (?, ?, ?)",
                       (request.submission_id, request.attempt, receipt.model_dump_json()))
            return receipt

    async def lookup_hosting_application(self, application_number: str, principal: str) -> HostingLookupOutcome:
        if self.handoffs is not None:
            return await self.handoffs.lookup_hosting_application(application_number, principal)
        with closing(_open(self.path)) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT draft, payload FROM applications WHERE number=?", (application_number,)).fetchone()
            if row:
                draft = self._draft(db, row[0])
                if draft is not None and principal in draft.readers:
                    application = SubmittedApplication.model_validate_json(row[1])
                    return HostingLookupOutcome(status="found", record=application.record)
                return HostingLookupOutcome(status="not_found")
        if self.fallback is not None:
            return await self.fallback.lookup_hosting_application(application_number, principal)
        return HostingLookupOutcome(status="not_found")


class SubmissionOperation(FrozenModel):
    request: SubmitRequest
    session_id: NonblankString
    status: Literal["awaiting_confirmation", "cancelled", "expired", "dispatching",
                    "unknown", "not_accepted", "accepted"]
    confirmation_id: NonblankString
    expires_at: float
    preview: DraftPreview
    receipt: SubmitReceipt | None = None

    def message(self, *, show_application: bool = True) -> str:
        identifier = self.request.submission_id
        match self.status:
            case "awaiting_confirmation":
                return f"请核对草稿 {self.request.draft_id} 的提交预览。确认后才会提交。"
            case "cancelled":
                return "已取消确认。没有提交申请。"
            case "expired":
                return "确认已过期。请重新预览后再确认。"
            case "dispatching" | "unknown":
                return f"提交结果待核实。请查询提交回执 {identifier}。"
            case "not_accepted":
                reasons = {"permission_changed": "提交权限已变更", "draft_changed": "草稿版本已变更",
                           "incomplete": "草稿信息不完整", "closed": "业务端已确认本次未受理"}
                assert self.receipt is not None
                return f"本次未受理（{reasons[self.receipt.reason]}）。请重新预览并确认。提交标识：{identifier}。"
            case "accepted":
                assert self.receipt is not None
                if not show_application:
                    return "当前无法核实可查看的提交回执。"
                return f"申请已受理，申请编号：{self.receipt.application_number}。提交标识：{identifier}。"


class SubmissionStore:
    """Confirmation claims and recovery state, independent of business transactions."""

    confirmation_seconds = 300

    def __init__(self, root: Path, *, scope: str):
        self.scope = scope
        self.path = root / "hosting-submissions.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(_open(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS operations (
                    scope TEXT NOT NULL, id TEXT NOT NULL, draft TEXT NOT NULL,
                    session TEXT NOT NULL, confirmation TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY (scope, id), UNIQUE (scope, draft), UNIQUE (scope, confirmation));
                CREATE TABLE IF NOT EXISTS submission_events (
                    scope TEXT NOT NULL, id TEXT NOT NULL, attempt INTEGER NOT NULL,
                    status TEXT NOT NULL, recorded_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS session_previews (
                    scope TEXT NOT NULL, session TEXT NOT NULL, operation TEXT NOT NULL, PRIMARY KEY (scope, session));
            """)

    def _get(self, db: sqlite3.Connection, by: Literal["id", "draft", "confirmation"],
             value: str) -> SubmissionOperation | None:
        row = db.execute(f"SELECT payload FROM operations WHERE scope=? AND {by}=?",
                         (self.scope, value)).fetchone()
        return SubmissionOperation.model_validate_json(row[0]) if row else None

    def get(self, submission_id: str) -> SubmissionOperation | None:
        with closing(_open(self.path)) as db:
            return self._get(db, "id", submission_id)

    def for_session(self, session_id: str) -> SubmissionOperation | None:
        with closing(_open(self.path)) as db:
            row = db.execute("SELECT operation FROM session_previews WHERE scope=? AND session=?",
                             (self.scope, session_id)).fetchone()
            operation = self._get(db, "id", row[0]) if row else None
            return operation if operation and operation.session_id == session_id else None

    def _save(self, db: sqlite3.Connection, operation: SubmissionOperation) -> SubmissionOperation:
        request = operation.request
        db.execute("INSERT OR REPLACE INTO operations VALUES (?, ?, ?, ?, ?, ?)",
                   (self.scope, request.submission_id, request.draft_id, operation.session_id,
                    operation.confirmation_id, operation.model_dump_json()))
        db.execute("INSERT INTO submission_events VALUES (?, ?, ?, ?, ?)",
                   (self.scope, request.submission_id, request.attempt, operation.status, _now()))
        return operation

    @staticmethod
    def clock() -> float:
        return datetime.now(timezone.utc).timestamp()

    def preview(self, session_id: str, draft: DraftPreview) -> SubmissionOperation:
        with closing(_open(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = self._get(db, "draft", draft.draft_id)
            if previous and previous.status in {"dispatching", "unknown", "accepted"}:
                return previous
            now = self.clock()
            if (previous and previous.status == "awaiting_confirmation" and previous.session_id == session_id
                    and previous.preview == draft and previous.expires_at > now):
                return previous
            for (payload,) in db.execute("SELECT payload FROM operations WHERE scope=? AND session=?",
                                         (self.scope, session_id)).fetchall():
                other = SubmissionOperation.model_validate_json(payload)
                if other.status == "awaiting_confirmation" and other.request.draft_id != draft.draft_id:
                    self._save(db, other.model_copy(update={"status": "cancelled"}))
            identifier = previous.request.submission_id if previous else "SUB-" + uuid4().hex
            attempt = previous.request.attempt + (previous.status == "not_accepted") if previous else 1
            request = SubmitRequest(draft_id=draft.draft_id, revision=draft.revision,
                                    submission_id=identifier, attempt=attempt)
            operation = self._save(db, SubmissionOperation(
                request=request, session_id=session_id, status="awaiting_confirmation", confirmation_id=uuid4().hex,
                expires_at=now + self.confirmation_seconds, preview=draft))
            db.execute("INSERT OR REPLACE INTO session_previews VALUES (?, ?, ?)",
                       (self.scope, session_id, identifier))
            return operation

    def decide(self, session_id: str, confirmation_id: str, allowed: bool
               ) -> tuple[SubmissionOperation | None, bool]:
        with closing(_open(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            operation = self._get(db, "confirmation", confirmation_id)
            if operation is None or operation.session_id != session_id:
                return None, False
            if operation.status != "awaiting_confirmation":
                return operation, False
            status = "expired" if operation.expires_at <= self.clock() else "dispatching" if allowed else "cancelled"
            return self._save(db, operation.model_copy(update={"status": status})), status == "dispatching"

    def observe(self, request: SubmitRequest, receipt: SubmitReceipt | None
                ) -> SubmissionOperation | None:
        with closing(_open(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            operation = self._get(db, "id", request.submission_id)
            if operation is None or operation.request != request or operation.status not in {"dispatching", "unknown"}:
                return operation
            if receipt is None or not receipt.matches(request):
                if operation.status == "unknown":
                    return operation
                return self._save(db, operation.model_copy(update={"status": "unknown"}))
            return self._save(db, operation.model_copy(update={"status": receipt.status, "receipt": receipt}))
