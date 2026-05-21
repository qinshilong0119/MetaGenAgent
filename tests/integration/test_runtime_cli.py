from __future__ import annotations

import json
import os
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

from metagen.cli.main import main
from metagen.runtime.registry import RuntimeRegistry, WorkflowBase


class DummySuccessWorkflow(WorkflowBase):
    name = "dummy_success"

    def run(self, context):
        context.event_writer.emit("provider_checked", providers=list(context.providers.keys()))
        context.trace_logger.trace["workflow"] = {"decision": "dummy-success"}
        context.artifact_manager.write_json("dummy/result.json", {"token": "sk-secret-token"})
        return {"message": "done", "providers": list(context.providers.keys())}


class DummyFailureWorkflow(WorkflowBase):
    name = "dummy_failure"

    def run(self, context):
        raise RuntimeError("Bearer abcdef failure")


class RuntimeCliTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.base = Path(self.tmpdir.name)
        os.environ["TEST_BASE_URL"] = "https://example.com/v1"
        os.environ["TEST_API_KEY"] = "sk-test-secret"

    def tearDown(self):
        self.tmpdir.cleanup()

    def _write_config(self, workflow_name: str) -> Path:
        config_path = self.base / f"{workflow_name}.yaml"
        config_path.write_text(
            textwrap.dedent(
                f"""
                run:
                  workflow: {workflow_name}
                  mode: mock
                  log_level: INFO
                  output_dir: {self.base / "runs"}
                task:
                  input:
                    path: ./dummy.txt
                  output:
                    name: {workflow_name}
                provider_refs:
                  orchestrator: provider_a
                providers:
                  provider_a:
                    type: openai_compatible
                    model: demo-model
                    base_url_env: TEST_BASE_URL
                    api_key_env: TEST_API_KEY
                """
            ),
            encoding="utf-8",
        )
        return config_path

    @staticmethod
    def _build_registry() -> RuntimeRegistry:
        registry = RuntimeRegistry()
        registry.register_workflow("dummy_success", DummySuccessWorkflow)
        registry.register_workflow("dummy_failure", DummyFailureWorkflow)
        return registry

    def test_cli_success_writes_standard_run_layout(self):
        config_path = self._write_config("dummy_success")
        with patch("metagen.cli.run.build_default_registry", side_effect=self._build_registry):
            exit_code = main(["run", "-c", str(config_path)])

        self.assertEqual(exit_code, 0)
        run_dirs = list((self.base / "runs").iterdir())
        self.assertEqual(len(run_dirs), 1)
        run_dir = run_dirs[0]
        self.assertTrue((run_dir / "events.jsonl").exists())
        self.assertTrue((run_dir / "trace.json").exists())
        self.assertTrue((run_dir / "logs" / "console.log").exists())
        self.assertTrue((run_dir / "logs" / "runtime.log").exists())
        self.assertTrue((run_dir / "state").exists())
        self.assertTrue((run_dir / "artifacts").exists())
        self.assertTrue((run_dir / "errors").exists())
        run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        self.assertTrue(run_json["success"])
        self.assertEqual(run_json["mode"], "mock")
        self.assertNotIn("sk-test-secret", (run_dir / "events.jsonl").read_text(encoding="utf-8"))
        first_event = json.loads((run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(first_event["run_id"], run_json["run_id"])
        self.assertIsNotNone(first_event["step_id"])

    def test_cli_failure_writes_error_files_and_nonzero_exit(self):
        config_path = self._write_config("dummy_failure")
        with patch("metagen.cli.run.build_default_registry", side_effect=self._build_registry):
            exit_code = main(["run", "-c", str(config_path)])

        self.assertEqual(exit_code, 1)
        run_dir = next((self.base / "runs").iterdir())
        self.assertTrue((run_dir / "errors" / "error.json").exists())
        self.assertTrue((run_dir / "errors" / "stacktrace.txt").exists())
        stacktrace = (run_dir / "errors" / "stacktrace.txt").read_text(encoding="utf-8")
        self.assertNotIn("Bearer abcdef", stacktrace)

    def test_shipped_mock_demo_runs_with_default_registry(self):
        repo_root = Path(__file__).resolve().parents[2]
        config_path = repo_root / "examples" / "mock_demo" / "config.success.yaml"
        exit_code = main(
            [
                "run",
                "-c",
                str(config_path),
                "--output-dir",
                str(self.base / "runs"),
            ]
        )

        self.assertEqual(exit_code, 0)
        run_dir = next((self.base / "runs").iterdir())
        self.assertTrue((run_dir / "artifacts" / "mock" / "output.json").exists())
        trace = json.loads((run_dir / "trace.json").read_text(encoding="utf-8"))
        self.assertEqual(trace["workflow"]["plan"]["workflow"], "mock_acceptance")
        run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run_json["mode"], "mock")
