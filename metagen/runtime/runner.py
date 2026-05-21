from __future__ import annotations

import json
import uuid
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from metagen.config.schema import AppConfig
from metagen.observability.artifacts import ArtifactManager
from metagen.observability.errors import ErrorWriter
from metagen.observability.events import EventWriter
from metagen.observability.logging import build_runtime_logger, console_tee, sanitize_data, sanitize_string
from metagen.observability.trace import TraceLogger
from metagen.providers.factory import resolve_providers

from .context import ExecutionContext
from .registry import RuntimeRegistry
from .state import RuntimeState


@dataclass
class RuntimeResult:
    success: bool
    run_id: str
    run_dir: str
    error: Optional[str] = None


class RuntimeRunner:
    def __init__(self, registry: RuntimeRegistry):
        self.registry = registry

    def run(self, app_config: AppConfig) -> RuntimeResult:
        run_id = self._build_run_id(app_config.task.output.name)
        run_dir = Path(app_config.run.output_dir).resolve() / run_id
        paths = self._ensure_layout(run_dir)

        logger = build_runtime_logger(paths["logs"] / "runtime.log", app_config.run.log_level)
        event_writer = EventWriter(paths["events"], run_id=run_id)
        trace_logger = TraceLogger(paths["trace"])
        artifact_manager = ArtifactManager(paths["artifacts"])
        artifact_manager.ensure()
        state_manager = RuntimeState(paths["state"])
        error_writer = ErrorWriter(paths["errors"])
        providers = resolve_providers(app_config)
        for provider in providers.values():
            self.registry.register_provider(provider)

        context = ExecutionContext(
            run_id=run_id,
            run_dir=run_dir,
            app_config=app_config,
            events_path=paths["events"],
            trace_path=paths["trace"],
            logs_dir=paths["logs"],
            state_dir=paths["state"],
            artifacts_dir=paths["artifacts"],
            errors_dir=paths["errors"],
            providers=providers,
            logger=logger,
            event_writer=event_writer,
            trace_logger=trace_logger,
            state_manager=state_manager,
            artifact_manager=artifact_manager,
            registry=self.registry,
        )

        root_step_id = event_writer.next_step_id("run")
        event_writer.emit(
            "run_started",
            step_id=root_step_id,
            status="started",
            workflow=app_config.run.workflow,
            metadata={"mode": app_config.run.mode},
        )
        state_manager.save_snapshot(
            "config",
            {
                "config": app_config.to_dict(),
                "provider_refs": app_config.provider_refs,
                "providers": {name: provider.sanitized() for name, provider in providers.items()},
            },
        )
        trace_logger.set_runtime_trace(
            {
                "workflow": app_config.run.workflow,
                "run_id": run_id,
                "provider_refs": app_config.provider_refs,
                "mode": app_config.run.mode,
            }
        )

        workflow_cls = self.registry.get_workflow(app_config.run.workflow)
        workflow = workflow_cls()
        console_stream = console_tee(paths["logs"] / "console.log")

        try:
            with redirect_stdout(console_stream), redirect_stderr(console_stream):
                result_payload = workflow.run(context)
            event_writer.emit("run_finished", step_id=root_step_id, status="success", success=True)
            state_manager.save_snapshot("final", {"result": result_payload})
            trace_logger.save()
            self._write_run_summary(run_dir, run_id, app_config, True, result_payload, None)
            return RuntimeResult(success=True, run_id=run_id, run_dir=str(run_dir))
        except Exception as exc:
            logger.error("run failed: %s", sanitize_string(str(exc)))
            event_writer.emit("run_failed", step_id=root_step_id, status="error", error=str(exc))
            error_writer.write(exc, {"run_id": run_id, "workflow": app_config.run.workflow})
            state_manager.save_snapshot("failure", {"error": str(exc)})
            trace_logger.save()
            self._write_run_summary(run_dir, run_id, app_config, False, None, str(exc))
            return RuntimeResult(success=False, run_id=run_id, run_dir=str(run_dir), error=str(exc))
        finally:
            console_stream.close()

    @staticmethod
    def _build_run_id(name: str) -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = name.replace(" ", "-")[:40]
        return f"{slug}_{timestamp}_{uuid.uuid4().hex[:8]}"

    @staticmethod
    def _ensure_layout(run_dir: Path) -> dict[str, Path]:
        paths = {
            "run": run_dir,
            "events": run_dir / "events.jsonl",
            "trace": run_dir / "trace.json",
            "logs": run_dir / "logs",
            "state": run_dir / "state",
            "artifacts": run_dir / "artifacts",
            "errors": run_dir / "errors",
        }
        for key, path in paths.items():
            if key in {"events", "trace"}:
                path.parent.mkdir(parents=True, exist_ok=True)
            else:
                path.mkdir(parents=True, exist_ok=True)
        return paths

    @staticmethod
    def _write_run_summary(
        run_dir: Path,
        run_id: str,
        app_config: AppConfig,
        success: bool,
        result_payload: dict | None,
        error: str | None,
    ) -> None:
        payload = sanitize_data(
            {
                "run_id": run_id,
                "workflow": app_config.run.workflow,
                "mode": app_config.run.mode,
                "input_path": app_config.task.input.path,
                "success": success,
                "error": error,
                "result": result_payload,
            }
        )
        (run_dir / "run.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
