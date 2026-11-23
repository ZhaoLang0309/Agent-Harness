"""Bounded per-turn diagnostics for the knowledge UI."""

from time import perf_counter

from agent_harness.event import AgentEvent
from agent_harness.usage import RunUsage
from agent_harness.validation import FrozenModel, NonnegativeFiniteSeconds, NonnegativeInteger


class RunMetrics(FrozenModel):
    model_calls: NonnegativeInteger
    tool_calls: NonnegativeInteger
    usage: RunUsage | None = None
    model_attempts: NonnegativeInteger | None = None
    model_seconds: NonnegativeFiniteSeconds | None = None
    tool_seconds: NonnegativeFiniteSeconds | None = None


class RunMetricsCollector:
    def __init__(self) -> None:
        self.model_attempts = self.model_calls = self.tool_calls = 0
        self.model_seconds = self.tool_seconds = 0.0
        self._tool_started: dict[tuple[str, int, str], float] = {}
        self._usage = RunUsage().model_dump()

    def observe(self, event: AgentEvent) -> None:
        if event.kind == "model_request":
            self.model_attempts += 1
        elif event.kind == "model_failed":
            self.model_seconds += event.elapsed_seconds
        elif event.kind == "model_response":
            self.model_calls += 1
            self.model_seconds += event.elapsed_seconds
            if event.total_tokens is None:
                self._usage["missing_calls"] += 1
            else:
                self._usage["reported_calls"] += 1
                self._usage["prompt_tokens"] += event.prompt_tokens or 0
                self._usage["completion_tokens"] += event.completion_tokens or 0
                self._usage["total_tokens"] += event.total_tokens
        elif event.kind == "tool_started":
            self.tool_calls += 1
            self._tool_started[event.run_id, event.step, event.call_id] = perf_counter()
        elif event.kind == "tool_finished":
            started = self._tool_started.pop((event.run_id, event.step, event.call_id), None)
            if started is not None:
                self.tool_seconds += perf_counter() - started

    def snapshot(self) -> dict:
        return RunMetrics(
            model_calls=self.model_calls, tool_calls=self.tool_calls, usage=RunUsage(**self._usage),
            model_attempts=self.model_attempts, model_seconds=self.model_seconds,
            tool_seconds=self.tool_seconds,
        ).model_dump()
