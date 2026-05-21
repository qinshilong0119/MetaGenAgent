from __future__ import annotations

from metagen.runtime.registry import WorkflowBase


class MockAcceptanceWorkflow(WorkflowBase):
    name = "mock_acceptance"

    def run(self, context):
        workflow_step = context.start_step(
            "workflow_started",
            workflow=self.name,
            input_path=context.app_config.task.input.path,
        )
        prepare_result = context.invoke_tool("mock_prepare", {}, parent_step_id=workflow_step)
        context.record_provider_call(
            provider_name=list(context.providers.keys())[0] if context.providers else "none",
            operation="mock_chat_completion",
            parent_step_id=workflow_step,
            status="success",
            metadata={"mode": context.app_config.run.mode},
        )
        artifact_result = context.invoke_agent("mock_finalize", {}, parent_step_id=workflow_step)
        artifact_path = artifact_result.output["artifact_path"]
        context.trace_logger.add_section("workflow", {
            "plan": {
                "workflow": self.name,
                "steps": ["prepare", "mock_provider_call", "write_artifact", "finish"],
            },
            "decisions": [
                {
                    "step": "mock_provider_call",
                    "reason": "Acceptance demo should not depend on external LLM/CST/PDF runtime",
                }
            ],
            "prepare": prepare_result.output,
        })
        context.finish_step("workflow_finished", workflow_step, status="success", metadata={"workflow": self.name})
        return {
            "workflow": self.name,
            "artifact_path": str(artifact_path),
            "message": "mock workflow completed",
        }
