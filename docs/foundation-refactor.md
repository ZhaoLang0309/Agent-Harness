# Harness Foundation Consolidation

This increment prepares the existing runtime for application composition. It
does not implement enterprise services or establish production service readiness.
Existing requirements/design drafts remain intact.

## Audit and Changes

| Observed problem | Change | Intended result |
| --- | --- | --- |
| Sync/async loops independently owned nearly identical transition rules. | runtime_controller.RunController owns preparation, response classification, budgets, tool events, recovery decisions, and batch completion. | One source for state transitions; drivers own sync/awaited I/O and async cancellation propagation. |
| Tool declarations were captured once but dispatch continued reading a mutable caller registry. | Each run takes a structural ToolRegistry.snapshot before generating declarations and dispatching. | New registrations affect later runs without changing the capabilities of an active run. |
| Registry selection reconstructed already validated immutable definitions. | Selection shares definitions while keeping its own registration dictionary. | Preserve handler metadata without repeated registration. |
| Async CLI imported private output helpers from the main CLI. | cli_output owns presentation/exit codes, cli_session owns completed-conversation lifecycle. | Both command drivers depend on shared components with no reverse main-CLI dependency. |
| Application imports depended on internal module locations. | The package root exports a bounded supported runtime API, ships py.typed, and exposes python -m agent_harness. | A clear typed application composition entry point without creating clients at import. |
| dotenv was a redundant wrapper around the actually imported dependency. | Depend directly on python-dotenv and remove the wrapper from the lock file. | Clear runtime dependencies without an unnecessary package. |
| New planning documents link to task documents omitted by source packaging. | Include task Markdown alongside docs in the source distribution. | Keep the Chinese outline and its planning links usable in the source archive. |

## Responsibilities and Usage

Applications may import run_agent, run_agent_async, RunLimits, AgentRun,
ToolArguments, ToolContext, ToolDefinition, ToolRegistry, ToolRecoveryPolicy,
ChatModel, AsyncChatModel, AsyncStreamingChatModel, and ModelError from
agent_harness. Existing runtime entry-point modules remain the actual sync/async
drivers. They are not compatibility wrappers around a second implementation.

RunController owns one invocation's state decisions. It is internal orchestration,
not a business workflow engine. It never creates or closes a model client. Stream
assembly and native/worker task cleanup retain their existing owners.

A registry snapshot freezes registration structure and shares immutable tool
definitions and caller-owned handlers. It does not copy mutable handler state,
freeze custom argument-model classes, or promise lock-free concurrent registry
mutation from arbitrary threads. Configure a registry before starting a run;
create later snapshots to expose newly registered capabilities.

ConversationSession retains completed history only. It persists a completed result
before replacing previous history, so a failed save cannot advance the in-memory
conversation. It does not add in-progress persistence, service-case recovery, or
cross-user identity. Those remain application requirements.

## Preserved Behavior and Deliberate Boundary Changes

Preserve default sync execution, optional async/stream behavior, event ordering,
usage and attempt counters, whole-batch budgets, cancellation precedence,
completed-session format, permissions, recovery decisions, and caller-owned client
lifetime. Existing local tools, examples, MCP, and recovery remain useful and are
retained. They are not removed based only on file size or historical origin.

Registration now rejects blank names/descriptions and noncallable handlers at
construction. An active run no longer sees later registrations. These are
intentional boundary improvements verified with focused tests.

Tests targeting moved private CLI helpers now import their actual owner. A
registry declaration fixture observes snapshot creation instead of expecting the
caller registry to generate declarations. No unused compatibility alias is added
solely to satisfy old test patch locations.

## Verification Scope

The pre-refactor baseline has 630 offline tests. Ten new checks cover structural
registry isolation, safe metadata retention, future registration visibility,
invalid registration, package imports, CLI import direction, module help,
completed-history save failure, and observer exception identity. Full regression
and isolated distribution checks are recorded in the task checklist on acceptance.
No real model API, external business service, or remote CI is exercised.

This work does not add enterprise identity, RAG, long-term memory, durable cases,
distributed idempotency, a service deployment, or a capacity claim. The next
application step remains E1 requirements review. See the
[enterprise draft](enterprise-service-assistant.md) and
[Chinese planning outline](roadmap.zh-CN.md).
