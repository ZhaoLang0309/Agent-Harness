"""Single-user application state; the runtime remains the only model/tool loop."""

import asyncio
import hashlib
import json
from collections import deque
from collections.abc import Callable
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from uuid import uuid4

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.async_support import OperationCancelled, run_sync_owned
from agent_harness.cli_args import SYSTEM_PROMPT
from agent_harness.compaction import CompactionPolicy
from agent_harness.config import RunLimits
from agent_harness.permissions import PermissionDecision, ToolPermissionRequest
from agent_harness.providers.base import AsyncChatModel
from agent_harness.run_state import AgentRun
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.trace import serialize_agent_event
from agent_harness.rag.context import Knowledge
from agent_harness.rag.answer import STRUCTURED_INSTRUCTIONS, validate_answer
from agent_harness.web.knowledge import GROUNDING_INSTRUCTIONS, load_knowledge_session, save_knowledge_session

type ModelFactory = Callable[[], AbstractAsyncContextManager[AsyncChatModel]]


class UIError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


@dataclass
class RunRecord:
    session_id: str
    prompt: str
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "running"
    signal: Event = field(default_factory=Event)
    pending: dict | None = None
    decision: asyncio.Future[bool] | None = None
    task: asyncio.Task | None = None
    result: AgentRun | None = None
    error: str | None = None
    text: str = ""
    knowledge: dict | None = None
    events: deque = field(default_factory=lambda: deque(maxlen=200))

    def snapshot(self) -> dict:
        return {"id": self.id, "session_id": self.session_id, "prompt": self.prompt,
                "status": self.status, "pending": self.pending, "text": self.text,
                "events": list(self.events), "error": self.error, "knowledge": self.knowledge,
                "result": None if self.result is None else {
                    "answer": self.result.answer, "termination_reason": self.result.termination_reason,
                    "messages": self.result.messages[1:], "usage": self.result.usage.model_dump(),
                }}


