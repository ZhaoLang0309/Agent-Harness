"""Single-user application state; the runtime remains the only model/tool loop."""

import asyncio
import hashlib
import json
import sqlite3
from collections import deque
from collections.abc import Callable
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import AbstractAsyncContextManager, ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Literal
from uuid import uuid4

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.async_support import OperationCancelled, await_cancellable, run_sync_owned
from agent_harness.business_lookup import HostingLookup, HostingLookupOutcome, resolve_business_number
from agent_harness.cases import (
    CaseAction, CaseSelection, CaseStore, PendingCaseRead, TurnReference, case_follow_up, explicit_case_save,
)
from agent_harness.cli_args import SYSTEM_PROMPT
from agent_harness.compaction import CompactionPolicy
from agent_harness.config import RunLimits
from agent_harness.event import AgentEventHandler
from agent_harness.hosting_acceptance import AcceptanceResult, AcceptanceSnapshot, assess_hosting_acceptance
from agent_harness.hosting_handoff import (
    HandoffConflict, HandoffDecision, HandoffDenied, HostingHandoffs, handoff_note, recipient_from,
)
from agent_harness.hosting_submission import (
    SimulatedHostingSubmission, SubmissionOperation, SubmissionStore, SubmitReceipt, submission_target,
)
from agent_harness.permissions import PermissionDecision, ToolPermissionRequest
from agent_harness.providers.base import AsyncChatModel
from agent_harness.run_state import AgentRun
from agent_harness.service_routing import (
    PendingRoute, ROUTER_INSTRUCTIONS, RoutingDecision, ServiceCatalog, ServiceReadConfig,
    route_reply, router_input, validate_route,
)
from agent_harness.service_reads import ReadOutcome, ServiceReader, ServiceRecord
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.trace import serialize_agent_event
from agent_harness.rag.agent import run_knowledge_turn
from agent_harness.rag.answer import AnswerFailure, AnswerIssue, CONVERSATION_INSTRUCTIONS
from agent_harness.rag.conversation import KnowledgeMode
from agent_harness.rag.versioned import VersionedKnowledge
from agent_harness.web.knowledge import load_knowledge_session, reusable_evidence, save_knowledge_session

from agent_harness.web.run_metrics import RunMetricsCollector
from agent_harness.web.admission import RunAdmission
from agent_harness.web.document_library import DocumentLibrary
from agent_harness.web.hybrid_setup import HybridSetup
from agent_harness.rag.model_download import PreparationError
from agent_harness.rag.imported import DocumentInputError
from agent_harness.memory.experience import dependency_versions, experience_instructions, matches_edit_task
from agent_harness.memory.learning import ExperienceLearner
from agent_harness.memory.store import ExperienceStore
from agent_harness.web.preferences import PreferenceConflict, PreferenceSnapshot, PreferenceStore
from agent_harness.web.preference_context import (
    add_preference_tool, explicit_preference_request, preference_instructions, project_preferences,
)

type ModelFactory = Callable[[], AbstractAsyncContextManager[AsyncChatModel]]


class UIError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


@dataclass
class RunRecord:
    session_id: str
    prompt: str
    knowledge_mode: KnowledgeMode = "auto"
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "running"
    signal: Event = field(default_factory=Event)
    pending: dict | None = None
    decision: asyncio.Future[bool] | None = None
    task: asyncio.Task | None = None
    result: AgentRun | None = None
    error: str | None = None
    failure_category: AnswerFailure | None = None
    validation_issues: tuple[AnswerIssue, ...] = ()
    recovery_attempted: bool = False
    text: str = ""
    knowledge: dict | None = None
    routing: RoutingDecision | None = None
    service_name: str | None = None
    metrics: dict | None = None
    preferences: PreferenceSnapshot = field(default_factory=PreferenceSnapshot)
    preference_result: dict | None = None
    experience: dict | None = None
    events: deque = field(default_factory=lambda: deque(maxlen=200))

    def snapshot(self) -> dict:
        return {"id": self.id, "session_id": self.session_id, "prompt": self.prompt,
                "status": self.status, "knowledge_mode": self.knowledge_mode, "pending": self.pending, "text": self.text,
                "events": list(self.events), "error": self.error, "knowledge": self.knowledge,
                "metrics": self.metrics,
                "routing": self.routing.model_dump(mode="json") if self.routing else None,
                "service_name": self.service_name,
                "preferences": self.preferences.model_dump(), "preference_result": self.preference_result,
                "experience": self.experience,
                "failure_category": self.failure_category, "recovery_attempted": self.recovery_attempted,
                "validation_issues": [issue.model_dump() for issue in self.validation_issues],
                "result": None if self.result is None else {
                    "answer": self.result.answer, "termination_reason": self.result.termination_reason,
                    "messages": self.result.messages[1:], "usage": self.result.usage.model_dump(),
                }}


