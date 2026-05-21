from __future__ import annotations

from metagen.runtime.registry import RuntimeRegistry, WorkflowBase

from .workflow import MockAcceptanceWorkflow


class MockFailureWorkflow(WorkflowBase):
    name = "mock_acceptance_failure"

    def run(self, context):
        step_id = context.start_step("workflow_started", workflow=self.name)
        context.finish_step(
            "workflow_failed",
            step_id,
            status="error",
            metadata={"workflow": self.name},
        )
        raise RuntimeError("mock failure for acceptance validation")


def mock_prepare_handler(context, payload: dict):
    snapshot = {
        "stage": "prepare",
        "provider_refs": context.app_config.provider_refs,
        "providers": list(context.providers.keys()),
    }
    context.state_manager.save_snapshot("mock_prepare", snapshot)
    return snapshot


def mock_finalize_handler(context, payload: dict):
    artifact_path = context.artifact_manager.write_json(
        "mock/output.json",
        {
            "message": "mock workflow completed",
            "input_path": context.app_config.task.input.path,
            "output_name": context.app_config.task.output.name,
            "mode": context.app_config.run.mode,
        },
    )
    context.state_manager.save_snapshot(
        "mock_complete",
        {
            "stage": "complete",
            "artifact_path": str(artifact_path),
        },
    )
    return {"artifact_path": str(artifact_path)}


def register_workflows(registry: RuntimeRegistry) -> None:
    registry.register_workflow(MockAcceptanceWorkflow.name, MockAcceptanceWorkflow)
    registry.register_workflow(MockFailureWorkflow.name, MockFailureWorkflow)
    registry.register_tool("mock_prepare", mock_prepare_handler, description="prepare mock workflow")
    registry.register_agent("mock_finalize", mock_finalize_handler, description="finalize mock workflow")
