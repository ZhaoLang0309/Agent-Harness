import unittest
from unittest.mock import Mock, patch

import httpx2
from openai import (
    APIConnectionError, APIError, APIResponseValidationError,
    APIStatusError, APITimeoutError, NOT_GIVEN,
)
from openai.types.chat import ChatCompletion

from agent_harness.providers.base import ModelError
from agent_harness.providers.deepseek import DeepSeekModel


class ProviderErrorTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.factory = self.enterContext(patch(
            "agent_harness.providers.deepseek.OpenAI", return_value=self.client,
        ))
        self.model = DeepSeekModel(api_key="offline-test-key", model="offline")
        self.request = httpx2.Request("POST", "https://example.invalid/chat/completions")
        self.messages = [{"role": "user", "content": "Observe."}]

    def assert_failure(self, source, category, retryable, message, status=None):
        self.client.chat.completions.create.reset_mock()
        self.client.chat.completions.create.side_effect = source
        with self.assertRaises(ModelError) as caught:
            self.model.generate(self.messages)
        error = caught.exception
        self.assertIs(type(error.category), str)
        self.assertIs(type(error.retryable), bool)
        self.assertEqual((error.category, error.retryable, error.status_code),
                         (category, retryable, status))
        self.assertEqual(str(error), message)
        self.assertIs(error.__cause__, source)
        self.assertNotIn("PRIVATE", str(error))
        self.client.chat.completions.create.assert_called_once()

    def test_timeout_is_distinct_from_connection_error(self):
        self.assert_failure(APITimeoutError(request=self.request), "timeout", True,
                            "Model request timed out.")

    def test_connection_error_has_safe_specific_message(self):
        self.assert_failure(APIConnectionError(request=self.request, message="PRIVATE"),
                            "connection_error", True,
                            "Could not connect to the model service.")

    def test_invalid_response_retains_status_without_becoming_connection_error(self):
        response = httpx2.Response(200, request=self.request)
        self.assert_failure(APIResponseValidationError(response, {"PRIVATE": "body"}),
                            "invalid_response", False,
                            "Model service returned an invalid response.", 200)

    def test_http_status_categories_include_boundaries_and_unknown_status(self):
        cases = [
            (408, "timeout", True, "Model request timed out."),
            (429, "rate_limit", True, "Model request was rate limited."),
            (500, "server_error", True, "Model service encountered a server error."),
            (503, "server_error", True, "Model service encountered a server error."),
            (599, "server_error", True, "Model service encountered a server error."),
            (401, "authentication_error", False, "Model service authentication failed."),
            (403, "permission_denied", False, "Model service denied access."),
            (400, "invalid_request", False, "Model service rejected the request."),
            (404, "invalid_request", False, "Model service rejected the request."),
            (409, "invalid_request", False, "Model service rejected the request."),
            (422, "invalid_request", False, "Model service rejected the request."),
            (499, "invalid_request", False, "Model service rejected the request."),
            (302, "unknown", False, "Model request failed."),
            (600, "unknown", False, "Model request failed."),
        ]
        for status, category, retryable, message in cases:
            with self.subTest(status=status):
                response = httpx2.Response(status, request=self.request)
                source = APIStatusError("PRIVATE", response=response, body={"secret": "PRIVATE"})
                self.assert_failure(source, category, retryable, message, status)

    def test_other_api_error_is_unknown_and_not_retryable(self):
        self.assert_failure(APIError("PRIVATE", self.request, body=None),
                            "unknown", False, "Model request failed.")

    def test_empty_choices_is_invalid_response(self):
        self.client.chat.completions.create.return_value = ChatCompletion(
            id="offline", object="chat.completion", created=0, model="fake", choices=[],
        )
        with self.assertRaises(ModelError) as caught:
            self.model.generate(self.messages)
        error = caught.exception
        self.assertEqual((error.category, error.retryable, error.status_code),
                         ("invalid_response", False, None))
        self.assertEqual(str(error), "Model service returned no completion choices.")

    def test_empty_input_fails_before_sdk_call(self):
        with self.assertRaises(ValueError):
            self.model.generate([])
        self.client.chat.completions.create.assert_not_called()

    def test_unexpected_exception_is_not_wrapped(self):
        source = RuntimeError("Unexpected programming error")
        self.client.chat.completions.create.side_effect = source
        with self.assertRaises(RuntimeError) as caught:
            self.model.generate(self.messages)
        self.assertIs(caught.exception, source)

    def test_success_preserves_response_and_disables_sdk_retries(self):
        response = ChatCompletion(
            id="offline", object="chat.completion", created=0, model="fake",
            choices=[{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": "Done",
            }}],
        )
        self.client.chat.completions.create.return_value = response
        self.assertIs(self.model.generate(self.messages), response)
        self.assertEqual(self.factory.call_args.kwargs["max_retries"], 0)
        self.assertIs(self.client.chat.completions.create.call_args.kwargs["tools"], NOT_GIVEN)