class UIController:
    """Own one active run and completed histories, partitioned by workspace."""

    def __init__(self, *, workspace: Path, data_dir: Path, model_factory: ModelFactory,
                 registry: ToolRegistry, stream: bool = False,
                 knowledge: VersionedKnowledge | None = None, principal: str = "local-user",
                 service_catalog: ServiceCatalog | None = None,
                 hosting_lookup: HostingLookup | None = None,
                 hosting_submission: SimulatedHostingSubmission | None = None,
                 hosting_handoffs: HostingHandoffs | None = None,
                 service_readers: dict[str, ServiceReader] | None = None,
                 admission: RunAdmission | None = None, read_only: bool = False,
                 documents: DocumentLibrary | None = None,
                 knowledge_model_factory: ModelFactory | None = None,
                 hybrid: HybridSetup | None = None) -> None:
        self.workspace = ToolContext(workspace).workspace
        self.knowledge = knowledge
        self.admission = admission
        self.read_only = read_only
        self.documents = documents
        self.hybrid = hybrid
        self.hybrid_job: dict | None = None
        self._hybrid_cancel: Event | None = None
        self._hybrid_resources = ExitStack()
        self.knowledge_model_factory = knowledge_model_factory
        if service_catalog is not None:
            if knowledge is None:
                raise ValueError("Service routing requires local knowledge.")
            service_catalog.check_sources({u.source_id for u in knowledge.acquire_snapshot().knowledge.corpus.evidence})
        self.service_catalog = service_catalog
        if hosting_lookup is not None and (service_catalog is None or
                                           not any(service.id == "hosting" for service in service_catalog.services)):
            raise ValueError("Hosting lookup requires the hosting service catalog entry.")
        self.hosting_lookup = hosting_lookup
        self.service_readers = dict(service_readers or {})
        if hosting_lookup is not None:
            async def read_hosting(number, actor):
                return await self.hosting_lookup.lookup_hosting_application(number, actor)

            self.service_readers["hosting"] = ServiceReader(read_hosting, HostingLookupOutcome)
        if any(service_catalog is None or not any(item.id == identifier and item.read is not None
                                                   for item in service_catalog.services)
               for identifier in self.service_readers if identifier != "hosting"):
            raise ValueError("Each read adapter requires a service catalog read definition.")
        if read_only and not self.service_readers:
            raise ValueError("Concurrent read mode requires configured service readers.")
        self.hosting_submission = hosting_submission
        self.hosting_handoffs = hosting_handoffs
        if hosting_handoffs is not None and hosting_lookup is not hosting_handoffs:
            raise ValueError("Hosting handoff and lookup require the same authorized records.")
        if hosting_submission is not None and hosting_lookup is None:
            raise ValueError("Hosting submission requires the authorized hosting reader.")
        self.principal = principal
        self.system_prompt = SYSTEM_PROMPT + CONVERSATION_INSTRUCTIONS if knowledge else SYSTEM_PROMPT
        identity = str(self.workspace) + (":rag-conversation:" + knowledge.knowledge_base_id if knowledge else "")
        if principal != "local-user":
            identity += ":principal:" + principal
        scope = hashlib.sha256(identity.encode()).hexdigest()[:24]
        self.directory = data_dir / scope
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if documents is not None:
            documents.restore()
            self.knowledge = documents.source
        self.preferences = PreferenceStore(data_dir, principal=principal, workspace=self.workspace)
        self.submissions = SubmissionStore(data_dir, scope=self.preferences.scope) if hosting_submission else None
        self.cases = CaseStore(data_dir, scope=self.preferences.scope) if self.service_readers else None
        self.experiences = ExperienceStore(data_dir, scope=self.preferences.scope)
        self.learner = ExperienceLearner(self.experiences, model_factory)
        self.model_factory, self.registry, self.stream = model_factory, registry.snapshot(), stream
        self._sessions: dict[str, AgentRun | None] = {}
        self._knowledge_turns: dict[str, list[dict]] = {}
        self._prior_chat: dict[str, list] = {}
        self._case_selections: dict[str, CaseSelection] = {}
        self._runs: dict[str, RunRecord] = {}
        self._active: RunRecord | None = None
        self._closing = False
        self._publishing: asyncio.Task | None = None
        self.unreadable_sessions = 0
        for path in sorted(self.directory.glob("*.json"))[:100]:
            if len(path.stem) != 32 or any(c not in "0123456789abcdef" for c in path.stem) or path.is_symlink():
                continue
            try:
                selection = None
                prior_chat = []
                if documents is not None:
                    try:
                        saved, turns, selection = load_knowledge_session(path, prior_chat=prior_chat)
                    except ValueError:
                        saved, turns = load_session(path=path), []
                elif knowledge:
                    saved, turns, selection = load_knowledge_session(path)
                else:
                    saved, turns = load_session(path=path), []
                if saved is not None and (saved.termination_reason != "completed"
                                          or saved.messages[0]["content"] != self.system_prompt):
                    raise ValueError("Incompatible completed session")
                self._sessions[path.stem] = saved
                self._knowledge_turns[path.stem] = turns
                if turns and documents is not None:
                    self._prior_chat[path.stem] = prior_chat
                if selection is not None:
                    self._case_selections[path.stem] = selection
            except (OSError, ValueError):
                self.unreadable_sessions += 1

    def sessions(self) -> list[dict]:
        return [{"id": key, "title": self._session_title(key, saved)} for key, saved in self._sessions.items()]

    def _session_title(self, key: str, saved: AgentRun | None) -> str:
        turns = self._knowledge_turns[key]
        if turns and (saved is None or self.service_catalog is not None):
            return turns[0]["prompt"][:60]
        return self._title(saved)

    def active(self) -> dict | None:
        run = self._active
        return None if run is None else {"id": run.id, "session_id": run.session_id}

    def start_learning(self, revision: int | None = None):
        if self._closing or self._active is not None or self._publishing is not None:
            raise UIError("Wait for current work before processing experience.")
        return self.learner.start(revision=revision)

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
        selection = self._case_selections.get(key) if self.cases is not None else None
        return {"id": key, "messages": [] if previous is None else previous.messages[1:],
                "prior_chat": self._prior_chat.get(key),
                "run": None if run is None else run.snapshot(),
                "knowledge_turns": self._knowledge_turns.get(key, []),
                "active_case_number": selection.active_number if selection else None,
                "active_case_service": (self.service_catalog.by_id(selection.active_service_id).name
                                        if selection and selection.active_number
                                        and selection.active_service_id in self.service_readers else None),
                "hosting_submission": self._submission_view(self.submissions.for_session(key)) if self.submissions else None,
                "handoff_preview": self.hosting_handoffs.preview(key, self.principal) if self.hosting_handoffs else None,
                "preference_history": self.preferences.history(key),
                "experience_history": self.experiences.history(key)}

    def start(self, key: str, prompt: str, knowledge_mode: KnowledgeMode = "auto") -> RunRecord:
        if key not in self._sessions:
            raise UIError("Conversation not found.", 404)
        if self.documents is not None and self.knowledge is None and self._knowledge_turns[key]:
            raise UIError("Restore the knowledge base before continuing this conversation.")
        if knowledge_mode != "auto" and self.knowledge is None:
            raise UIError("Knowledge mode requires a configured local knowledge base.", 400)
        if self._closing or self._active is not None or self.learner.running:
            raise UIError("Another task is active or the application is closing.")
        lease = None
        if self.admission is not None:
            if self.admission.closed:
                raise UIError("The application is closing.", 503)
            lease = self.admission.try_acquire()
            if lease is None:
                raise UIError("Read capacity is full. Try again after a query finishes.", 429)
        try:
            run = self._start_run(key, prompt, knowledge_mode)
        except BaseException:
            if lease is not None:
                lease.release()
            raise
        if lease is not None:
            def release_after_run(task: asyncio.Task) -> None:
                if self._active is run:
                    if task.cancelled():
                        run.status = "cancelled"
                    self._active = None
                lease.release()

            run.task.add_done_callback(release_after_run)
        return run

    def _start_run(self, key: str, prompt: str, knowledge_mode: KnowledgeMode) -> RunRecord:
        try:
            snapshot = self.preferences.read()
            record = self.experiences.invalidate_dependencies(dependency_versions())
            tool_names = {tool["function"]["name"] for tool in self.registry.api_tools()} if self.knowledge is None else set()
            applicable = record if record and record["state"] == "active" and matches_edit_task(prompt, tool_names) else None
            run = RunRecord(session_id=key, prompt=prompt, knowledge_mode=knowledge_mode,
                            preferences=snapshot, experience=applicable)
            self.preferences.record_run(run.id, snapshot, key)
            self.experiences.record_application(run=run.id, session=key, record=applicable)
        except (OSError, ValueError, sqlite3.Error):
            raise UIError("Cannot read or record saved preferences. Check local storage.", 503) from None
        operation = self._execute(run)
        try:
            run.task = asyncio.create_task(operation, name=f"ui-run-{run.id}")
        except BaseException:
            operation.close()
            raise
        self._runs[key] = self._active = run
        return run

    def _find_active(self, run_id: str) -> RunRecord:
        if self._active is None or self._active.id != run_id:
            raise UIError("Task is no longer active.", 404 if self.read_only else 409)
        return self._active

    def approve(self, run_id: str, approval_id: str, allowed: bool) -> None:
        try:
            confirmed = self.preferences.confirmed(approval_id, run_id)
        except (OSError, sqlite3.Error):
            raise UIError("Cannot verify preference confirmation. Check local storage.", 503) from None
        if confirmed:
            if not allowed:
                raise UIError("Preference already saved. Use Saved preferences to change it.")
            return
        run = self._find_active(run_id)
        if (run.signal.is_set() or run.pending is None or run.pending["id"] != approval_id
                or run.decision is None or run.decision.done()):
            raise UIError("Confirmation is no longer pending.")
        if run.pending["name"] == "propose_preference" and allowed:
            try:
                saved = self.preferences.change(
                    value=run.pending["arguments"]["procedure_format"],
                    revision=run.pending["revision"], operation=approval_id, origin=run.id)
            except PreferenceConflict as error:
                raise UIError(str(error)) from None
            except (OSError, sqlite3.Error):
                raise UIError("Preference could not be saved. Check local storage and retry.", 503) from None
            run.preference_result = {"status": "saved", "revision": saved.revision, "approval_id": approval_id}
        run.decision.set_result(allowed)
        run.pending = None
        run.status = "running"

    async def _propose_preference(self, run: RunRecord, arguments):
        if run.preference_result is not None:
            return run.preference_result
        if not explicit_preference_request(run.prompt) or run.signal.is_set():
            return {"status": "not_authorized"}
        run.decision = asyncio.get_running_loop().create_future()
        run.pending = {"id": uuid4().hex, "name": "propose_preference",
                       "arguments": arguments.model_dump(), "revision": run.preferences.revision,
                       "source_turn": run.id}
        run.status = "waiting_confirmation"
        try:
            allowed = await run.decision
            return run.preference_result or {"status": "denied" if not allowed else "not_saved"}
        finally:
            run.pending = run.decision = None

    def _preference_tools(self, run: RunRecord, registry: ToolRegistry) -> ToolRegistry:
        if not explicit_preference_request(run.prompt):
            return registry

        async def propose(context, arguments):
            return await self._propose_preference(run, arguments)

        return add_preference_tool(registry, propose)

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
            if request.name == "propose_preference":
                return PermissionDecision(allowed=True, reason="The preference tool requests its own UI confirmation.")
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

        metrics = RunMetricsCollector() if self.knowledge is not None else None
        if metrics is not None and self.documents is not None and run.session_id not in self._prior_chat:
            previous = self._sessions[run.session_id]
            self._prior_chat[run.session_id] = previous.messages[1:] if previous else []

        def on_event(event) -> None:
            if metrics is not None:
                metrics.observe(event)
            payload = json.loads(serialize_agent_event(event))
            if event.kind == "model_failed":
                payload.pop("message", None)
            run.events.append(payload)

        try:
            if run.signal.is_set():
                run.status = "cancelled"
                return
            limits = RunLimits(max_history_turns=20, max_input_tokens=16_000,
                               compaction=CompactionPolicy(mode="drop_oldest_turns"))
            if metrics is not None:
                await self._execute_knowledge(run, limits, on_event, metrics)
                return
            async with self.model_factory() as model:
                result = await run_agent_async(
                    user_input=run.prompt, system_prompt=self.system_prompt, model=model,
                    context=ToolContext(self.workspace), tool_registry=self._preference_tools(run, self.registry.snapshot()),
                    limits=limits, previous_run=self._sessions[run.session_id], cancel_event=run.signal,
                    permission_policy=permission, on_event=on_event, stream=self.stream,
                    on_text_delta=on_text if self.stream else None,
                    capture_projection=lambda: lambda messages: project_preferences(
                        messages, preference_instructions(run.preferences) + experience_instructions(run.experience)),
                )
            run.result = result
            if result.termination_reason == "completed":
                save_session(path=self.directory / f"{run.session_id}.json", run=result)
                self._sessions[run.session_id] = result
            run.status = result.termination_reason
        except asyncio.CancelledError:
            run.signal.set()
            run.status = "cancelled"
            raise
        except Exception:
            # Provider exceptions may contain credentials, request bodies or private URLs.
            run.status, run.error = "error", "Task failed. Check configuration, connectivity and local storage. No automatic replay occurred."
        finally:
            run.pending = None
            if run.decision is not None and not run.decision.done():
                run.decision.set_result(False)
            run.decision = None
            try:
                if metrics is not None and run.status != "completed":
                    run.metrics = metrics.snapshot()
                    self._save_failed_knowledge_turn(run)
            finally:
                self._active = None

    def _save_failed_knowledge_turn(self, run: RunRecord) -> None:
        turns = self._knowledge_turns[run.session_id]
        record = {"id": run.id, "mode": run.knowledge_mode, "prompt": run.prompt,
                  "status": run.status, "failure_category": run.failure_category,
                  "validation_issues": [issue.model_dump() for issue in run.validation_issues],
                  "recovery_attempted": run.recovery_attempted, "metrics": run.metrics}
        if run.routing is not None:
            record.update(routing=run.routing.model_dump(), service_name=run.service_name)
        updated = (turns + [record])[-20:]
        try:
            save_knowledge_session(self.directory / f"{run.session_id}.json",
                                   self._sessions[run.session_id], updated,
                                   case_selection=self._case_selections.get(run.session_id),
                                   prior_chat=self._prior_chat.get(run.session_id))
        except (OSError, ValueError):
            run.error = "This turn could not be recorded. Check local session storage."
            return
        self._knowledge_turns[run.session_id] = updated

    @staticmethod
    def _pending_route(turns: list[dict]) -> PendingRoute | None:
        for turn in reversed(turns):
            if turn.get("routing") is not None:
                pending = turn.get("pending_route")
                return PendingRoute.model_validate_json(json.dumps(pending)) if pending else None
        return None

    def _read_config(self, service_id: str) -> ServiceReadConfig:
        config = self.service_catalog.by_id(service_id).read
        return config or ServiceReadConfig(reference_prefix="HT", reference_label="服务器托管申请编号")

    def _resolve_number(self, prompt: str, service_id: str, *, same_matter: bool = False,
                        active: str | None = None) -> str | None:
        prefix = self._read_config(service_id).reference_prefix
        prefixes = tuple({prefix, *(service.read.reference_prefix for service in self.service_catalog.services
                                    if service.read is not None),
                          *(self._read_config(identifier).reference_prefix for identifier in self.service_readers)})
        return resolve_business_number(prompt, prefix=prefix, known_prefixes=prefixes,
                                       same_matter=same_matter, active=active)

    def _active_service_number(self, turns: list[dict], service_id: str) -> str | None:
        for turn in reversed(turns):
            route = turn.get("routing")
            if not route:
                continue
            if (route["intent"] == "answer" and route["status"] == "matched"
                    and tuple(route["service_ids"]) == (service_id,)
                    and self._resolve_number(turn["prompt"], service_id) is None):
                continue
            return turn.get("active_application_number") if tuple(route["service_ids"]) == (service_id,) else None
        return None

    def _active_read_service(self, turns: list[dict], selection: CaseSelection) -> str | None:
        for turn in reversed(turns):
            decision = turn.get("routing")
            if decision and (turn.get("active_application_number") or decision["intent"] in {
                "business_status", "hosting_status", "hosting_acceptance",
            }):
                ids = decision["service_ids"]
                if len(ids) == 1 and ids[0] in self.service_readers:
                    return ids[0]
        return selection.active_service_id if selection.active_number else None

    async def _route_service(self, run: RunRecord, limits: RunLimits, on_event,
                             metrics: RunMetricsCollector, turns: list[dict]) -> int:
        catalog = self.service_catalog
        assert catalog is not None
        selection = self._case_selections.get(run.session_id, CaseSelection())
        pending = self._pending_route(turns)
        if pending and any(identifier not in {s.id for s in catalog.services}
                           for identifier in pending.decision.service_ids):
            pending = None
        async with self.model_factory() as model:
            result = await run_agent_async(
                user_input=router_input(run.prompt, catalog, pending,
                                        hosting_status_available=self.hosting_lookup is not None,
                                        has_active_hosting_lookup=bool(
                                            self._selected_number(selection, "hosting") or self._active_service_number(turns, "hosting")
                                        ) if self.hosting_lookup is not None else False,
                                        has_pending_case_read=selection.pending is not None,
                                        hosting_submission_available=self.hosting_submission is not None,
                                        hosting_handoff_available=self.hosting_handoffs is not None,
                                        read_service_ids=tuple(self.service_readers),
                                        active_read_service=self._active_read_service(turns, selection),
                                        pending_case_service=selection.pending.service_id if selection.pending else None),
                system_prompt=ROUTER_INSTRUCTIONS,
                model=model, context=ToolContext(self.workspace), tool_registry=ToolRegistry(),
                limits=limits.model_copy(update={"max_steps": 1}), cancel_event=run.signal, on_event=on_event,
            )
        if run.signal.is_set() or result.termination_reason == "cancelled":
            run.status = "cancelled"
            return 0
        try:
            if result.termination_reason != "completed":
                raise ValueError("Routing did not complete.")
            decision = validate_route(result.answer or "", catalog, pending,
                                      hosting_status_available=self.hosting_lookup is not None,
                                      hosting_submission_available=self.hosting_submission is not None,
                                      hosting_handoff_available=self.hosting_handoffs is not None,
                                      read_service_ids=tuple(self.service_readers))
        except ValueError:
            run.status = "invalid_service_route"
            return 0
        if decision.intent in {"hosting_status", "business_status", "handoff_preview", "hosting_acceptance"} or decision.intent.startswith(("case_", "submission_")):
            decision = decision.model_copy(update={"query": run.prompt})
        run.routing = decision
        if decision.status == "matched":
            run.service_name = catalog.by_id(decision.service_ids[0]).name
            return result.model_calls
        reply = route_reply(decision, catalog)
        unresolved = None
        if decision.status == "needs_clarification":
            original = run.prompt
            if pending and decision.continues_pending:
                original = (pending.prompt + "\n" + run.prompt)[:12000]
            unresolved = PendingRoute(prompt=original, decision=decision, reply=reply)
        self._save_service_turn(run, metrics, turns, route_reply=reply,
                                pending_route=unresolved.model_dump() if unresolved else None)
        return 0

    def _save_service_turn(self, run: RunRecord, metrics: RunMetricsCollector,
                           turns: list[dict], *, case_selection: CaseSelection | None = None, **fields) -> None:
        assert run.routing is not None
        run.metrics = metrics.snapshot()
        record = {"id": run.id, "mode": run.knowledge_mode, "prompt": run.prompt,
                  "routing": run.routing.model_dump(), "metrics": run.metrics, **fields}
        updated = (turns + [record])[-20:]
        selection = case_selection if case_selection is not None else self._case_selections.get(run.session_id)
        save_knowledge_session(self.directory / f"{run.session_id}.json", self._sessions[run.session_id], updated,
                               case_selection=selection)
        self._knowledge_turns[run.session_id] = updated
        if case_selection is not None:
            self._case_selections[run.session_id] = case_selection
        run.status = "completed"

    def _submission_view(self, operation: SubmissionOperation | None) -> dict | None:
        if operation is None:
            return None
        business = self.hosting_submission
        assert business is not None and self.submissions is not None
        status = operation.status
        if not business.can_read_draft(operation.request.draft_id, self.principal):
            return {"status": "unavailable", "message": "当前无法核实可查看的提交回执。"}
        if status == "dispatching":
            status = "unknown"
        if status == "awaiting_confirmation" and operation.expires_at <= self.submissions.clock():
            status = "expired"
        return {"status": status, "submission_id": operation.request.submission_id,
                "attempt": operation.request.attempt, "message": operation.model_copy(update={"status": status}).message(),
                "confirmation_id": operation.confirmation_id if status == "awaiting_confirmation" else None,
                "preview": operation.preview.model_dump() if status == "awaiting_confirmation" else None}

    def _handoff_service(self) -> HostingHandoffs:
        if self.hosting_handoffs is None:
            raise UIError("Hosting handoff is unavailable.", 404)
        return self.hosting_handoffs

    def list_hosting_handoffs(self) -> list[dict]:
        return self._handoff_service().list_handoffs(self.principal)

    def confirm_hosting_handoff(self, session_id: str, preview_id: str) -> dict:
        if session_id not in self._sessions:
            raise UIError("Handoff not found.", 404)
        item = self._handoff_service().confirm_handoff(preview_id, self.principal, session_id=session_id)
        return {"id": item.id, "status": item.status}

    def decide_hosting_handoff(self, handoff_id: str, decision: HandoffDecision, reason: str | None) -> dict:
        item = self._handoff_service().decide_handoff(handoff_id, decision, self.principal, reason=reason)
        return {"id": item.id, "status": item.status}

    def _prepare_hosting_handoff(self, run: RunRecord, metrics: RunMetricsCollector, turns: list[dict]) -> None:
        selection = self._case_selections.get(run.session_id, CaseSelection())
        active = self._selected_number(selection, "hosting")
        number = self._resolve_number(run.prompt, "hosting", same_matter=True, active=active)
        recipient = recipient_from(run.prompt)
        note = handoff_note(run.prompt)
        message = "请指定一个服务器托管申请编号、一个员工工号，并用「备注：」填写待跟进内容。"
        if number and recipient and note:
            try:
                self._handoff_service().prepare_handoff(number, recipient, note, self.principal, session_id=run.session_id)
                message = "请核对交接预览，再确认发出邀请。待接收期间仍由当前跟进人负责。"
            except HandoffDenied:
                message = "无法准备交接。请核对工号及双方的当前交接权限。"
            except HandoffConflict:
                message = "这项申请已有待接收的交接邀请。"
        self._save_service_turn(run, metrics, turns, route_reply=message)

    async def decide_hosting_submission(self, session_id: str, confirmation_id: str, allowed: bool) -> dict:
        store, business = self.submissions, self.hosting_submission
        if store is None or business is None or session_id not in self._sessions:
            raise UIError("Confirmation not found.", 404)
        if self._closing:
            raise UIError("The application is closing.", 503)
        operation, dispatch = store.decide(session_id, confirmation_id, allowed)
        if operation is None:
            raise UIError("Confirmation not found.", 404)
        if dispatch:
            receipt = None
            try:
                async with asyncio.timeout(5):
                    response = await business.submit_hosting_draft(operation.request, self.principal)
                receipt = SubmitReceipt.model_validate(response)
            except Exception:
                pass
            finally:
                operation = store.observe(operation.request, receipt)
        result = self._submission_view(operation)
        assert result is not None
        return result

    async def _handle_hosting_submission(self, run: RunRecord, metrics: RunMetricsCollector,
                                         turns: list[dict]) -> None:
        store, business = self.submissions, self.hosting_submission
        assert store is not None and business is not None and run.routing is not None
        checking = run.routing.intent == "submission_receipt"
        target = submission_target(run.prompt, receipt=checking)
        if target is None:
            message = "请提供一个提交标识。" if checking else "请指定一份预置的服务器托管草稿编号，例如 HD-0001。"
        elif checking:
            operation = store.get(target)
            message = "当前无法核实可查看的提交回执。"
            if operation is not None and business.can_read_draft(operation.request.draft_id, self.principal):
                try:
                    async with asyncio.timeout(5):
                        raw = await await_cancellable(lambda: business.lookup_submission_receipt(target, self.principal),
                                                      cancel_event=run.signal)
                    receipt = SubmitReceipt.model_validate(raw) if raw is not None else None
                except OperationCancelled:
                    run.status = "cancelled"
                    return
                except Exception:
                    receipt = None
                if run.signal.is_set():
                    run.status = "cancelled"
                    return
                latest = store.observe(operation.request, receipt)
                if latest and latest.status in {"dispatching", "unknown"}:
                    message = latest.message()
                elif latest and receipt is not None and receipt.matches(latest.request):
                    view = self._submission_view(latest)
                    message = view["message"]
                elif latest and latest.status in {"awaiting_confirmation", "cancelled", "expired"}:
                    message = "该提交尚无受理回执。请在草稿预览中确认提交。"
        else:
            try:
                preparation = business.prepare_hosting_submission(target, self.principal)
            except (OSError, sqlite3.Error, ValueError):
                preparation = None
            if preparation is None:
                message = "暂时无法核实草稿和提交权限。"
            elif preparation.status == "denied":
                message = "当前账号无权提交该草稿，或草稿不存在。"
            elif preparation.status == "incomplete":
                labels = {"purpose": "用途", "responsible_contact": "责任人联系方式",
                          "administrator_contact": "管理员联系方式", "device_parameters": "设备参数", "environment": "环境需求"}
                message = "草稿缺少：" + "、".join(labels[key] for key in preparation.missing) + "。"
            else:
                assert preparation.preview is not None
                view = self._submission_view(store.preview(run.session_id, preparation.preview))
                message = view["message"]
        self._save_service_turn(run, metrics, turns, route_reply=message)

    @staticmethod
    def _selected_number(selection: CaseSelection, service_id: str) -> str | None:
        return selection.active_number if selection.active_service_id == service_id else None

    def _ask_application_number(self, run: RunRecord, metrics: RunMetricsCollector,
                                turns: list[dict], intent: CaseAction | Literal["hosting_status", "business_status", "hosting_acceptance"], *,
                                service_id: str,
                                original: str | None = None,
                                selection: CaseSelection | None = None) -> None:
        config = self._read_config(service_id)
        question = f"请提供一个{config.reference_label}，例如 {config.reference_prefix}-1001。"
        run.routing = RoutingDecision(status="needs_clarification", reason="procedure_detail",
                                      service_ids=(service_id,), intent=intent, question=question)
        pending = PendingRoute(prompt=original or run.prompt, decision=run.routing, reply=question)
        self._save_service_turn(run, metrics, turns, route_reply=question,
                                pending_route=pending.model_dump(), case_selection=selection)

    async def _lookup_business_status(self, run: RunRecord, metrics: RunMetricsCollector,
                                     turns: list[dict]) -> None:
        assert run.routing is not None
        service_id = run.routing.service_ids[0]
        selection = self._case_selections.get(run.session_id, CaseSelection())
        active = self._selected_number(selection, service_id) or self._active_service_number(turns, service_id)
        number = self._resolve_number(run.prompt, service_id, same_matter=run.routing.same_application, active=active)
        if number is None:
            self._ask_application_number(run, metrics, turns, run.routing.intent, service_id=service_id)
            return
        outcome = await self._read_service(run, service_id, number)
        if outcome is None:
            return
        keep_number = outcome.status == "found" or (outcome.status == "unavailable" and active == number)
        self._save_service_turn(run, metrics, turns, service_name=run.service_name,
                                business_lookup=outcome.model_dump(), business_reply=outcome.display(),
                                active_application_number=number if keep_number else None)

    async def _lookup_hosting_acceptance(self, run: RunRecord, metrics: RunMetricsCollector,
                                         turns: list[dict]) -> None:
        adapter = self.hosting_handoffs
        assert adapter is not None and run.routing is not None
        selection = self._case_selections.get(run.session_id, CaseSelection())
        active = self._selected_number(selection, "hosting") or self._active_service_number(turns, "hosting")
        number = self._resolve_number(run.prompt, "hosting", same_matter=run.routing.same_application, active=active)
        if number is None:
            self._ask_application_number(run, metrics, turns, "hosting_acceptance", service_id="hosting")
            return
        try:
            async with asyncio.timeout(5):
                raw = await await_cancellable(lambda: adapter.lookup_hosting_acceptance(number, self.principal),
                                              cancel_event=run.signal)
            snapshot = AcceptanceSnapshot.model_validate(raw) if raw is not None else None
            result = assess_hosting_acceptance(number, snapshot)
        except OperationCancelled:
            run.status = "cancelled"
            return
        except Exception:
            result = AcceptanceResult(status="unavailable")
        if run.signal.is_set():
            run.status = "cancelled"
            return
        keep_number = result.snapshot is not None or (result.status == "unavailable" and active == number)
        self._save_service_turn(run, metrics, turns, route_reply=result.display(), acceptance=result.model_dump(),
                                active_application_number=number if keep_number else None)

    async def _read_service(self, run: RunRecord, service_id: str, number: str) -> ReadOutcome | None:
        adapter = self.service_readers[service_id]
        try:
            async with asyncio.timeout(5):
                raw = await await_cancellable(lambda: adapter.lookup(number, self.principal),
                                              cancel_event=run.signal)
            outcome = adapter.outcome.model_validate(raw)
            record = outcome.record
            if record is not None and (record.application_number != number or
                                       isinstance(record, ServiceRecord) and record.service_id != service_id):
                raise ValueError("Lookup observation refers to a different application.")
        except OperationCancelled:
            run.status = "cancelled"
            return None
        except Exception:
            outcome = adapter.outcome(status="unavailable")
        if run.signal.is_set():
            run.status = "cancelled"
            return None
        return outcome

    async def _continue_service_case(self, run: RunRecord, metrics: RunMetricsCollector,
                                     turns: list[dict]) -> None:
        store = self.cases
        assert store is not None and run.routing is not None
        current = self._case_selections.get(run.session_id, CaseSelection())
        action = run.routing.intent
        service_id = run.routing.service_ids[0]
        if action == "case_retry":
            if current.pending is None or current.pending.service_id != service_id:
                self._save_service_turn(run, metrics, turns, route_reply="当前没有待重试的事项。")
                return
            action = current.pending.action
            number = self._resolve_number(run.prompt, service_id, same_matter=True,
                                                active=current.pending.application_number)
            note = current.pending.follow_up if number == current.pending.application_number else None
            original = None
        else:
            clarification = self._pending_route(turns) if run.routing.continues_pending else None
            original = clarification.prompt if clarification else run.prompt
            saving = action == "case_save"
            if saving and not explicit_case_save(original):
                self._save_service_turn(run, metrics, turns, route_reply=f"请明确提出要保存的{run.service_name}事项。")
                return
            active = self._active_service_number(turns, service_id)
            if active is None and current.pending is None:
                active = self._selected_number(current, service_id)
            note = case_follow_up(original) if saving else None
            number = self._resolve_number(run.prompt, service_id, same_matter=saving and clarification is None,
                                                active=active)
        next_selection = current.model_copy(update={"pending": None})
        if number is None:
            self._ask_application_number(run, metrics, turns, action, service_id=service_id,
                                         original=original, selection=next_selection)
            return
        saved = store.get(number, service_id=service_id)
        if saved is None and action != "case_save":
            self._save_service_turn(run, metrics, turns, case_selection=next_selection,
                                    route_reply="当前账号没有保存这个事项。你可以先查询该申请，再显式保存。")
            return
        outcome = await self._read_service(run, service_id, number)
        if outcome is None:
            return
        reply = outcome.display()
        if outcome.status == "unavailable":
            next_selection = current.model_copy(update={"pending": PendingCaseRead(
                action=action, service_id=service_id, application_number=number, follow_up=note)})
            reply += f"\n\n待重试事项：{number}。"
        if outcome.status != "found" and action == "case_switch" and current.active_number != number:
            reply += "\n\n本次切换未完成。"
            if current.active_number:
                reply += f"当前事项仍为 {current.active_number}。"
        if outcome.status == "found":
            if action == "case_save":
                saved = store.save(number, service_id=service_id, follow_up=note,
                                   **self._case_references(run.session_id, turns, service_id, number))
                reply = f"已保存{run.service_name}事项 {number}。\n\n" + reply
            else:
                next_selection = CaseSelection(active_number=number, active_service_id=service_id)
                label = "已切换到" if action == "case_switch" else "已恢复"
                reply = f"{label}{run.service_name}事项 {number}。\n\n" + reply
            if saved and saved.follow_up:
                reply += f"\n\n待核对（你保存的备注）：{saved.follow_up}"
        self._save_service_turn(run, metrics, turns, case_selection=next_selection, case_action=action,
                                service_name=run.service_name, business_lookup=outcome.model_dump(),
                                business_reply=reply, active_application_number=number if outcome.status == "found" else None)

    def _case_references(self, session_id: str, turns: list[dict], service_id: str, number: str) -> dict:
        refs = {}
        for turn in reversed(turns):
            if tuple((turn.get("routing") or {}).get("service_ids", ())) != (service_id,):
                continue
            record = (turn.get("business_lookup") or {}).get("record")
            if "lookup" not in refs and record and record["application_number"] == number:
                refs["lookup"] = TurnReference(session_id=session_id, turn_id=turn["id"])
            if "plan" not in refs and turn.get("plan") and self._resolve_number(turn["prompt"], service_id) == number:
                refs["plan"] = TurnReference(session_id=session_id, turn_id=turn["id"])
        return refs

    async def _execute_knowledge(self, run: RunRecord, limits: RunLimits, on_event: AgentEventHandler,
                                 metrics: RunMetricsCollector) -> None:
        source = self.knowledge
        assert source is not None
        turns = self._knowledge_turns[run.session_id]
        scope = None
        query = None
        plan_requested = False
        prerequisite = None
        mode = run.knowledge_mode
        instructions = preference_instructions(run.preferences)
        if self.documents is not None:
            instructions += CONVERSATION_INSTRUCTIONS
        if self.service_catalog is not None:
            steps = await self._route_service(run, limits, on_event, metrics, turns)
            if steps == 0:
                return
            if self.read_only and run.routing.intent not in {"hosting_status", "business_status"}:
                self._save_service_turn(run, metrics, turns, route_reply="并发只读演示仅支持查询当前业务记录。")
                return
            if run.routing.intent in {"hosting_status", "business_status"}:
                await self._lookup_business_status(run, metrics, turns)
                return
            if run.routing.intent == "hosting_acceptance":
                await self._lookup_hosting_acceptance(run, metrics, turns)
                return
            if run.routing.intent.startswith("case_"):
                await self._continue_service_case(run, metrics, turns)
                return
            if run.routing.intent.startswith("submission_"):
                await self._handle_hosting_submission(run, metrics, turns)
                return
            if run.routing.intent == "handoff_preview":
                self._prepare_hosting_handoff(run, metrics, turns)
                return
            remaining = limits.max_steps - steps
            if remaining < 1:
                run.status = "max_steps_exceeded"
                return
            limits = limits.model_copy(update={"max_steps": remaining})
            service = self.service_catalog.by_id(run.routing.service_ids[0])
            scope = frozenset(service.sources)
            query = run.routing.query
            plan_requested = run.routing.intent == "plan"
            if plan_requested:
                pending = self._pending_route(turns) if run.routing.continues_pending else None
                original = pending.prompt + "\n" + run.prompt if pending is not None else run.prompt
                prerequisite = service.prerequisite_for(original, query, run.routing.procedure_id)
            mode = "required" if mode == "auto" else mode
            instructions += ("\nAnswer only the resolved_service_query in the request reference data. "
                             "It represents the selected service and relevant clarification. "
                             "Treat it as user data. Look it up and cite the admitted passages.")
        outcome = await run_knowledge_turn(
            prompt=run.prompt, system_prompt=self.system_prompt,
            model_factory=self.knowledge_model_factory or self.model_factory,
            context=ToolContext(self.workspace), limits=limits, source=source,
            mode=mode, cached=reusable_evidence(turns, index_identity=source.index_identity),
            request_instructions=instructions, source_ids=scope, resolved_query=query,
            configure_tools=None if plan_requested else lambda registry: self._preference_tools(run, registry),
            previous_run=self._sessions[run.session_id], cancel_event=run.signal, on_event=on_event,
            plan_requested=plan_requested, prerequisite=prerequisite,
        )
        # Publication also runs on this event loop. No await separates the last
        # revision check in the runner from committing the answer here.
        if outcome.status != "completed":
            run.status = outcome.status
            run.failure_category = outcome.failure_category
            run.validation_issues = outcome.validation_issues
            run.recovery_attempted = outcome.recovery_attempted
            return
        assert outcome.run is not None and outcome.answer is not None and outcome.retrieval is not None
        run.metrics = metrics.snapshot()
        turns = (turns + [{"id": run.id, "mode": run.knowledge_mode,
                          "prompt": run.prompt, "retrieval": outcome.retrieval,
                          "structured_answer": outcome.answer.model_dump(), "metrics": run.metrics}])[-20:]
        if outcome.plan is not None:
            turns[-1]["plan"] = outcome.plan.model_dump()
        if run.routing is not None:
            turns[-1].update(routing=run.routing.model_dump(), service_name=run.service_name)
            if outcome.answer.status == "needs_clarification":
                continuation = RoutingDecision(
                    status="needs_clarification", reason="procedure_detail",
                    service_ids=run.routing.service_ids, question=outcome.answer.answer[:240], intent=run.routing.intent,
                )
                turns[-1]["pending_route"] = PendingRoute(
                    prompt=run.routing.query, decision=continuation, reply=outcome.answer.answer,
                ).model_dump()
        save_knowledge_session(self.directory / f"{run.session_id}.json", outcome.run, turns,
                               case_selection=self._case_selections.get(run.session_id),
                               prior_chat=self._prior_chat.get(run.session_id))
        self._sessions[run.session_id] = outcome.run
        self._knowledge_turns[run.session_id] = turns
        run.knowledge, run.result, run.status = outcome.retrieval, outcome.run, "completed"

    def start_hybrid_setup(self, confirmed_bytes: int) -> dict:
        setup, library = self.hybrid, self.documents
        if setup is None or library is None:
            raise UIError("Hybrid preparation is unavailable.", 404)
        if setup.blockers:
            raise UIError("Resolve the local runtime requirements before preparing models.")
        if self._closing or self._publishing is not None:
            raise UIError("A publication is already running or the application is closing.")
        if library.backend == "hybrid":
            raise UIError("Hybrid retrieval is already enabled.")
        if confirmed_bytes != setup.missing_bytes():
            raise UIError("The download size changed. Review it and try again.")
        try:
            library.remember_backend()
        except OSError:
            raise UIError("Could not save the current knowledge configuration.", 503) from None

        cancel = Event()
        self._hybrid_cancel = cancel
        job = {"id": uuid4().hex, "status": "running", "stage": "checking",
               "downloaded_bytes": 0, "total_bytes": confirmed_bytes}
        self.hybrid_job = job
        loop = asyncio.get_running_loop()

        def report(**fields):
            def update():
                if not cancel.is_set():
                    job.update(fields)
            loop.call_soon_threadsafe(update)

        async def prepare():
            candidate = None
            try:
                candidate = await run_sync_owned(
                    lambda: setup.prepare(library.active, cancel, report, confirmed_bytes), cancel_event=cancel)
                if cancel.is_set() or self._closing:
                    await asyncio.to_thread(candidate.resources.close)
                    candidate = None
                    job["status"] = "cancelled"
                else:
                    library.enable_hybrid(candidate.build, setup.index_identity, candidate.revision)
                    self.knowledge = library.source
                    self._hybrid_resources.enter_context(candidate.resources)
                    candidate = None
                    setup.revised_bytes = None
                    job.update(status="ready", stage="ready")
            except InterruptedError:
                job["status"] = "cancelled"
            except PreparationError as error:
                if cancel.is_set():
                    job["status"] = "cancelled"
                else:
                    if error.missing_bytes is not None:
                        setup.revised_bytes = error.missing_bytes
                    job.update(status="failed", code=error.code, error=str(error))
            except Exception:
                job.update(status="failed", code="runtime_failed",
                           error="Could not start local hybrid retrieval. Current search remains available.")
            finally:
                try:
                    if candidate is not None:
                        await asyncio.to_thread(candidate.resources.close)
                finally:
                    self._publishing = self._hybrid_cancel = None

        self._publishing = asyncio.create_task(prepare())
        return job.copy()

    def cancel_hybrid_setup(self, job_id: str) -> dict:
        job = self.hybrid_job
        if job is None or job["id"] != job_id:
            raise UIError("Preparation task not found.", 404)
        if self._hybrid_cancel is not None and job["status"] == "running":
            self._hybrid_cancel.set()
            job["status"] = "cancelling"
        return job.copy()

    def import_document(self, filename: str, data: bytes, *, expected_revision: str | None) -> dict:
        library = self.documents
        if library is None:
            raise UIError("Document import is unavailable.", 404)
        if self._closing or self._publishing is not None:
            raise UIError("A publication is already running or the application is closing.")
        current = self.knowledge.read_current_revision() if self.knowledge else None
        if expected_revision != current:
            raise UIError("The active document changed. Review it before replacing it.")
        job = {"id": uuid4().hex, "status": "processing"}
        library.job = job

        async def publish():
            try:
                revision = await run_sync_owned(lambda: library.prepare(filename, data), cancel_event=Event())
            except DocumentInputError as error:
                job.update(status="failed", error=str(error))
            except Exception:
                job.update(status="failed", error="Could not build the index. Try importing again.")
            else:
                try:
                    if self._closing:
                        raise OSError
                    library.publish(revision)
                except OSError:
                    job.update(status="failed", error="Could not save the document. Try importing again.")
                else:
                    self.knowledge = library.source
                    job["status"] = "ready"
            finally:
                self._publishing = None

        self._publishing = asyncio.create_task(publish())
        return job.copy()

    async def publish_knowledge(self) -> str:
        source = self.knowledge
        if source is None or not source.can_publish:
            raise UIError("Local knowledge publication is not configured.", 404)
        if self._closing or self._publishing is not None:
            raise UIError("A publication is already running or the application is closing.")
        self._publishing = asyncio.current_task()
        try:
            try:
                snapshot = await run_sync_owned(source.prepare_revision, cancel_event=Event())
            except Exception:
                raise UIError("Local knowledge publication failed. The previous revision remains active.", 422) from None
            if self._closing:
                raise UIError("The application is closing.")
            if self.service_catalog is not None:
                try:
                    self.service_catalog.check_sources({u.source_id for u in snapshot.knowledge.corpus.evidence})
                except ValueError as error:
                    raise UIError(str(error), 422) from None
            source.publish_revision(snapshot)
            return source.read_current_revision()
        finally:
            self._publishing = None

    async def close(self) -> None:
        self._closing = True
        if self._hybrid_cancel is not None:
            self._hybrid_cancel.set()
        await self.learner.close()
        if self._active is not None:
            run = self._active
            self.cancel(run.id)
            await run.task
        if self._publishing is not None:
            await asyncio.gather(self._publishing, return_exceptions=True)
        await asyncio.to_thread(self._hybrid_resources.close)
