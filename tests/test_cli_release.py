"""Check release fixtures and real tool workflows without provider requests."""

import csv
import importlib.util
import io
import json
import shlex
import sys
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness import cli
from agent_harness.tool_registry import ToolRegistry
from agent_harness.tools.bash import BashArguments, bash
from agent_harness.tools.edit import EditArguments, edit
from agent_harness.tools.read import ReadArguments, read


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("prepare_demo", ROOT / "examples/prepare_demo.py")
DEMO = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DEMO)


def response(*calls):
    message = {"role": "assistant", "content": "Done"}
    if calls:
        message = {"role": "assistant", "tool_calls": [
            {"id": f"call_{index}", "type": "function", "function": {
                "name": name, "arguments": json.dumps(arguments),
            }} for index, (name, arguments) in enumerate(calls)
        ]}
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake",
        choices=[{"index": 0, "finish_reason": "tool_calls" if calls else "stop", "message": message}],
    )


class DemoFixtureTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_repository_fixture_contains_only_the_two_input_files(self):
        path = DEMO.create_demo("repository", self.root / "repository")
        self.assertEqual({p.name for p in path.iterdir()}, {"service.py", "README.md"})
        namespace = {}
        exec((path / "service.py").read_text(), namespace)
        self.assertEqual(namespace["request_options"](), {"timeout": 5, "retries": 0})
        self.assertIn("Request timeout: 5 seconds.", (path / "README.md").read_text())

    def test_data_fixture_contains_six_rows_and_no_answer(self):
        path = DEMO.create_demo("data", self.root / "data")
        self.assertEqual({p.name for p in path.iterdir()}, {"orders.csv"})
        with (path / "orders.csv").open(newline="") as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 6)
        self.assertTrue(any(row["amount_cents"] == "invalid" for row in rows))
        self.assertTrue(any(row["status"] == "cancelled" for row in rows))

    def test_generation_is_deterministic_and_uses_lf(self):
        for kind in ["repository", "data"]:
            with self.subTest(kind=kind):
                first = DEMO.create_demo(kind, self.root / f"{kind}-one")
                second = DEMO.create_demo(kind, self.root / f"{kind}-two")
                for source in first.iterdir():
                    self.assertEqual(source.read_bytes(), (second / source.name).read_bytes())
                    self.assertNotIn(b"\r", source.read_bytes())

    def test_existing_file_or_directory_is_never_overwritten(self):
        for is_directory in [False, True]:
            with self.subTest(directory=is_directory):
                destination = self.root / str(is_directory)
                if is_directory:
                    destination.mkdir()
                    sentinel = destination / "keep.txt"
                else:
                    sentinel = destination
                sentinel.write_text("Keep me")
                with self.assertRaises(FileExistsError):
                    DEMO.create_demo("repository", destination)
                self.assertEqual(sentinel.read_text(), "Keep me")
                if is_directory:
                    self.assertEqual(list(destination.iterdir()), [sentinel])

    def test_cli_creates_nested_destination_and_prints_resolved_path(self):
        destination = self.root / "nested" / "data"
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(DEMO.main(["data", "--output", str(destination)]), 0)
        self.assertEqual(output.getvalue().strip(), str(destination.resolve()))

    def test_cli_reports_existing_path_and_invalid_kind(self):
        cases = [["data", "--output", str(self.root)],
                 ["unknown", "--output", str(self.root / "new")]]
        for args in cases:
            with self.subTest(args=args), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    DEMO.main(args)
                self.assertEqual(caught.exception.code, 2)

    def test_cli_reports_filesystem_failure(self):
        with patch.object(DEMO, "create_demo", side_effect=PermissionError("blocked")), \
             redirect_stderr(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as caught:
                DEMO.main(["data", "--output", str(self.root / "new")])
        self.assertEqual(caught.exception.code, 1)
        self.assertIn("blocked", output.getvalue())


class ReleaseInterfaceTests(unittest.TestCase):
    def test_metadata_points_installed_command_at_existing_main(self):
        with (ROOT / "pyproject.toml").open("rb") as source:
            project = tomllib.load(source)["project"]
        self.assertEqual(project["scripts"]["agent-harness"], "agent_harness.cli:main")

    def test_help_never_constructs_a_model_or_loads_credentials(self):
        with patch.object(cli, "DeepSeekModel") as create_model, \
             patch.object(cli, "load_dotenv") as load_env, redirect_stdout(io.StringIO()):
            for args in [["--help"], ["run", "--help"], ["chat", "--help"]]:
                with self.subTest(args=args), self.assertRaises(SystemExit) as caught:
                    cli.main(args)
                self.assertEqual(caught.exception.code, 0)
        create_model.assert_not_called()
        load_env.assert_not_called()


class OfflineDemoWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.registry = ToolRegistry()
        for name, arguments, handler in [
            ("read", ReadArguments, read), ("edit", EditArguments, edit),
            ("bash", BashArguments, bash),
        ]:
            self.registry.register(name=name, description=name, arguments_model=arguments)(handler)
        self.model = Mock()
        self.requests = []
        self.responses = iter(())

        def generate(messages, *, tools):
            self.requests.append([tool["function"]["name"] for tool in tools])
            for message in messages:
                if message["role"] == "tool":
                    self.assertTrue(json.loads(message["content"])["success"], message["content"])
            return next(self.responses)

        self.model.generate.side_effect = generate
        self.enterContext(patch.object(cli, "DeepSeekModel", return_value=self.model))
        self.enterContext(patch.object(cli, "load_dotenv"))
        self.enterContext(patch.object(cli, "discover_tools"))
        self.enterContext(patch.object(cli, "registry", self.registry))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))

    def run_demo(self, workspace, names):
        trace = self.root / "trace.jsonl"
        code = cli.main([
            "run", "Complete the demonstration and verify its files.",
            "--workspace", str(workspace), "--approval-mode", "allow",
            "--trace-file", str(trace), "--tools", *names,
        ])
        self.assertEqual(code, 0)
        self.model.close.assert_called_once()
        self.assertTrue(all(request == names for request in self.requests))
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        self.assertEqual(events[-1]["termination_reason"], "completed")
        return events

    def test_repository_workflow_reads_edits_and_verifies_real_files(self):
        workspace = DEMO.create_demo("repository", self.root / "repository")
        originals = {path.name: path.read_text() for path in workspace.iterdir()}
        self.responses = iter([
            response(("read", {"path": "service.py"}), ("read", {"path": "README.md"})),
            response(
                ("edit", {"path": "service.py", "old_text": "REQUEST_TIMEOUT_SECONDS = 5",
                          "new_text": "REQUEST_TIMEOUT_SECONDS = 10"}),
                ("edit", {"path": "README.md", "old_text": "Request timeout: 5 seconds.",
                          "new_text": "Request timeout: 10 seconds."}),
            ),
            response(("read", {"path": "service.py"}), ("read", {"path": "README.md"})),
            response(),
        ])
        events = self.run_demo(workspace, ["read", "edit"])
        self.assertEqual((workspace / "service.py").read_text(), originals["service.py"].replace(
            "REQUEST_TIMEOUT_SECONDS = 5", "REQUEST_TIMEOUT_SECONDS = 10"))
        self.assertEqual((workspace / "README.md").read_text(), originals["README.md"].replace(
            "Request timeout: 5 seconds.", "Request timeout: 10 seconds."))
        self.assertEqual({path.name for path in workspace.iterdir()}, set(originals))
        self.assertEqual(events[-1]["tool_calls"], 6)

    def test_csv_workflow_computes_report_through_real_bash_without_changing_input(self):
        workspace = DEMO.create_demo("data", self.root / "data")
        original = (workspace / "orders.csv").read_bytes()
        script = (
            "import csv,json,re\n"
            "from pathlib import Path\n"
            "with Path('orders.csv').open(newline='') as source:\n"
            "    rows=list(csv.DictReader(source))\n"
            "valid=[r for r in rows if r['status']=='paid' and re.fullmatch(r'[0-9]+',r['amount_cents'])]\n"
            "regions={}\n"
            "for row in valid:\n"
            "    region=row['region']\n"
            "    regions[region]=regions.get(region,0)+int(row['amount_cents'])\n"
            "report=dict(paid_orders=len(valid),excluded_rows=len(rows)-len(valid),"
            "total_amount_cents=sum(regions.values()),by_region=regions)\n"
            "Path('report.json').write_text(json.dumps(report),encoding='utf-8')\n"
        )
        command = f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"
        self.responses = iter([
            response(("read", {"path": "orders.csv"})),
            response(("bash", {"command": command, "timeout_seconds": 10})),
            response(("read", {"path": "report.json"})), response(),
        ])
        events = self.run_demo(workspace, ["read", "bash"])
        self.assertEqual(json.loads((workspace / "report.json").read_text()), {
            "paid_orders": 4, "excluded_rows": 2, "total_amount_cents": 2500,
            "by_region": {"east": 1500, "west": 1000},
        })
        self.assertEqual((workspace / "orders.csv").read_bytes(), original)
        self.assertEqual({path.name for path in workspace.iterdir()}, {"orders.csv", "report.json"})
        self.assertEqual(events[-1]["tool_calls"], 3)