class UIController:
    """Own one active run and completed histories, partitioned by workspace."""

    def __init__(self, *, workspace: Path, data_dir: Path, model_factory: ModelFactory,
                 registry: ToolRegistry, stream: bool = False, knowledge: Knowledge | None = None,
                 structured_answers: bool = False) -> None:
        self.workspace = ToolContext(workspace).workspace
        self.knowledge = knowledge
        if structured_answers and knowledge is None:
            raise ValueError("Structured grounded answers require a knowledge source.")
        self.structured_answers = structured_answers
        self.system_prompt = SYSTEM_PROMPT + GROUNDING_INSTRUCTIONS if knowledge else SYSTEM_PROMPT
        if structured_answers:
            self.system_prompt += STRUCTURED_INSTRUCTIONS
        identity = str(self.workspace) + (":rag-v1:" + knowledge.corpus.fingerprint if knowledge else "")
        if structured_answers:
            identity += ":structured-v1"
        scope = hashlib.sha256(identity.encode()).hexdigest()[:24]
        self.directory = data_dir / scope
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.model_factory, self.registry, self.stream = model_factory, registry.snapshot(), stream
        self._sessions: dict[str, AgentRun | None] = {}
        self._knowledge_turns: dict[str, list[dict]] = {}
        self._runs: dict[str, RunRecord] = {}
        self._active: RunRecord | None = None
        self._closing = False
        self.unreadable_sessions = 0
        for path in sorted(self.directory.glob("*.json"))[:100]:
            if len(path.stem) != 32 or any(c not in "0123456789abcdef" for c in path.stem) or path.is_symlink():
                continue
            try:
                if knowledge:
                    saved, turns = load_knowledge_session(path)
                else:
                    saved, turns = load_session(path=path), []
                if saved.termination_reason != "completed" or saved.messages[0]["content"] != self.system_prompt:
                    raise ValueError("Incompatible completed session")
                self._sessions[path.stem] = saved
                self._knowledge_turns[path.stem] = turns
            except (OSError, ValueError):
                self.unreadable_sessions += 1

    def sessions(self) -> list[dict]:
        return [{"id": key, "title": self._title(saved)} for key, saved in self._sessions.items()]

    def active(self) -> dict | None:
        run = self._active
        return None if run is None else {"id": run.id, "session_id": run.session_id}

    @staticmethod
    def _title(saved: AgentRun | None) -> str:
        if saved is not None:
            for message in saved.messages:
                if message["role"] == "user" and isinstance(message.get("content"), str):
                    return message["content"][:60]
        return "New conversation"

    def create_session(self) -> dict:
        if self._closing or len(self._sessions) >= 100:
            raise UIError("Session limit reached or application is closing.")
        key = uuid4().hex
        self._sessions[key] = None
        self._knowledge_turns[key] = []
        return {"id": key, "title": "New conversation"}

    def session(self, key: str) -> dict:
        if key not in self._sessions:
            raise UIError("Conversation not found.", 404)
        previous = self._sessions[key]
        run = self._runs.get(key)
        return {"id": key, "messages": [] if previous is None else previous.messages[1:],
                "run": None if run is None else run.snapshot(),
                "knowledge_turns": self._knowledge_turns.get(key, [])}

    def start(self, key: str, prompt: str) -> RunRecord:
        self.session(key)
        if self._closing or self._active is not None:
            raise UIError("Another task is active or the application is closing.")
        run = RunRecord(session_id=key, prompt=prompt)
        self._runs[key] = self._active = run
        run.task = asyncio.create_task(self._execute(run), name=f"ui-run-{run.id}")
        return run

    def _find_active(self, run_id: str) -> RunRecord:
        if self._active is None or self._active.id != run_id:
            raise UIError("Task is no longer active.")
        return self._active

    def approve(self, run_id: str, approval_id: str, allowed: bool) -> None:
        run = self._find_active(run_id)
        if (run.signal.is_set() or run.pending is None or run.pending["id"] != approval_id
                or run.decision is None or run.decision.done()):
            raise UIError("Confirmation is no longer pending.")
        run.decision.set_result(allowed)
        run.pending = None
        run.status = "running"

    def cancel(self, run_id: str) -> None:
        run = self._find_active(run_id)
        run.signal.set()
        run.status, run.pending = "stopping", None
        if run.decision is not None and not run.decision.done():
            run.decision.set_result(False)

    async def _permission(self, run: RunRecord, request: ToolPermissionRequest) -> bool:
        if run.signal.is_set():
            return False
        run.decision = asyncio.get_running_loop().create_future()
        run.pending = {"id": uuid4().hex, "call_id": request.call_id,
                       "name": request.name, "arguments": request.arguments}
        run.status = "waiting_confirmation"
        try:
            return await run.decision
        finally:
            run.pending = run.decision = None

    async def _execute(self, run: RunRecord) -> None:
        loop = asyncio.get_running_loop()

        def permission(request: ToolPermissionRequest) -> PermissionDecision:
            # Runtime permission callbacks execute in its owned worker, never the UI loop.
            future = asyncio.run_coroutine_threadsafe(self._permission(run, request), loop)
            try:
                while not run.signal.is_set():
                    try:
                        allowed = future.result(timeout=0.1)
                        return PermissionDecision(allowed=allowed, reason="Approved in UI." if allowed else "Denied in UI.")
                    except FutureTimeout:
                        continue
                return PermissionDecision(allowed=False, reason="Task cancelled.")
            finally:
                if not future.done():
                    future.cancel()

        def on_text(delta) -> None:
            run.text = (run.text + delta.text)[-24_000:]

        def on_event(event) -> None:
            payload = json.loads(serialize_agent_event(event))
            if event.kind == "model_failed":
                payload.pop("message", None)
            run.events.append(payload)

        try:
            evidence = None
            if self.knowledge is not None:
                run.knowledge = {"status": "retrieving"}
                try:
                    evidence = await run_sync_owned(
                        lambda: self.knowledge.prepare(run.prompt, cancel_event=run.signal),
                        cancel_event=run.signal,
                    )
                except (InterruptedError, OperationCancelled):
                    run.status = "cancelled"
                    run.knowledge = {"status": "cancelled"}
                    return
                except Exception:
                    run.knowledge = {"status": "error"}
                    raise
                run.knowledge = evidence.snapshot()
            if run.signal.is_set():
                run.status = "cancelled"
                return
            async with self.model_factory() as model:
                result = await run_agent_async(
                    user_input=run.prompt, system_prompt=self.system_prompt, model=model,
                    context=ToolContext(self.workspace), tool_registry=ToolRegistry() if self.knowledge else self.registry,
                    limits=RunLimits(max_history_turns=20, max_input_tokens=16_000,
                                     compaction=CompactionPolicy(mode="drop_oldest_turns")),
                    previous_run=self._sessions[run.session_id], cancel_event=run.signal,
                    permission_policy=permission, on_event=on_event,
                    stream=self.stream and not self.structured_answers,
                    on_text_delta=on_text if self.stream and not self.structured_answers else None,
                    reference_text=evidence.reference_text if evidence else None,
                )
            structured_answer = None
            if self.structured_answers and result.termination_reason == "completed":
                try:
                    structured_answer = validate_answer(result.answer or "", evidence.admitted)
                except ValueError:
                    run.status, run.error = "error", "The answer failed JSON or citation validation. No answer was saved."
                    return
                result.answer = structured_answer.display()
                result.messages[-1]["content"] = result.answer
            run.result = result
            if evidence is not None:
                run.knowledge = evidence.snapshot(result.answer or "")
            if result.termination_reason == "completed":
                path = self.directory / f"{run.session_id}.json"
                if evidence is not None:
                    turns = (self._knowledge_turns.get(run.session_id, []) +
                             [{"prompt": run.prompt, "retrieval": run.knowledge,
                               "structured_answer": structured_answer.model_dump() if structured_answer else None}])[-20:]
                    save_knowledge_session(path, result, turns)
                    self._knowledge_turns[run.session_id] = turns
                else:
                    save_session(path=path, run=result)
                self._sessions[run.session_id] = result
            run.status = result.termination_reason
        except asyncio.CancelledError:
            run.signal.set()
            run.status = "cancelled"
            if run.knowledge is not None and run.knowledge.get("status") == "retrieving":
                run.knowledge = {"status": "cancelled"}
            raise
        except Exception:
            # Provider exceptions may contain credentials, request bodies or private URLs.
            run.status, run.error = "error", "Task failed. Check configuration, connectivity and local storage. No automatic replay occurred."
        finally:
            run.pending = None
            if run.decision is not None and not run.decision.done():
                run.decision.set_result(False)
            run.decision = None
            self._active = None

    async def close(self) -> None:
        self._closing = True
        if self._active is not None:
            run = self._active
            self.cancel(run.id)
            await run.task
