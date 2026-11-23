"""User-scoped preference snapshots and atomic, revision-aware changes."""

from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import sqlite3
from typing import Literal

from agent_harness.validation import FrozenModel


type ProcedureFormat = Literal["numbered_steps", "short_paragraphs"]


class PreferenceSnapshot(FrozenModel):
    revision: int = 0
    procedure_format: ProcedureFormat | None = None
    updated_at: str | None = None
    origin: str | None = None


class PreferenceConflict(ValueError):
    pass


class PreferenceStore:
    def __init__(self, root: Path, *, principal: str, workspace: Path):
        self.scope = sha256((principal + "\0" + str(workspace.resolve())).encode()).hexdigest()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = root / "preferences.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS profiles (
                    scope TEXT PRIMARY KEY, revision INTEGER NOT NULL, value TEXT,
                    updated_at TEXT, origin TEXT);
                CREATE TABLE IF NOT EXISTS receipts (
                    scope TEXT NOT NULL, operation TEXT NOT NULL, request TEXT NOT NULL,
                    result TEXT NOT NULL, PRIMARY KEY(scope, operation));
                CREATE TABLE IF NOT EXISTS snapshots (
                    scope TEXT NOT NULL, run TEXT NOT NULL, result TEXT NOT NULL, session TEXT,
                    PRIMARY KEY(scope, run));
            """)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def _read(self, db) -> PreferenceSnapshot:
        row = db.execute("SELECT revision, value, updated_at, origin FROM profiles WHERE scope=?",
                         (self.scope,)).fetchone()
        if row is None:
            return PreferenceSnapshot()
        return PreferenceSnapshot(revision=row[0], procedure_format=row[1], updated_at=row[2], origin=row[3])

    def read(self) -> PreferenceSnapshot:
        with closing(self._connect()) as db:
            return self._read(db)

    def confirmed(self, operation: str, origin: str) -> bool:
        with closing(self._connect()) as db:
            row = db.execute("SELECT request FROM receipts WHERE scope=? AND operation=?",
                             (self.scope, operation)).fetchone()
        return row is not None and PreferenceSnapshot.model_validate_json(row[0]).origin == origin

    def change(self, *, value: ProcedureFormat | None, revision: int, operation: str,
               origin: str) -> PreferenceSnapshot:
        request = PreferenceSnapshot(revision=revision, procedure_format=value, origin=origin).model_dump_json()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            receipt = db.execute("SELECT request, result FROM receipts WHERE scope=? AND operation=?",
                                 (self.scope, operation)).fetchone()
            if receipt:
                if receipt[0] != request:
                    raise PreferenceConflict("This operation was already used for a different change.")
                return PreferenceSnapshot.model_validate_json(receipt[1])
            current = self._read(db)
            if current.revision != revision:
                raise PreferenceConflict("Preferences changed. Refresh and review the current value.")
            result = PreferenceSnapshot(revision=revision + 1, procedure_format=value,
                                        origin=origin, updated_at=datetime.now(timezone.utc).isoformat())
            db.execute("INSERT OR REPLACE INTO profiles VALUES (?, ?, ?, ?, ?)",
                       (self.scope, result.revision, value, result.updated_at, origin))
            db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)",
                       (self.scope, operation, request, result.model_dump_json()))
            return result

    def record_run(self, run: str, snapshot: PreferenceSnapshot, session: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO snapshots VALUES (?, ?, ?, ?)", (self.scope, run, snapshot.model_dump_json(), session))

    def history(self, session: str) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT run, result FROM snapshots WHERE scope=? AND session=? ORDER BY rowid DESC LIMIT 20",
                              (self.scope, session)).fetchall()
        return [{"run_id": run, **PreferenceSnapshot.model_validate_json(result).model_dump()} for run, result in rows]
