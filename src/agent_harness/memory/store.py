"""Transactional experience lifecycle and historical per-run application records."""

from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3
from pathlib import Path

from agent_harness.memory.experience import RecoveryRecipe, SOURCE_ID, SOURCE_SHA256


class ExperienceConflict(ValueError):
    pass


class ExperienceStore:
    def __init__(self, root: Path, *, scope: str):
        self.scope = scope
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = root / "experiences.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS experiences (
                    scope TEXT NOT NULL, id TEXT NOT NULL, recipe TEXT NOT NULL,
                    source_sha TEXT NOT NULL, dependencies TEXT NOT NULL,
                    state TEXT NOT NULL, revision INTEGER NOT NULL, checks TEXT NOT NULL,
                    reason TEXT, updated_at TEXT NOT NULL, PRIMARY KEY(scope,id));
                CREATE TABLE IF NOT EXISTS applications (
                    scope TEXT NOT NULL, run TEXT NOT NULL, session TEXT NOT NULL,
                    snapshot TEXT, PRIMARY KEY(scope,run));
            """)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        return dict(id=row[0], recipe=json.loads(row[1]), source_sha256=row[2],
                    dependencies=json.loads(row[3]), state=row[4], revision=row[5],
                    checks=json.loads(row[6]), reason=row[7], updated_at=row[8], benefit="not_evaluated")

    def _get(self, db):
        return self._decode(db.execute(
            "SELECT id,recipe,source_sha,dependencies,state,revision,checks,reason,updated_at "
            "FROM experiences WHERE scope=? AND id=?", (self.scope, SOURCE_ID)).fetchone())

    def get(self):
        with closing(self._connect()) as db:
            return self._get(db)

    def candidate(self, recipe: RecoveryRecipe, dependencies: dict) -> dict:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._get(db)
            if old is not None:
                return old
            db.execute("INSERT INTO experiences VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (self.scope, SOURCE_ID, recipe.model_dump_json(), SOURCE_SHA256,
                        json.dumps(dependencies, sort_keys=True), "candidate", 1, "{}",
                        None, datetime.now(timezone.utc).isoformat()))
            return self._get(db)

    def transition(self, *, revision: int, state: str, dependencies: dict | None = None,
                   checks: dict | None = None, reason: str | None = None) -> dict:
        if state not in {"active", "inactive", "rejected", "deleted"}:
            raise ValueError("Invalid experience state.")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._get(db)
            if old is None or old["revision"] != revision or old["state"] == "deleted":
                raise ExperienceConflict("Experience changed. Refresh before trying again.")
            if state == "active":
                if (dependencies is None or checks is None
                        or not all(checks.get(key) is True for key in ("source_verified", "recipe_contract", "local_replay"))):
                    raise ExperienceConflict("Mechanism verification is required before activation.")
                RecoveryRecipe.model_validate(old["recipe"])
            recipe = {} if state == "deleted" else old["recipe"]
            db.execute("UPDATE experiences SET recipe=?,dependencies=?,state=?,revision=?,checks=?,reason=?,updated_at=? "
                       "WHERE scope=? AND id=?",
                       (json.dumps(recipe), json.dumps(dependencies if dependencies is not None else old["dependencies"]),
                        state, revision + 1, json.dumps(checks if checks is not None else old["checks"]),
                        reason, datetime.now(timezone.utc).isoformat(), self.scope, SOURCE_ID))
            return self._get(db)

    def invalidate_dependencies(self, current: dict) -> dict | None:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._get(db)
            if old and old["state"] == "active" and (
                    old["dependencies"] != current or old["source_sha256"] != SOURCE_SHA256):
                db.execute("UPDATE experiences SET state='stale', revision=revision+1, reason=?, updated_at=? "
                           "WHERE scope=? AND id=?",
                           ("Source or tool dependencies changed; revalidation is required.",
                            datetime.now(timezone.utc).isoformat(), self.scope, SOURCE_ID))
                return self._get(db)
            return old

    def record_application(self, *, run: str, session: str, record: dict | None) -> None:
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO applications VALUES (?,?,?,?)",
                       (self.scope, run, session, None if record is None else json.dumps(record)))

    def history(self, session: str) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT run,snapshot FROM applications WHERE scope=? AND session=? "
                              "ORDER BY rowid DESC LIMIT 20", (self.scope, session)).fetchall()
        return [{"run_id": run, "experience": json.loads(snapshot) if snapshot else None} for run, snapshot in rows]
