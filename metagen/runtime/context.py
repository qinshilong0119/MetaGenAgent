from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from metagen.config.schema import AppConfig
from metagen.runtime.specs import InvocationResult


@dataclass
class ExecutionContext:
    run_id: str
    run_dir: Path
    app_config: AppConfig
    events_path: Path
    trace_path: Path
    logs_dir: Path
    state_dir: Path
    artifacts_dir: Path
    errors_dir: Path
    providers: dict
    logger: object | None = None
    event_writer: object | None = None
    trace_logger: object | None = None
    state_manager: object | None = None
    artifact_manager: object | None = None
    registry: object | None = None
    parent_step_id: str | None = None
    llm_client: object | None = None

    def start_step(self, event_type: str, parent_step_id: str | None = None, **payload) -> str:
        step_id = self.event_writer.next_step_id(event_type)
        self.event_writer.emit(
            event_type,
            step_id=step_id,
            parent_step_id=parent_step_id,
            status="started",
            metadata=payload,
        )
        return step_id

    def finish_step(
        self,
        event_type: str,
        step_id: str,
        *,
        parent_step_id: str | None = None,
        status: str = "success",
        duration_ms: int | None = None,
        metadata: dict | None = None,
        **payload,
    ) -> None:
        self.event_writer.emit(
            event_type,
            step_id=step_id,
            parent_step_id=parent_step_id,
            status=status,
            duration_ms=duration_ms,
            metadata=metadata or {},
            **payload,
        )

    def invoke_agent(self, name: str, payload: dict, parent_step_id: str | None = None) -> InvocationResult:
        spec = self.registry.get_agent(name)
        step_id = self.start_step("agent_call", parent_step_id=parent_step_id, agent=name)
        start = time.perf_counter()
        try:
            enriched_payload = {
                **payload,
                "_runtime_context": self,
                "_runtime_parent_step_id": step_id,
            }
            output = spec.handler(self, enriched_payload)
            duration_ms = int((time.perf_counter() - start) * 1000)
            result = InvocationResult(kind="agent", name=name, status="success", output=output)
            self.finish_step(
                "agent_call",
                step_id,
                parent_step_id=parent_step_id,
                status="success",
                duration_ms=duration_ms,
                metadata={"agent": name},
            )
            return result
        except Exception as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            self.finish_step(
                "agent_call",
                step_id,
                parent_step_id=parent_step_id,
                status="error",
                duration_ms=duration_ms,
                metadata={"agent": name, "error": str(exc)},
            )
            raise

    def invoke_tool(self, name: str, payload: dict, parent_step_id: str | None = None) -> InvocationResult:
        spec = self.registry.get_tool(name)
        step_id = self.start_step("tool_call", parent_step_id=parent_step_id, tool=name)
        start = time.perf_counter()
        try:
            enriched_payload = {
                **payload,
                "_runtime_context": self,
                "_runtime_parent_step_id": step_id,
            }
            output = spec.handler(self, enriched_payload)
            duration_ms = int((time.perf_counter() - start) * 1000)
            result = InvocationResult(kind="tool", name=name, status="success", output=output)
            self.finish_step(
                "tool_call",
                step_id,
                parent_step_id=parent_step_id,
                status="success",
                duration_ms=duration_ms,
                metadata={"tool": name},
            )
            return result
        except Exception as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            self.finish_step(
                "tool_call",
                step_id,
                parent_step_id=parent_step_id,
                status="error",
                duration_ms=duration_ms,
                metadata={"tool": name, "error": str(exc)},
            )
            raise

    def record_provider_call(
        self,
        provider_name: str,
        operation: str,
        parent_step_id: str | None = None,
        status: str = "success",
        metadata: dict | None = None,
        duration_ms: int | None = None,
    ) -> str:
        step_id = self.event_writer.next_step_id("provider")
        self.event_writer.emit(
            "provider_call",
            step_id=step_id,
            parent_step_id=parent_step_id,
            status=status,
            duration_ms=duration_ms,
            provider=provider_name,
            operation=operation,
            metadata=metadata or {},
        )
        return step_id
