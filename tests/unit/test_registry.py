from __future__ import annotations

import unittest

from metagen.runtime.registry import RuntimeRegistry, WorkflowBase


class DummyWorkflow(WorkflowBase):
    name = "dummy"

    def run(self, context):
        return {"ok": True}


class RuntimeRegistryTest(unittest.TestCase):
    def test_register_workflow_agent_and_tool(self):
        registry = RuntimeRegistry()
        registry.register_workflow("dummy", DummyWorkflow)
        registry.register_agent("agent_a", object())
        registry.register_tool("tool_a", object())

        self.assertIs(registry.get_workflow("dummy"), DummyWorkflow)
        self.assertIn("agent_a", registry.agents)
        self.assertIn("tool_a", registry.tools)

