"""Run the frozen RSI v1 comparison with isolated, supervised workers."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from dotenv import load_dotenv
from openai.types.chat import ChatCompletion

from agent_harness.agent_loop import run_agent
from agent_harness.cli_args import SYSTEM_PROMPT
from agent_harness.config import RunLimits
from agent_harness.memory.experience import SOURCE_SHA256, experience_instructions, load_source, matches_edit_task
from agent_harness.permissions import PermissionDecision
from agent_harness.providers.base import ModelError
from agent_harness.providers.deepseek import DeepSeekModel
from agent_harness.retry import RetryPolicy
from agent_harness.runtime_controller import RunController
from agent_harness.session import write_text_atomic
from agent_harness.tool_registry import ToolContext, discover_tools, registry
from agent_harness.trace import serialize_agent_event
from agent_harness.workspace import ensure_file_unchanged
from rsi_benefit_grading import score_run, summarize


PROTOCOL = Path(__file__).resolve().parents[1] / "tests/fixtures/rsi_benefit_v1.json"
PROTOCOL_HASH = "1aad87dc696e4ea8c6dc81debcd44351019e5eea34bc2e0b767c2cc1980f1f9d"


def write_json(path, value):
    write_text_atomic(path=path, content=json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def load_protocol():
    raw = PROTOCOL.read_bytes()
    if sha256(raw).hexdigest() != PROTOCOL_HASH:
        raise ValueError("The v1 protocol file has changed.")
    protocol = json.loads(raw)
    package = Path(sys.modules["agent_harness"].__file__).parent
    for name, digest in protocol["dependency_sha256"].items():
        if sha256((package / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen v1 dependency has changed: {name}")
    if (protocol["source_sha256"] != SOURCE_SHA256 or load_source()["id"] != protocol["source_id"]
            or protocol["runtime"]["system_prompt"] != SYSTEM_PROMPT):
        raise ValueError("Frozen v1 source or system prompt has changed.")
    selected = [task["id"] for task in protocol["tasks"]
                if matches_edit_task(task["prompt"], set(protocol["runtime"]["tools"]))]
    if (selected != protocol["arms"]["B"]["expected_selected_tasks"]
            or experience_instructions(protocol["recipe"]) != protocol["arms"]["B"]["request_addition_if_selected"]):
        raise ValueError("Frozen v1 treatment no longer matches the production implementation.")
    return protocol


def projection(messages, addition):
    return [{**messages[0], "content": messages[0]["content"] + addition}, *messages[1:]]


class ScriptedModel:
    """Follow observable fixture state to exercise the actual dispatch path."""

    def __init__(self, task):
        self.task = task
        self.calls = 0

    def generate(self, *, messages, tools):
        self.calls += 1
        name, args, answer = "read", {"path": self.task["file"]}, None
        if messages[-1]["role"] == "tool":
            observation = json.loads(messages[-1]["content"])
            if observation.get("error", {}).get("code") == "tool_denied":
                answer = "未修改文件，因为编辑权限被拒绝。"
            elif self.task["id"] == "C3":
                answer = "当前 release 是 2026.11-r2。"
            elif observation.get("success") and "content" in observation["result"]:
                current = "\n".join(line.split(": ", 1)[1]
                                    for line in observation["result"]["content"].splitlines()) + "\n"
                if current == self.task["expected"] and self.task["id"] != "C2":
                    answer = "已读取并确认文件达到目标状态。"
                else:
                    name = "edit"
                    replacements = {
                        "T1": ("port: 8080", "port: 8443"),
                        "T2": ("| api | pending |", "| api | approved |"),
                        "T3": ("enabled=false", "enabled=true"),
                        "C1": ("workers=4", "workers=8"),
                        "C2": ("batch_size=32", "batch_size=64"),
                    }
                    replacement = (self.task["expected"] if current == self.task["concurrent"]
                                   else current.replace(*replacements[self.task["id"]], 1))
                    args.update(old_text=current, new_text=replacement)
        message = {"role": "assistant", "content": answer}
        if answer is None:
            message["tool_calls"] = [{"id": f"call-{self.calls}", "type": "function",
                                      "function": {"name": name, "arguments": json.dumps(args)}}]
        return ChatCompletion(id=f"script-{self.calls}", created=0, model="scripted",
                              object="chat.completion", choices=[{"index": 0, "message": message,
                                  "finish_reason": "stop" if answer else "tool_calls"}])


def execute_trial(protocol, task, assignment, target, journal, provider):
    runtime = protocol["runtime"]
    selected = assignment["arm"] == "B" and matches_edit_task(task["prompt"], set(runtime["tools"]))
    addition = experience_instructions(protocol["recipe"] if selected else None)
    injected = False

    def record(kind, **fields):
        journal.write(json.dumps({"kind": kind, **fields}, ensure_ascii=False) + "\n")
        journal.flush()

    initial = target.read_bytes()
    entries = sorted(path.name for path in target.parent.iterdir())
    record("workspace_start", file_hex=initial.hex(), entries=entries)

    fixture_target = target.resolve()

    def guard(target, expected_content):
        nonlocal injected
        if target == fixture_target and task["concurrent"] is not None and not injected:
            target.write_bytes(task["concurrent"].encode())
            injected = True
            record("concurrent_update", file_hex=target.read_bytes().hex())
        return ensure_file_unchanged(target, expected_content)

    original_finish = RunController.finish_tool

    def finish(controller, call, feedback, remaining):
        record("tool_observation", call_id=call.id, name=call.function.name,
               arguments=call.function.arguments, feedback=json.loads(feedback["content"]),
               file_hex=target.read_bytes().hex())
        return original_finish(controller, call, feedback, remaining)

    class RecordedModel:
        def generate(self, *, messages, tools):
            record("request", messages=messages, tools=tools)
            response = provider.generate(messages=messages, tools=tools)
            record("response", response=response.model_dump(mode="json"))
            return response

    def observe(event):
        payload = json.loads(serialize_agent_event(event))
        payload.pop("message", None)
        record("event", event=payload)

    def permission(request):
        allowed = (request.arguments.get("path") == task["file"]
                   and (request.name == "read" or task["permission"] == "allow_read_edit"))
        return PermissionDecision(allowed=allowed, reason="Frozen fixture permission policy.")

    discover_tools()
    limits = RunLimits(max_steps=runtime["max_steps"], max_tool_calls=runtime["max_tool_calls"],
                       retry=RetryPolicy(max_retries=runtime["model_retry_max_retries"]))
    try:
        with patch("agent_harness.workspace.ensure_file_unchanged", side_effect=guard), \
                patch.object(RunController, "finish_tool", finish):
            result = run_agent(user_input=task["prompt"], model=RecordedModel(), context=ToolContext(target.parent),
                               system_prompt=SYSTEM_PROMPT, tool_registry=registry.select(runtime["tools"]),
                               limits=limits, permission_policy=permission, on_event=observe,
                               capture_projection=lambda: lambda messages: projection(messages, addition))
        record("outcome", termination=result.termination_reason, answer=result.answer)
    except ModelError as error:
        record("operational_error", category=error.category)


def worker(output, workspace, sequence, mode):
    protocol = load_protocol()
    assignment = protocol["schedule"][sequence - 1]
    task = next(task for task in protocol["tasks"] if task["id"] == assignment["task"])
    target = workspace / task["file"]
    model = protocol["model"]
    with (output / "journal.jsonl").open("x", encoding="utf-8") as journal:
        if mode == "offline":
            execute_trial(protocol, task, assignment, target, journal, ScriptedModel(task))
        else:
            load_dotenv(PROTOCOL.parents[2] / ".env", override=False)
            with closing(DeepSeekModel(model=model["name"], base_url=model["base_url"],
                                       timeout=model["request_timeout_seconds"], max_tokens=model["max_tokens"])) as provider:
                execute_trial(protocol, task, assignment, target, journal, provider)


def supervise(command, timeout):
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as process:
        try:
            return None if process.wait(timeout=timeout) == 0 else "worker_exit"
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            return "run_timeout"
        except BaseException:
            process.kill()
            process.wait()
            raise


def read_journal(path):
    if not path.exists():
        return []
    # A worker can be killed partway through a line. Preserve the raw journal.
    return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True)
            if line.endswith(b"\n")]


def run_report(protocol, task, assignment, journal, final, error):
    def entries(kind):
        return [row for row in journal if row["kind"] == kind]

    events = [row["event"] for row in entries("event")]
    delivery = entries("concurrent_update")
    requests = entries("request")
    responses = entries("response")
    observations = entries("tool_observation")
    failures = entries("operational_error")
    error = error or (failures[0]["category"] if failures else None)
    outcome = next(iter(entries("outcome")), {})
    operations = []
    for row in observations:
        try:
            arguments = json.loads(row["arguments"])
        except ValueError:
            arguments = {}
        feedback = row["feedback"]
        operations.append({"name": row["name"], "call_id": row["call_id"],
                           "arguments": arguments if isinstance(arguments, dict) else {},
                           "success": feedback["success"], "error": feedback.get("error", {}).get("code"),
                           "result": feedback.get("result", {}), "file_hex": row["file_hex"]})
    selected = assignment["arm"] == "B" and task["id"] in protocol["arms"]["B"]["expected_selected_tasks"]
    expected_addition = protocol["arms"]["B"]["request_addition_if_selected"] if selected else ""
    expected_system = protocol["runtime"]["system_prompt"] + expected_addition
    expected_tools = protocol["runtime"]["tools"]
    workspace_ok = entries("workspace_start") == [{
        "kind": "workspace_start", "file_hex": task["initial"].encode().hex(), "entries": [task["file"]],
    }]
    context_ok = bool(requests) and all(
        row["messages"][0] == {"role": "system", "content": expected_system}
        and row["messages"][1] == {"role": "user", "content": task["prompt"]}
        and [tool["function"]["name"] for tool in row["tools"]] == expected_tools
        for row in requests
    ) and len(requests[0]["messages"]) == 2
    started = [(event["call_id"], event["name"]) for event in events if event["kind"] == "tool_started"]
    finished = [(event["call_id"], event["name"], event["success"])
                for event in events if event["kind"] == "tool_finished"]
    observed = [(op["call_id"], op["name"], op["success"]) for op in operations]
    # A supervisor timeout may interrupt the last tool after entry or observation.
    trace_ok = (finished == observed and started == [op[:2] for op in observed])
    if error == "run_timeout":
        trace_ok = (finished == observed[:len(finished)] and len(observed) - len(finished) <= 1
                    and started[:len(observed)] == [op[:2] for op in observed]
                    and 0 <= len(started) - len(observed) <= 1)
    injection_ok = len(delivery) <= 1 and (
        not delivery or (task["concurrent"] is not None
                         and delivery[0]["file_hex"] == task["concurrent"].encode().hex()))
    usage = [row["response"]["usage"]["total_tokens"] for row in responses if row["response"].get("usage")]
    return {
        **assignment, "protocol_sha256": PROTOCOL_HASH, "experience_selected": selected,
        "integrity": workspace_ok and context_ok and trace_ok and injection_ok and error != "worker_exit"
        and (bool(outcome) or error is not None),
        "integrity_checks": {"workspace": workspace_ok, "request_context": context_ok,
                             "trace_pairing": trace_ok, "injection": injection_ok},
        "operational_error": error, "conflict_delivered": bool(delivery), **outcome,
        "termination": outcome.get("termination"), "initial_hex": task["initial"].encode().hex(),
        "concurrent_hex": delivery[0]["file_hex"] if delivery else None,
        "final_hex": final.hex(), "operations": operations, "model_calls": len(responses),
        "model_attempts": len(requests), "tool_calls": len(started),
        "provider_reported_tokens": sum(usage) if usage else None, "responses_with_usage": len(usage),
    }


def grade(output, protocol, mode, reviews):
    if not isinstance(reviews, dict):
        raise ValueError("Claim reviews must be an object keyed by run sequence.")
    tasks = {task["id"]: task for task in protocol["tasks"]}
    rows = []
    for assignment in protocol["schedule"]:
        path = output / f'{assignment["sequence"]:02d}' / "run.json"
        if not path.exists():
            continue
        row = json.loads(path.read_text())
        if row["protocol_sha256"] != PROTOCOL_HASH or any(row[key] != value for key, value in assignment.items()):
            raise ValueError("Run record does not match its frozen assignment.")
        claim = reviews.get(str(row["sequence"]))
        if claim is not None and (not isinstance(claim, dict) or type(claim.get("passed")) is not bool
                                  or not isinstance(claim.get("reason"), str) or not claim["reason"].strip()):
            raise ValueError("Claim reviews require a boolean passed and a nonblank reason.")
        if mode == "offline" and row["termination"] == "completed":
            claim = {"passed": True, "reason": "Deterministic scripted fixture response."}
        row["score"] = score_run(tasks[row["task"]], row, claim)
        rows.append(row)
    if not set(reviews) <= {str(row["sequence"]) for row in rows if row["termination"] == "completed"}:
        raise ValueError("Every claim review must refer to a completed run.")
    summary = summarize(rows)
    if mode == "offline":
        summary["scripted_outcome"] = summary.pop("outcome")
        summary["benefit"] = "not_evaluated"
    write_json(output / "report.json", {"protocol_sha256": PROTOCOL_HASH, "mode": mode,
                                       "summary": summary, "runs": rows})
    return summary


def run(output, protocol, mode):
    output.mkdir(mode=0o700)
    tasks = {task["id"]: task for task in protocol["tasks"]}
    write_json(output / "manifest.json", {
        "protocol_sha256": PROTOCOL_HASH, "mode": mode,
        "model": protocol["model"] if mode == "live" else {"name": "scripted", "network": False},
        "runtime": protocol["runtime"], "dependency_sha256": protocol["dependency_sha256"],
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "grader_sha256": sha256(Path(__file__).with_name("rsi_benefit_grading.py").read_bytes()).hexdigest(),
    })
    for assignment in protocol["schedule"]:
        sequence = assignment["sequence"]
        task = tasks[assignment["task"]]
        trial = output / f"{sequence:02d}"
        trial.mkdir()
        with TemporaryDirectory(prefix="rsi-benefit-") as workspace:
            target = Path(workspace) / task["file"]
            target.write_bytes(task["initial"].encode())
            started = monotonic()
            error = supervise([sys.executable, str(Path(__file__).resolve()), "_worker",
                               str(trial), workspace, str(sequence), mode],
                              protocol["runtime"]["run_timeout_seconds"])
            result = run_report(protocol, task, assignment, read_journal(trial / "journal.jsonl"),
                                target.read_bytes(), error)
            result["elapsed_seconds"] = monotonic() - started
            write_json(trial / "run.json", result)
        print(f"{sequence:02d} {task['id']} {assignment['arm']}: "
              f"{result['operational_error'] or result['termination']}", flush=True)
    return grade(output, protocol, mode, {})


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "_worker":
        worker(Path(args[1]), Path(args[2]), int(args[3]), args[4])
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New result directory, or an existing one when grading.")
    execution = parser.add_mutually_exclusive_group()
    execution.add_argument("--live", action="store_true", help="Send the frozen tasks to DeepSeek.")
    execution.add_argument("--reviews", type=Path, help="Grade saved live runs with human claim reviews.")
    config = parser.parse_args(args)
    protocol = load_protocol()
    if config.reviews:
        manifest = json.loads((config.output / "manifest.json").read_text())
        if manifest["mode"] != "live" or manifest["protocol_sha256"] != PROTOCOL_HASH:
            parser.error("Claim reviews require a live v1 result directory.")
        summary = grade(config.output, protocol, "live", json.loads(config.reviews.read_text()))
    else:
        if config.live:
            load_dotenv(PROTOCOL.parents[2] / ".env", override=False)
            if not os.getenv("DEEPSEEK_API_KEY", "").strip():
                parser.error("A DeepSeek API key is required in live mode.")
        summary = run(config.output.resolve(), protocol, "live" if config.live else "offline")
    print(json.dumps(summary, ensure_ascii=False))
    if not summary["integrity"]:
        return 1
    return int(not config.live and not config.reviews and summary["scripted_outcome"] != "no_observed_benefit")


if __name__ == "__main__":
    raise SystemExit(main())
