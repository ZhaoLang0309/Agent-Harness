"""Saved service locators and per-conversation continuation state."""

from contextlib import closing
from pathlib import Path
import re
import sqlite3
from typing import Annotated, Literal

from pydantic import Field

from agent_harness.business_lookup import BusinessNumber
from agent_harness.validation import FrozenModel, NonblankString


type CaseAction = Literal["case_save", "case_resume", "case_switch"]
type FollowUp = Annotated[NonblankString, Field(max_length=300)]
TurnKey = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class TurnReference(FrozenModel):
    session_id: TurnKey
    turn_id: TurnKey


class SavedCase(FrozenModel):
    service_id: NonblankString = "hosting"
    application_number: BusinessNumber
    follow_up: FollowUp | None = None
    plan: TurnReference | None = None
    lookup: TurnReference | None = None


class PendingCaseRead(FrozenModel):
    service_id: NonblankString = "hosting"
    action: CaseAction
    application_number: BusinessNumber
    follow_up: FollowUp | None = None


class CaseSelection(FrozenModel):
    active_service_id: NonblankString = "hosting"
    active_number: BusinessNumber | None = None
    pending: PendingCaseRead | None = None


def case_follow_up(prompt: str) -> str | None:
    marker = re.search(r"(?:下次|备注\s*[：:])\s*(.+)", prompt)
    if marker is None:
        return None
    return marker[1].strip(" 。\t")[:300].rstrip() or None


def explicit_case_save(prompt: str) -> bool:
    return bool(re.match(
        r"^\s*(?:(?:请帮我|帮我|请)\s*)?保存\s*"
        r"(?:[A-Z][A-Z0-9]{0,15}-\S+|(?:这项|这单|该事项|该申请|服务器托管事项|服务器托管申请|托管事项|工单|事项|申请)"
        r"(?=$|[\s，。；,:;]|[A-Z][A-Z0-9]{0,15}-))",
        prompt,
        re.IGNORECASE,
    ))


class CaseStore:
    """A local registry whose keys are partitioned by the server-owned scope."""

    def __init__(self, root: Path, *, scope: str) -> None:
        self.scope = scope
        self.path = root / "hosting-cases.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS cases (
                    scope TEXT NOT NULL, service TEXT NOT NULL, number TEXT NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY(scope, service, number));
            """)

    def _get(self, db: sqlite3.Connection, number: str, service_id: str) -> SavedCase | None:
        row = db.execute("SELECT payload FROM cases WHERE scope=? AND service=? AND number=?",
                         (self.scope, service_id, number)).fetchone()
        return None if row is None else SavedCase.model_validate_json(row[0])

    def get(self, number: str, *, service_id: str = "hosting") -> SavedCase | None:
        with closing(sqlite3.connect(self.path)) as db:
            return self._get(db, number, service_id)

    def save(self, number: str, *, service_id: str = "hosting", follow_up: str | None = None, plan: TurnReference | None = None,
             lookup: TurnReference | None = None) -> SavedCase:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            before = self._get(db, number, service_id) or SavedCase(service_id=service_id, application_number=number)
            saved = SavedCase(service_id=service_id, application_number=number, follow_up=follow_up or before.follow_up,
                                plan=plan or before.plan, lookup=lookup or before.lookup)
            db.execute("INSERT OR REPLACE INTO cases VALUES (?, ?, ?, ?)",
                       (self.scope, saved.service_id, number, saved.model_dump_json()))
            return saved
