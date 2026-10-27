"""Validate complete response assembly independently of transport and tools."""

import unittest
from copy import deepcopy

from openai.types.chat import ChatCompletionChunk

from agent_harness.providers.base import ModelError
from agent_harness.stream_assembly import StreamAccumulator


def chunk(delta=None, *, finish=None, usage=None, empty=False):
    return ChatCompletionChunk(
        id="response", model="fake", created=0, object="chat.completion.chunk",
        choices=[] if empty else [{"index": 0, "delta": delta or {}, "finish_reason": finish}],
        usage=usage,
    )


def tool(index=0, *, call_id="call", name="read", arguments="{}"):
    return {"index": index, "id": call_id, "type": "function",
            "function": {"name": name, "arguments": arguments}}


USAGE = {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}


class StreamAssemblyTests(unittest.TestCase):
    def test_text_preserves_unicode_whitespace_and_input_snapshots(self):
        items = [chunk({"role": "assistant", "content": "Hel"}),
                 chunk({"content": "lo 中文\n "}), chunk(finish="stop", usage=USAGE)]
        original = deepcopy(items)
        accumulator = StreamAccumulator()
        self.assertEqual([accumulator.add_chunk(item) for item in items], ["Hel", "lo 中文\n ", None])
        result = accumulator.finish()
        self.assertEqual(result.choices[0].message.content, "Hello 中文\n ")
        self.assertEqual(result.usage.total_tokens, 5)
        self.assertTrue(accumulator.has_payload)
        self.assertEqual(items, original)

    def test_absent_content_and_explicit_empty_content_remain_distinct(self):
        for content in [None, ""]:
            with self.subTest(content=content):
                accumulator = StreamAccumulator()
                accumulator.add_chunk(chunk({"content": content}, finish="stop"))
                self.assertEqual(accumulator.finish().choices[0].message.content, content)
                self.assertFalse(accumulator.has_payload)

    def test_role_only_chunk_does_not_mark_payload(self):
        accumulator = StreamAccumulator()
        self.assertIsNone(accumulator.add_chunk(chunk({"role": "assistant"})))
        self.assertFalse(accumulator.has_payload)

    def test_interleaved_tool_name_and_argument_fragments_are_sorted_by_index(self):
        accumulator = StreamAccumulator()
        accumulator.add_chunk(chunk({"tool_calls": [tool(1, call_id="b", arguments="invalid JSON")]}))
        accumulator.add_chunk(chunk({"tool_calls": [tool(0, call_id="a", name="re", arguments='{"pa')]}))
        accumulator.add_chunk(chunk({"tool_calls": [{"index": 0, "function": {
            "name": "ad", "arguments": 'th":"a"}'}}]}, finish="tool_calls"))
        calls = accumulator.finish().choices[0].message.tool_calls
        self.assertEqual([call.id for call in calls], ["a", "b"])
        self.assertEqual([call.function.name for call in calls], ["read", "read"])
        self.assertEqual(calls[0].function.arguments, '{"path":"a"}')
        self.assertEqual(calls[1].function.arguments, "invalid JSON")
        self.assertTrue(accumulator.has_payload)

    def test_finish_chunk_and_usage_only_trailer_are_both_supported(self):
        for trailer in [False, True]:
            with self.subTest(trailer=trailer):
                accumulator = StreamAccumulator()
                accumulator.add_chunk(chunk({"content": "Done"}, finish="stop", usage=None if trailer else USAGE))
                if trailer:
                    accumulator.add_chunk(chunk(usage=USAGE, empty=True))
                    accumulator.add_chunk(chunk(usage=USAGE, empty=True))
                self.assertEqual(accumulator.finish().usage.total_tokens, 5)

    def test_missing_usage_and_reported_zero_are_different(self):
        for usage in [None, {key: 0 for key in USAGE}]:
            with self.subTest(usage=usage):
                accumulator = StreamAccumulator()
                accumulator.add_chunk(chunk({"content": "Done"}, finish="stop", usage=usage))
                result = accumulator.finish()
                self.assertEqual(result.usage is None, usage is None)

    def test_conflicting_usage_and_early_usage_are_rejected(self):
        accumulator = StreamAccumulator()
        accumulator.add_chunk(chunk({"content": "Done"}, finish="stop", usage=USAGE))
        with self.assertRaises(ModelError):
            accumulator.add_chunk(chunk(usage={**USAGE, "total_tokens": 6}, empty=True))
        with self.assertRaises(ModelError):
            StreamAccumulator().add_chunk(chunk({"content": "early"}, usage=USAGE))

    def test_missing_terminal_frame_and_empty_stream_are_invalid(self):
        for items in [[], [chunk({"content": "partial"})]]:
            with self.subTest(items=items):
                accumulator = StreamAccumulator()
                for item in items:
                    accumulator.add_chunk(item)
                with self.assertRaises(ModelError) as caught:
                    accumulator.finish()
                self.assertEqual(caught.exception.category, "invalid_response")
                self.assertFalse(caught.exception.retryable)

    def test_length_and_filter_are_complete_transports_for_runtime_classification(self):
        for finish in ["length", "content_filter"]:
            with self.subTest(finish=finish):
                accumulator = StreamAccumulator()
                accumulator.add_chunk(chunk({"content": "partial"}, finish=finish))
                self.assertEqual(accumulator.finish().choices[0].finish_reason, finish)

    def test_post_terminal_payload_and_duplicate_terminal_are_rejected(self):
        for extra in [chunk({"content": "extra"}), chunk(finish="stop"),
                      chunk({"tool_calls": [tool()]})]:
            with self.subTest(extra=extra):
                accumulator = StreamAccumulator()
                accumulator.add_chunk(chunk({"content": "Done"}, finish="stop"))
                with self.assertRaises(ModelError):
                    accumulator.add_chunk(extra)

    def test_empty_choice_without_usage_and_multiple_choices_are_rejected(self):
        multiple = chunk()
        multiple.choices.append(deepcopy(multiple.choices[0]))
        for item in [chunk(empty=True), multiple]:
            with self.subTest(item=item), self.assertRaises(ModelError):
                StreamAccumulator().add_chunk(item)

    def test_metadata_choice_and_role_conflicts_are_rejected(self):
        for field, value in [("id", "other"), ("model", "other"), ("created", 1)]:
            with self.subTest(field=field):
                accumulator = StreamAccumulator()
                accumulator.add_chunk(chunk())
                different = chunk()
                setattr(different, field, value)
                with self.assertRaises(ModelError):
                    accumulator.add_chunk(different)
        item = chunk()
        item.choices[0].index = 1
        with self.assertRaises(ModelError):
            StreamAccumulator().add_chunk(item)
        with self.assertRaises(ModelError):
            StreamAccumulator().add_chunk(chunk({"role": "user"}))

    def test_unsupported_delta_fields_are_rejected_without_exposing_payload(self):
        for delta in [{"refusal": "PRIVATE"}, {"audio": {"data": "PRIVATE"}},
                      {"function_call": {"name": "PRIVATE", "arguments": "{}"}}]:
            with self.subTest(delta=delta), self.assertRaises(ModelError) as caught:
                StreamAccumulator().add_chunk(chunk(delta))
            self.assertNotIn("PRIVATE", str(caught.exception))

    def test_tool_index_holes_duplicate_ids_and_incomplete_fields_are_rejected(self):
        cases = [[tool(1)], [tool(0), tool(1)],
                 [{"index": 0, "id": "call", "type": "function", "function": {"name": "read"}}],
                 [{"index": 0, "function": {"arguments": "{}"}}]]
        for calls in cases:
            with self.subTest(calls=calls):
                accumulator = StreamAccumulator()
                accumulator.add_chunk(chunk({"tool_calls": calls}, finish="tool_calls"))
                with self.assertRaises(ModelError):
                    accumulator.finish()

    def test_changed_tool_id_is_rejected_and_identical_id_is_allowed(self):
        accumulator = StreamAccumulator()
        accumulator.add_chunk(chunk({"tool_calls": [tool()]}))
        accumulator.add_chunk(chunk({"tool_calls": [{"index": 0, "id": "call"}]}))
        with self.assertRaises(ModelError):
            accumulator.add_chunk(chunk({"tool_calls": [{"index": 0, "id": "other"}]}))

    def test_finish_is_one_shot_and_usage_is_copied(self):
        item = chunk({"content": "Done"}, finish="stop", usage=USAGE)
        accumulator = StreamAccumulator()
        accumulator.add_chunk(item)
        item.usage.total_tokens = 999
        self.assertEqual(accumulator.finish().usage.total_tokens, 5)
        with self.assertRaises(ModelError):
            accumulator.finish()
        with self.assertRaises(ModelError):
            accumulator.add_chunk(item)

    def test_malformed_typed_chunk_is_converted_to_safe_invalid_response(self):
        item = chunk()
        item.choices[0].delta = None
        with self.assertRaises(ModelError) as caught:
            StreamAccumulator().add_chunk(item)
        self.assertEqual(caught.exception.category, "invalid_response")

    def test_boolean_indices_negative_usage_and_blank_metadata_are_rejected(self):
        bad_index = chunk()
        bad_index.choices[0].index = True
        bad_usage = chunk(finish="stop", usage=USAGE)
        bad_usage.usage.prompt_tokens = -1
        bad_id = chunk()
        bad_id.id = " "
        for item in [bad_index, bad_usage, bad_id]:
            with self.subTest(item=item), self.assertRaises(ModelError):
                StreamAccumulator().add_chunk(item)
