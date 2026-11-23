"""Owned, bounded extraction and verification jobs for the fixed experience source."""

import asyncio
from threading import Event

from agent_harness.async_support import run_sync_owned
from agent_harness.memory.experience import (
    RecoveryRecipe, dependency_versions, extraction_messages, load_source, verify_mechanism,
)
from agent_harness.memory.store import ExperienceConflict


class ExperienceLearner:
    def __init__(self, store, model_factory):
        self.store, self.model_factory = store, model_factory
        self.task = None
        self.signal = Event()
        self.status = {"status": "idle", "error": None}

    @property
    def running(self):
        return self.task is not None and not self.task.done()

    def start(self, *, revision: int | None = None):
        if self.running:
            raise ExperienceConflict("Experience processing is already running.")
        existing = self.store.get()
        if revision is None and existing is not None:
            return {"status": "already_processed", "error": None}
        if revision is not None and (existing is None or existing["revision"] != revision or existing["state"] == "deleted"):
            raise ExperienceConflict("Experience changed. Refresh before revalidation.")
        self.signal = Event()
        self.status = {"status": "running", "error": None}
        self.task = asyncio.create_task(self._run(existing), name="experience-learning")
        return self.status

    async def _run(self, existing):
        candidate = None
        phase = "source_verification"
        try:
            source = load_source()
            dependencies = dependency_versions()
            if existing is None:
                phase = "model_extraction"
                async with asyncio.timeout(60), self.model_factory() as model:
                    reply = await model.generate(messages=extraction_messages(source), tools=None)
                phase = "invalid_recipe"
                if (not reply.choices or reply.choices[0].message.tool_calls
                        or reply.choices[0].finish_reason != "stop"):
                    raise ValueError("Expected a final recipe.")
                recipe = RecoveryRecipe.model_validate_json(reply.choices[0].message.content or "")
                if self.signal.is_set():
                    raise asyncio.CancelledError
                candidate = self.store.candidate(recipe, dependencies)
                if candidate["state"] == "active":
                    self.status = {"status": "completed", "error": None}
                    return
            else:
                candidate = existing
                recipe = RecoveryRecipe.model_validate(candidate["recipe"])
            if candidate["state"] == "deleted":
                raise ExperienceConflict("Experience was deleted.")
            phase = "mechanism_verification"
            checks = await run_sync_owned(lambda: verify_mechanism(recipe), cancel_event=self.signal)
            if self.signal.is_set():
                raise asyncio.CancelledError
            if dependencies != dependency_versions():
                raise ValueError("Dependencies changed during verification.")
            self.store.transition(revision=candidate["revision"], state="active",
                                  dependencies=dependencies, checks=checks)
            self.status = {"status": "completed", "error": None}
        except asyncio.CancelledError:
            self._leave_inactive(candidate, "Learning cancelled before activation.")
            self.status = {"status": "cancelled", "error": None}
            raise
        except Exception:
            self._leave_inactive(candidate, "Learning or verification failed.")
            self.status = {"status": "error", "error": phase}

    def _leave_inactive(self, candidate, reason):
        if candidate is not None and candidate["state"] != "active":
            try:
                self.store.transition(revision=candidate["revision"], state="inactive", reason=reason)
            except Exception:
                # A concurrent deletion or storage failure must not be reversed.
                pass

    def cancel(self):
        if not self.running:
            raise ExperienceConflict("No experience processing is running.")
        self.signal.set()
        self.status = {"status": "cancelled", "error": None}
        self.task.cancel()

    async def close(self):
        if self.running:
            self.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
