import unittest
from threading import Event
from unittest.mock import patch

from pydantic import ValidationError

from agent_harness.config import RunLimits
from agent_harness.retry import RetryPolicy, retry_delay_seconds, wait_for_retry


class RetryPolicyTests(unittest.TestCase):
    def test_defaults_and_nested_runtime_configuration(self):
        policy = RetryPolicy()
        self.assertEqual((policy.max_retries, policy.base_delay_seconds, policy.max_delay_seconds),
                         (0, 0.5, 8.0))
        self.assertEqual(RunLimits().retry, policy)
        self.assertIsNot(RunLimits().retry, RunLimits().retry)
        with self.assertRaises(ValidationError):
            policy.max_retries = 1

    def test_invalid_configuration_is_rejected(self):
        cases = [{"max_retries": value} for value in [-1, 11, True, 1.5, "2"]]
        for field in ["base_delay_seconds", "max_delay_seconds"]:
            cases.extend({field: value} for value in [-1, True, float("nan"), float("inf"), "1"])
        cases.extend([{"base_delay_seconds": 2, "max_delay_seconds": 1}, {"unexpected": 1}])
        for values in cases:
            with self.subTest(values=values), self.assertRaises(ValidationError):
                RetryPolicy(**values)

    def test_exponential_delay_is_capped_and_zero_is_supported(self):
        policy = RetryPolicy(max_retries=10)
        self.assertEqual([retry_delay_seconds(retry_number=n, policy=policy) for n in range(1, 8)],
                         [0.5, 1, 2, 4, 8, 8, 8])
        self.assertEqual(retry_delay_seconds(retry_number=100000, policy=policy), 8)
        zero = RetryPolicy(base_delay_seconds=0, max_delay_seconds=0)
        self.assertEqual(retry_delay_seconds(retry_number=1, policy=zero), 0)
        for number in [0, -1, True, "1"]:
            with self.subTest(number=number), self.assertRaises(ValueError):
                retry_delay_seconds(retry_number=number, policy=policy)


class RetryWaitTests(unittest.TestCase):
    def test_wait_uses_deadline_and_bounded_slices(self):
        now, sleeps = [10.0], []
        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds
        with patch("agent_harness.retry.time.monotonic", side_effect=lambda: now[0]), \
             patch("agent_harness.retry.time.sleep", side_effect=sleep):
            self.assertTrue(wait_for_retry(delay_seconds=0.25, cancel_event=None))
        self.assertAlmostEqual(sum(sleeps), 0.25)
        self.assertTrue(all(0 < seconds <= 0.1 for seconds in sleeps))

    def test_signal_backed_is_set_cancels_without_setting_underlying_event(self):
        cancelled = [False]
        class SignalEvent(Event):
            def is_set(self):
                return cancelled[0] or super().is_set()
        event = SignalEvent()
        def sleep(seconds):
            cancelled[0] = True
        with patch("agent_harness.retry.time.sleep", side_effect=sleep) as sleeper:
            self.assertFalse(wait_for_retry(delay_seconds=1, cancel_event=event))
        sleeper.assert_called_once()
        self.assertFalse(Event.is_set(event))

    def test_zero_delay_and_preexisting_cancellation_do_not_sleep(self):
        event = Event()
        with patch("agent_harness.retry.time.sleep") as sleeper:
            self.assertTrue(wait_for_retry(delay_seconds=0, cancel_event=event))
            event.set()
            self.assertFalse(wait_for_retry(delay_seconds=0, cancel_event=event))
            self.assertFalse(wait_for_retry(delay_seconds=1, cancel_event=event))
        sleeper.assert_not_called()

    def test_invalid_delay_is_rejected(self):
        for seconds in [-1, True, float("nan"), float("inf"), "1"]:
            with self.subTest(seconds=seconds), self.assertRaises(ValidationError):
                wait_for_retry(delay_seconds=seconds, cancel_event=None)

    def test_second_interrupt_propagates(self):
        with patch("agent_harness.retry.time.sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                wait_for_retry(delay_seconds=1, cancel_event=None)

