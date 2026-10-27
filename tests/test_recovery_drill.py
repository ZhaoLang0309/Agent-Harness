"""The distributable interview drill runs with no model credentials."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class RecoveryDrillTests(unittest.TestCase):
    def run_drill(self, *args):
        return subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parents[1] / "examples/recovery_drill.py"), *args],
            env=dict(os.environ, DEEPSEEK_API_KEY=""), text=True, capture_output=True, timeout=10,
        )

    def test_all_seven_scenarios_check_effect_counts_and_termination(self):
        for scenario in ["repair", "exhausted", "denied", "uncertain", "replay", "safe_failure", "partial"]:
            with self.subTest(scenario=scenario):
                run = self.run_drill("--scenario", scenario)
                self.assertEqual(run.returncode, 0, run.stderr)
                payload = json.loads(run.stdout)
                self.assertEqual(payload["scenario"], scenario)

    def test_trace_contains_the_recovery_decision_and_terminal_reason(self):
        with TemporaryDirectory() as directory:
            trace = Path(directory) / "trace.jsonl"
            run = self.run_drill("--scenario", "uncertain", "--trace-file", str(trace))
            self.assertEqual(run.returncode, 0, run.stderr)
            events = [json.loads(line) for line in trace.read_text().splitlines()]
            self.assertEqual([e["action"] for e in events if e["kind"] == "tool_recovery"], ["stop"])
            self.assertEqual(events[-1]["termination_reason"], "tool_recovery_stopped")

    def test_unknown_scenario_is_rejected_without_executing(self):
        self.assertEqual(self.run_drill("--scenario", "unknown").returncode, 2)
