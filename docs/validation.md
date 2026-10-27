# Shared Types and Validation

Use this reference when adding a model or boundary check. Generic constraints belong in `agent_harness.validation`; JSON shapes belong in `agent_harness.schema`. Domain contracts remain beside their owning behavior.

## Field Constraints

Import these names from `agent_harness.validation` and use them directly in model annotations.

| Name | Accepted values | Typical use |
| --- | --- | --- |
| `PositiveInteger` | Integer greater than zero; no booleans or coercion | Execution budgets and positive limits |
| `NonnegativeInteger` | Integer greater than or equal to zero; no booleans or coercion | Usage, estimated tokens, and counters |
| `NonnegativeFiniteSeconds` | Finite nonnegative numeric duration; integers become floats, booleans and strings fail | Retry delays |
| `NonemptyString` | Strict string with at least one character; whitespace is allowed | Exact text to replace |
| `NonblankString` | Strict string containing a non-whitespace character | Names, identifiers, and descriptions |

Neither string constraint strips or changes accepted content. For example, an exact edit may replace whitespace, while a permission reason must contain visible content. An empty replacement is still an ordinary `str` field, not a nonempty string.

Add domain-specific bounds with `Field` in the domain model. The retry count's upper bound, Bash timeout range, read-page size, session version, and relationships between fields stay local. A bound used by one feature does not need a new global alias.

`NonnegativeInteger` remains importable from `usage.py` and `NonnegativeFiniteSeconds` from `retry.py` because those modules consume the shared aliases. New code should import both directly from `validation.py`; do not define copies or introduce dependencies on usage/retry just to obtain a primitive constraint.

## Model Policies

| Base class | Strict fields | Extra fields | Validates defaults | Field reassignment |
| --- | --- | --- | --- | --- |
| `StrictModel` from `validation.py` | Yes | Forbidden | No | Allowed |
| `FrozenModel` from `validation.py` | Yes | Forbidden | Yes | Forbidden |
| `ToolArguments` from `tool_registry.py` | Yes | Forbidden | Yes | Allowed |

Use `FrozenModel` for immutable decisions, configuration, and measurement snapshots such as `ContextEstimate`. Its configuration already supplies strict validation, forbidden extras, validated defaults, and frozen fields; subclasses do not need to repeat that `ConfigDict`.

Use `ToolArguments` for registered tool input, since registration intentionally requires that domain-specific base. It extends `StrictModel` and enables default validation without freezing the result.

Stored session envelopes use `StrictModel`. Provider message models override only `extra="allow"` to preserve optional provider fields; their known fields remain strict. `StrictModel` retains the session models' existing default-validation behavior.

Frozen fields do not freeze nested lists or dictionaries. Copy mutable data explicitly when crossing policy or estimator boundaries. These models do not enable assignment validation on mutable subclasses.

## Raw Boundary Helpers

Use these functions from `validation.py` for raw values outside a model. Their adapters are cached centrally.

| Function | Result | Failure |
| --- | --- | --- |
| `require_positive_integer(value, name=...)` | Positive `int` | Named `ValueError` |
| `require_nonnegative_integer(value, name=...)` | Nonnegative `int` | Named `ValueError` |
| `require_nonblank_string(value, name=...)` | Original string | Named `ValueError` |
| `validate_nonnegative_finite_seconds(value)` | Validated `float` | Pydantic `ValidationError` |
| `parse_json_object(value)` | Decoded `JSONObject` | JSON parsing or Pydantic validation error |

The JSON parser requires a string containing an object and preserves nested scalar types. It does not coerce a list, scalar, or object already decoded by the caller into a JSON object. CLI string-to-number parsing remains in `cli_args.py`; the resulting value then goes through the shared constraint.

## Shapes and Domain Contracts

Import `JSONValue`, `JSONObject`, `ToolOutput`, `ToolResult`, and `TerminationReason` from `schema.py`. `JSONObject` names a string-keyed JSON dictionary; `ToolOutput` gives that shape its handler-result meaning. `TypedDict`, type aliases, and ordinary dataclass annotations describe types but do not perform runtime validation by themselves.

Keep event unions in `event.py`, permission callbacks in `permissions.py`, model interfaces/error categories in `providers/base.py`, and CLI approval modes in `cli_permission.py`. `ContextEstimator` and `ContextEstimate` belong in `context.py`; `CompactionPolicy(FrozenModel)` and `CompactionResult` belong in `compaction.py`. Compaction retention reuses NonnegativeInteger, while RunLimits owns the cross-field requirement for an input budget when compaction is enabled. Avoid a global module that imports and reexports all domain types.

AsyncChatModel lives beside ChatModel in providers/base.py, and both adapters import public classify_api_error from providers/errors.py. Async execution reuses the existing RunLimits, ToolContext, registry, argument models, permission decisions, events, and AgentRun rather than defining parallel data models. OperationCancelled in async_support.py is an internal cooperative-control exception; it is distinct from provider errors and external asyncio.CancelledError.

AsyncStreamingChatModel extends the async protocol with a context-managed chunk stream. stream_types.py owns provisional ModelTextDelta callbacks and internal StreamAttemptError/StreamObserverError wrappers. StreamAccumulator reuses nonblank/nonnegative boundary helpers for metadata, indices, IDs, and usage counts, converting malformed stream data to a safe ModelError. Raw argument strings are concatenated, then validated only by existing dispatch after response completion. Provider-supplied malformed SDK objects never authorize tools; presentation callback errors remain outside model-failure conversion.

`history_validation.py` owns the shared protocol state machine. `validate_history_protocol()` consumes typed SessionMessage values in completed or request mode; `validate_request_history()` strictly adapts raw message dictionaries before checking the request boundary. Session storage imports the public validator and keeps envelope/file handling local. Tests likewise import the public validator; private implementation names are not retained solely for older tests.

Checks that encode domain contracts remain explicit. For example, a policy must actually return a `PermissionDecision` instance; parsing a returned dictionary would weaken that callback contract. Tool registration still checks for a `ToolArguments` subclass, session code still checks message ordering and paired IDs, and workspace code still checks path containment. Those checks cannot be replaced by a primitive field alias.

## Verification

At the shared-validation checkpoint, 383 offline tests passed, including 12 focused checks for reusable constraints, model policies, alias identity, default validation, provider extras, and nested snapshots. Tool declarations and public model defaults/output snapshots matched their pre-cleanup baseline; unfinished P7a files were left unchanged at that checkpoint. Context management and async/streaming execution reuse these definitions; the full 590-test suite passes with none skipped on 2026-10-27, including when run from the source distribution against an independently installed wheel. Existing session, CLI, tool-error, permission, retry, and output-capture checks remain passing. No provider API requests were made.
