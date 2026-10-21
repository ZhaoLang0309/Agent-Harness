import unittest

from pydantic import ConfigDict, Field, TypeAdapter, ValidationError

from agent_harness.permissions import PermissionDecision
from agent_harness.process_output import BoundedTextCapture
from agent_harness.retry import NonnegativeFiniteSeconds as RetrySeconds
from agent_harness.schema import JSONObject
from agent_harness.session_schema import UserMessage
from agent_harness.tool_registry import ToolArguments
from agent_harness.usage import NonnegativeInteger as UsageInteger
from agent_harness.validation import (
    FrozenModel,
    NonblankString,
    NonemptyString,
    NonnegativeFiniteSeconds,
    NonnegativeInteger,
    PositiveInteger,
    StrictModel,
    require_nonnegative_integer,
    validate_nonnegative_finite_seconds,
)


class SharedConstraintTests(unittest.TestCase):
    def test_nonnegative_integer_has_one_definition(self):
        self.assertIs(UsageInteger, NonnegativeInteger)
        adapter = TypeAdapter(NonnegativeInteger)
        for value in [0, 3]:
            self.assertEqual(adapter.validate_python(value), value)
        for value in [-1, True, False, 1.5, "2", None]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                adapter.validate_python(value)

    def test_positive_integer_adds_positive_boundary(self):
        adapter = TypeAdapter(PositiveInteger)
        self.assertEqual(adapter.validate_python(1), 1)
        for value in [0, -1, True, "1", 1.0]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                adapter.validate_python(value)

    def test_nonempty_and_nonblank_strings_have_distinct_semantics(self):
        nonempty, nonblank = TypeAdapter(NonemptyString), TypeAdapter(NonblankString)
        for adapter in [nonempty, nonblank]:
            self.assertEqual(adapter.validate_python(" x \n"), " x \n")
            for value in ["", 3, True, None, b"x"]:
                with self.subTest(value=value), self.assertRaises(ValidationError):
                    adapter.validate_python(value)
        self.assertEqual(nonempty.validate_python(" \n"), " \n")
        with self.assertRaises(ValidationError):
            nonblank.validate_python(" \n")

    def test_seconds_have_one_definition_and_keep_numeric_contract(self):
        self.assertIs(RetrySeconds, NonnegativeFiniteSeconds)
        for value in [0, 1, 0.25]:
            self.assertEqual(validate_nonnegative_finite_seconds(value), float(value))
        for value in [-1, True, False, "1", None, float("nan"), float("inf"), -float("inf")]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_nonnegative_finite_seconds(value)

    def test_raw_nonnegative_integer_preserves_named_error(self):
        self.assertEqual(require_nonnegative_integer(0, name="capacity"), 0)
        with self.assertRaisesRegex(ValueError, "^capacity must be a non-negative integer$"):
            require_nonnegative_integer(True, name="capacity")
        with self.assertRaisesRegex(ValueError, "^max_chars must be a non-negative integer$"):
            BoundedTextCapture(max_chars=True)

    def test_json_object_alias_preserves_nested_values_and_scalar_types(self):
        adapter = TypeAdapter(JSONObject)
        value = {"values": [None, True, 2, 1.5, "x", {"key": "value"}]}
        self.assertEqual(adapter.validate_python(value, strict=True), value)
        for invalid in [[], "{}", None, 3]:
            with self.subTest(value=invalid), self.assertRaises(ValidationError):
                adapter.validate_python(invalid, strict=True)


class SharedModelTests(unittest.TestCase):
    def test_strict_model_forbids_coercion_and_extra_fields_but_is_mutable(self):
        class Record(StrictModel):
            count: int
        record = Record(count=1)
        record.count = 2
        self.assertEqual(record.count, 2)
        for fields in [{"count": "1"}, {"count": True}, {"count": 1, "extra": 2}]:
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                Record(**fields)

    def test_frozen_model_validates_defaults_and_rejects_assignment(self):
        class Record(FrozenModel):
            count: PositiveInteger = 0
        with self.assertRaises(ValidationError):
            Record()
        record = Record(count=1)
        with self.assertRaises(ValidationError):
            record.count = 2

    def test_tool_arguments_validate_defaults_without_becoming_frozen(self):
        class Arguments(ToolArguments):
            count: PositiveInteger = 0
        with self.assertRaises(ValidationError):
            Arguments()
        arguments = Arguments(count=1)
        arguments.count = 2
        self.assertEqual(arguments.count, 2)

    def test_nested_snapshots_validate_and_default_factories_remain_independent(self):
        class DecisionSnapshot(FrozenModel):
            decision: PermissionDecision
            counters: list[int] = Field(default_factory=list)
        first = DecisionSnapshot(decision={"allowed": True, "reason": "Allowed"})
        second = DecisionSnapshot(decision={"allowed": False, "reason": "Denied"})
        first.counters.append(1)
        self.assertEqual(second.counters, [])
        with self.assertRaises(ValidationError):
            DecisionSnapshot(decision={"allowed": "true", "reason": "Allowed"})

    def test_message_models_preserve_provider_extras_without_relaxing_known_fields(self):
        message = UserMessage(role="user", content="x", provider_extension={"x": 1})
        self.assertEqual(message.model_dump()["provider_extension"], {"x": 1})
        with self.assertRaises(ValidationError):
            UserMessage(role="user", content=1)

    def test_strict_model_can_override_extra_policy_locally(self):
        class ProviderRecord(StrictModel):
            model_config = ConfigDict(extra="allow")
            name: NonblankString
        self.assertEqual(ProviderRecord(name=" x ", extension=1).model_dump(),
                         {"name": " x ", "extension": 1})
        with self.assertRaises(ValidationError):
            ProviderRecord(name=3)


if __name__ == "__main__":
    unittest.main()
