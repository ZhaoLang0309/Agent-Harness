import json
import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock

from openai.types.chat import ChatCompletion
from pydantic import Field, ValidationError

from agent_harness.agent_loop import run_agent
from agent_harness.config import RunLimits
from agent_harness.dispatch import execute_tool_call
from agent_harness.permissions import PermissionDecision, ToolPermissionRequest
from agent_harness.providers.base import ModelError
from agent_harness.retry import RetryPolicy
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry


class ActionArguments(ToolArguments):
    count: int = 1
    options: dict[str, list[str]] = Field(default_factory=lambda: {"tags": ["original"]})


def allow():
    return PermissionDecision(allowed=True, reason="Allowed by test policy.")


def deny():
    return PermissionDecision(allowed=False, reason="Writes require explicit approval.")


class PermissionContractTests(unittest.TestCase):
    def test_decision_rejects_coercion_missing_reason_and_extra_fields(self):
        for value in [1, 0, "true", None]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                PermissionDecision(allowed=value, reason="Policy decision.")
        for reason in ["", "  ", None, 1]:
            with self.subTest(reason=reason), self.assertRaises(ValidationError):
                PermissionDecision(allowed=False, reason=reason)
        for fields in [{"allowed": True}, {"allowed": True, "reason": "Allowed", "extra": 1}]:
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                PermissionDecision(**fields)

    def test_decision_is_immutable(self):
        decision = deny()
        with self.assertRaises(ValidationError):
            decision.allowed = True

    def test_request_fields_are_frozen(self):
        request = ToolPermissionRequest("call", "record", {}, Path("/tmp"))
        self.assertIsNone(request.cancel_event)
        with self.assertRaises(FrozenInstanceError):
            request.name = "other"


class DispatchPermissionTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.cancel = Event()
        self.context = ToolContext(self.workspace, cancel_event=self.cancel)
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"recorded": True})
        self.registry.register(name="record", description="Record one action.",
                               arguments_model=ActionArguments)(self.handler)

    def execute(self, policy=None, *, name="record", arguments="{}", call_id="call_record"):
        return execute_tool_call(
            call_id=call_id, name=name, arguments_json=arguments,
            context=self.context, tool_registry=self.registry, permission_policy=policy,
        )

    def test_absent_policy_preserves_execution(self):
        message = self.execute()
        self.assertEqual(json.loads(message["content"]), {"success": True, "result": {"recorded": True}})
        self.handler.assert_called_once()

    def test_allowed_policy_receives_validated_defaults_and_context(self):
        policy = Mock(return_value=allow())
        message = self.execute(policy)
        policy.assert_called_once()
        request = policy.call_args.args[0]
        self.assertIsInstance(request, ToolPermissionRequest)
        self.assertEqual((request.call_id, request.name, request.workspace),
                         ("call_record", "record", self.workspace))
        self.assertEqual(request.arguments, {"count": 1, "options": {"tags": ["original"]}})
        self.assertIs(request.cancel_event, self.cancel)
        self.assertEqual(message["tool_call_id"], request.call_id)
        self.handler.assert_called_once()
        context, arguments = self.handler.call_args.args
        self.assertIs(context, self.context)
        self.assertIsInstance(arguments, ActionArguments)

    def test_denial_preserves_policy_reason_and_prevents_side_effect(self):
        target = self.workspace / "side-effect.txt"
        def handler(context, arguments):
            target.write_text("executed", encoding="utf-8")
            return {}
        self.handler.side_effect = handler
        policy = Mock(return_value=deny())
        message = self.execute(policy)
        self.handler.assert_not_called()
        self.assertFalse(target.exists())
        self.assertEqual(message["tool_call_id"], "call_record")
        self.assertEqual(json.loads(message["content"]), {"success": False, "error": {
            "code": "tool_denied", "message": "Writes require explicit approval.",
        }})

    def test_policy_mutation_does_not_change_handler_arguments_or_input(self):
        original = {"count": 2, "options": {"tags": ["input"]}}
        snapshot = deepcopy(original)
        def policy(request):
            request.arguments["count"] = 99
            request.arguments["options"]["tags"].append("changed")
            return allow()
        self.execute(policy, arguments=json.dumps(original))
        self.assertEqual(self.handler.call_args.args[1].model_dump(), snapshot)
        self.assertEqual(original, snapshot)

    def test_invalid_calls_never_reach_policy(self):
        policy = Mock(return_value=allow())
        for name, arguments, code in [
            ("missing", "{}", "unknown_tool"), (" ", "{}", "unknown_tool"),
            ("record", "{", "invalid_arguments"), ("record", "[]", "invalid_arguments"),
            ("record", '{"count":"1"}', "invalid_arguments"),
            ("record", '{"extra":1}', "invalid_arguments"),
        ]:
            with self.subTest(name=name, arguments=arguments):
                message = self.execute(policy, name=name, arguments=arguments)
                self.assertEqual(json.loads(message["content"])["error"]["code"], code)
        with self.assertRaises(ValueError):
            self.execute(policy, call_id=" ")
        policy.assert_not_called()
        self.handler.assert_not_called()

    def test_falsey_callable_is_not_treated_as_missing(self):
        class FalseyPolicy:
            def __init__(self):
                self.calls = 0
            def __bool__(self):
                return False
            def __call__(self, request):
                self.calls += 1
                return deny()
        policy = FalseyPolicy()
        message = self.execute(policy)
        self.assertEqual(policy.calls, 1)
        self.assertEqual(json.loads(message["content"])["error"]["code"], "tool_denied")
        self.handler.assert_not_called()

    def test_invalid_policy_return_is_a_programming_error(self):
        for value in [None, True, {"allowed": True, "reason": "Allowed"}]:
            with self.subTest(value=value), self.assertRaisesRegex(
                TypeError, "Permission policy must return PermissionDecision.",
            ):
                self.execute(Mock(return_value=value))
        self.handler.assert_not_called()

    def test_policy_exceptions_propagate_instead_of_becoming_tool_errors(self):
        for source in [ValueError("Policy bug"), PermissionError("Policy access failed"),
                       OSError("Policy storage failed"), RuntimeError("Policy bug"), KeyboardInterrupt()]:
            with self.subTest(source=source):
                with self.assertRaises(type(source)) as caught:
                    self.execute(Mock(side_effect=source))
                self.assertIs(caught.exception, source)
        self.handler.assert_not_called()

    def test_preexisting_cancellation_skips_policy_and_handler(self):
        self.cancel.set()
        policy = Mock(return_value=allow())
        message = self.execute(policy)
        self.assertEqual(json.loads(message["content"])["error"], {
            "code": "cancelled", "message": "Agent run cancelled before this tool call.",
        })
        policy.assert_not_called()
        self.handler.assert_not_called()

    def test_cancellation_during_policy_precedes_allow_or_deny(self):
        for decision in [allow(), deny()]:
            with self.subTest(allowed=decision.allowed):
                self.cancel.clear()
                def policy(request):
                    request.cancel_event.set()
                    return decision
                message = self.execute(policy)
                self.assertEqual(json.loads(message["content"])["error"]["code"], "cancelled")
        self.handler.assert_not_called()

    def test_invalid_return_is_not_hidden_by_cancellation(self):
        def policy(request):
            request.cancel_event.set()
            return None
        with self.assertRaises(TypeError):
            self.execute(policy)
        self.handler.assert_not_called()

    def test_allowed_handler_os_permission_error_retains_existing_code(self):
        self.handler.side_effect = PermissionError("Filesystem access denied")
        message = self.execute(Mock(return_value=allow()))
        self.assertEqual(json.loads(message["content"])["error"], {
            "code": "permission_denied", "message": "Filesystem access denied",
        })
        self.handler.assert_called_once()


def response(*names):
    message = {"role": "assistant", "content": "Done"}
    if names:
        message = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{index}", "type": "function", "function": {"name": name, "arguments": "{}"}}
            for index, name in enumerate(names)
        ]}
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake",
        choices=[{"index": 0, "finish_reason": "tool_calls" if names else "stop", "message": message}],
    )


