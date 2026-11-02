"""Frozen recipe and isolated-process controls without model inference."""

import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from test_gdut_diagnostics import DIAGNOSE, ROOT
from test_hybrid_diagnostics import HYBRID
from test_r2b_experiment import EXPERIMENT
from test_rag_retrieval import corpus


SPEC = importlib.util.spec_from_file_location("compare_hybrid", ROOT / "examples/compare_hybrid.py")
RUNNER = importlib.util.module_from_spec(SPEC)
with patch.dict("sys.modules", {"compare_bge_m3": EXPERIMENT, "diagnose_gdut": DIAGNOSE,
                                "diagnose_hybrid": HYBRID}):
    SPEC.loader.exec_module(RUNNER)


class HybridExperimentTests(unittest.TestCase):
    def test_changed_recipe_is_rejected_before_any_source_or_model_loading(self):
        protocol = json.loads((ROOT / "tests/fixtures/r2c_freeze.json").read_text())
        protocol["rrf"]["rank_constant"] = 1
        with TemporaryDirectory() as directory:
            path = Path(directory) / "freeze.json"
            path.write_text(json.dumps(protocol))
            with self.assertRaisesRegex(ValueError, "recipe"):
                RUNNER.read_protocol(path)

    def test_fixed_recipe_has_four_configs_without_loading_a_model(self):
        protocol = RUNNER.read_protocol(ROOT / "tests/fixtures/r2c_freeze.json")
        self.assertEqual([c["name"] for c in protocol["configurations"]],
                         ["bm25", "bge-m3", "rrf-8", "rrf-16"])

    def test_indexes_are_created_once_per_unique_corpus_not_per_query_split(self):
        import numpy as np

        source = corpus()
        encoder = Mock()
        encoder.encode.side_effect = [np.eye(4, 1024, dtype=np.float32), np.eye(4, 1024, dtype=np.float32)]
        encoder.lengths = [10] * 4
        protocol = RUNNER.read_protocol(ROOT / "tests/fixtures/r2c_freeze.json")
        knowledge, seconds, lengths = RUNNER.build_knowledge(
            {"gdut": source, "exact": source}, protocol["configurations"][3], encoder, protocol)
        self.assertEqual(set(knowledge), {"gdut", "exact"})
        self.assertEqual(set(seconds), {"gdut", "exact"})
        self.assertEqual(set(lengths), {"gdut", "exact"})
        self.assertEqual(encoder.encode.call_count, 2)

    def run_script(self, root, source, *, limit=1024 ** 3, monitor_error=None):
        path = root / "worker.py"
        path.write_text(source)
        args = argparse.Namespace(manifest=root / "unused.json", freeze=root / "freeze.json",
                                  model_dir=root / "model", output=root)
        monitor = Mock()
        monitor.memory_info.return_value = SimpleNamespace(rss=16 * 1024 ** 2)
        adapter = SimpleNamespace(Process=Mock(return_value=monitor, side_effect=monitor_error),
                                  NoSuchProcess=ProcessLookupError)
        # Control samples while exercising real child termination/reaping. The
        # offline suite must not require the optional psutil/embedding extra.
        with patch.dict(sys.modules, {"psutil": adapter}):
            return EXPERIMENT.run_worker(args, "synthetic", {"threads": 1,
                "peak_rss_limit_bytes": limit, "p95_limit_seconds": 0.5}, script=path)

    def test_owned_worker_is_stopped_when_memory_limit_is_exceeded(self):
        with TemporaryDirectory() as directory:
            result = self.run_script(Path(directory), "import time\nbuffer = bytearray(1000000)\ntime.sleep(30)\n",
                                     limit=1)
        self.assertEqual(result["status"], "memory_limit_exceeded")
        self.assertFalse(result["gates"]["passed"])

    def test_nonzero_worker_exit_is_not_a_successful_empty_report(self):
        with TemporaryDirectory() as directory:
            result = self.run_script(Path(directory), "raise SystemExit(3)\n")
        self.assertEqual(result["status"], "worker_failed")
        self.assertEqual(result["exit_code"], 3)

    def test_parent_recomputes_gates_and_retains_the_effective_memory_peak(self):
        report = {"status": "completed", "peak_rss_bytes": 1,
                  "timing": {"p95_seconds": 0.6}, "gates": {"passed": True}}
        source = ("import json,sys,time\nfrom pathlib import Path\n"
                  f"Path(sys.argv[sys.argv.index('--output')+1]).write_text({json.dumps(json.dumps(report))})\n"
                  "time.sleep(0.1)\n")
        with TemporaryDirectory() as directory:
            result = self.run_script(Path(directory), source)
        self.assertGreater(result["effective_peak_rss_bytes"], 1)
        self.assertFalse(result["gates"]["latency_passed"])
        self.assertFalse(result["gates"]["passed"])

    def test_monitor_initialization_error_still_reaps_the_owned_child(self):
        children = []
        real_popen = subprocess.Popen
        def launch(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            children.append(child)
            return child
        try:
            with TemporaryDirectory() as directory, \
                    patch.object(EXPERIMENT.subprocess, "Popen", side_effect=launch):
                with self.assertRaises(OSError):
                    self.run_script(Path(directory), "import time\ntime.sleep(30)\n",
                                    monitor_error=OSError("monitor unavailable"))
            self.assertIsNotNone(children[0].returncode)
        finally:
            for child in children:
                EXPERIMENT.stop_owned(child)
