from __future__ import annotations

import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from metagen.config.loader import load_config


class ConfigLoaderTest(unittest.TestCase):
    def test_load_config_and_overrides(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.yaml"
            config_path.write_text(
                textwrap.dedent(
                    """
                    run:
                      workflow: dummy
                      log_level: debug
                      output_dir: ./runs
                    task:
                      input:
                        path: ./input.pdf
                      output:
                        name: hello
                    provider_refs:
                      orchestrator: provider_a
                    providers:
                      provider_a:
                        type: openai_compatible
                        model: demo-model
                        base_url_env: DEMO_BASE
                        api_key_env: DEMO_KEY
                    """
                ),
                encoding="utf-8",
            )
            os.environ["DEMO_BASE"] = "https://example.com/v1"
            os.environ["DEMO_KEY"] = "sk-secret"

            loaded = load_config(
                str(config_path),
                input_override="/tmp/override.pdf",
                output_dir_override="/tmp/runs",
            )

            self.assertEqual(loaded.run.workflow, "dummy")
            self.assertEqual(loaded.run.log_level, "DEBUG")
            self.assertEqual(loaded.run.output_dir, "/tmp/runs")
            self.assertEqual(loaded.task.input.path, "/tmp/override.pdf")
            self.assertEqual(loaded.providers["provider_a"].base_url_env, "DEMO_BASE")