class RuntimePermissionTests(unittest.TestCase):
    def setUp(self):
        self.context = ToolContext(Path(self.enterContext(TemporaryDirectory())))
        self.cancel = Event()
        self.events = []
        self.model = Mock()
        self.registry = ToolRegistry()
        self.read = Mock(return_value={"read": True})
        self.write = Mock(return_value={"written": True})
        for name, handler in [("read", self.read), ("write", self.write)]:
            self.registry.register(name=name, description=name, arguments_model=ActionArguments)(handler)

    def execute(self, policy, *, limits=None, observer=None, previous=None):
        return run_agent(
            user_input="Observe.", model=self.model, context=self.context, system_prompt="Use tools.",
            tool_registry=self.registry, limits=limits or RunLimits(), permission_policy=policy,
            on_event=self.events.append if observer is None else observer,
            cancel_event=self.cancel, previous_run=previous,
        )

    def test_mixed_policy_records_denial_then_continues_to_completion(self):
        requests = []
        outputs = iter([response("write", "read"), response()])
        def generate(messages, **kwargs):
            requests.append(deepcopy(messages))
            return next(outputs)
        self.model.generate.side_effect = generate
        policy = Mock(side_effect=lambda request: allow() if request.name == "read" else deny())
        run = self.execute(policy)
        self.assertEqual((run.termination_reason, run.model_calls, run.tool_calls), ("completed", 2, 2))
        self.assertEqual(policy.call_count, 2)
        self.write.assert_not_called()
        self.read.assert_called_once()
        feedback = [message for message in requests[1] if message["role"] == "tool"]
        self.assertEqual([message["tool_call_id"] for message in feedback], ["call_0", "call_1"])
        self.assertEqual(json.loads(feedback[0]["content"])["error"]["code"], "tool_denied")
        self.assertTrue(json.loads(feedback[1]["content"])["success"])
        self.assertEqual([event.success for event in self.events if event.kind == "tool_finished"], [False, True])

    def test_oversized_batch_never_reaches_policy_or_handlers(self):
        self.model.generate.return_value = response("read", "write")
        policy = Mock(return_value=allow())
        run = self.execute(policy, limits=RunLimits(max_tool_calls=1))
        self.assertEqual((run.termination_reason, run.tool_calls), ("tool_budget_exceeded", 0))
        policy.assert_not_called()
        self.read.assert_not_called()
        self.write.assert_not_called()
        self.assertFalse(any(event.kind == "tool_started" for event in self.events))

    def test_denied_attempt_consumes_budget(self):
        self.model.generate.side_effect = [response("write"), response("write")]
        policy = Mock(return_value=deny())
        run = self.execute(policy, limits=RunLimits(max_tool_calls=1))
        self.assertEqual((run.termination_reason, run.tool_calls, run.model_calls), ("tool_budget_exceeded", 1, 2))
        policy.assert_called_once()
        self.write.assert_not_called()

    def test_policy_cancellation_preserves_pairing_and_caller_context(self):
        self.model.generate.return_value = response("read", "write")
        def policy(request):
            self.assertIs(request.cancel_event, self.cancel)
            request.cancel_event.set()
            return allow()
        run = self.execute(policy)
        self.assertEqual((run.termination_reason, run.tool_calls), ("cancelled", 1))
        feedback = [message for message in run.messages if message["role"] == "tool"]
        self.assertEqual([message["tool_call_id"] for message in feedback], ["call_0", "call_1"])
        self.assertTrue(all(json.loads(message["content"])["error"]["code"] == "cancelled" for message in feedback))
        self.assertIsNone(self.context.cancel_event)
        self.read.assert_not_called()
        self.write.assert_not_called()

    def test_started_callback_cancellation_skips_policy_and_handler(self):
        self.model.generate.return_value = response("read")
        policy = Mock(return_value=allow())
        def observe(event):
            self.events.append(event)
            if event.kind == "tool_started":
                self.cancel.set()
        run = self.execute(policy, observer=observe)
        self.assertEqual((run.termination_reason, run.tool_calls), ("cancelled", 1))
        policy.assert_not_called()
        self.read.assert_not_called()

    def test_policy_error_preserves_previous_history_without_fabricated_finish(self):
        self.model.generate.return_value = response()
        previous = self.execute(None)
        snapshot = deepcopy(previous)
        self.events.clear()
        self.model.generate.return_value = response("write")
        source = ValueError("Policy bug")
        with self.assertRaises(ValueError) as caught:
            self.execute(Mock(side_effect=source), previous=previous)
        self.assertIs(caught.exception, source)
        self.assertEqual(previous, snapshot)
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_response", "tool_started"])
        self.write.assert_not_called()

    def test_different_run_policies_do_not_mutate_registry(self):
        definition = self.registry.get("write")
        self.model.generate.side_effect = [response("write"), response(), response("write"), response()]
        allowed = self.execute(Mock(return_value=allow()))
        denied = self.execute(Mock(return_value=deny()))
        self.assertEqual((allowed.termination_reason, denied.termination_reason), ("completed", "completed"))
        self.write.assert_called_once()
        self.assertIs(self.registry.get("write"), definition)

    def test_model_retry_does_not_repeat_policy_or_tool(self):
        self.model.generate.side_effect = [response("read"),
            ModelError("Timeout", category="timeout", retryable=True), response()]
        policy = Mock(return_value=allow())
        run = self.execute(policy, limits=RunLimits(retry=RetryPolicy(
            max_retries=1, base_delay_seconds=0, max_delay_seconds=0,
        )))
        self.assertEqual((run.model_calls, run.tool_calls), (2, 1))
        policy.assert_called_once()
        self.read.assert_called_once()
        self.assertEqual(self.model.generate.call_count, 3)
