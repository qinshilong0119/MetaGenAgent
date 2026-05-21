from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import config as legacy_config
from core import Orchestrator
from llm_client import LLMClient
from main_agent_system import _stage_single_file, build_tool_registry, collect_inputs
from metagen.runtime.registry import WorkflowBase


class MetasurfaceCstWorkflow(WorkflowBase):
    name = "metasurface_cst"

    def run(self, context):
        files = collect_inputs(os.path.abspath(context.app_config.task.input.path))
        if not files:
            raise FileNotFoundError(f"No supported input files found: {context.app_config.task.input.path}")

        legacy_config.NO_EXECUTE = context.app_config.run.mode in {"mock", "dry_run"}
        client = LLMClient(provider_settings=self._build_provider_settings(context))
        context.llm_client = client
        summaries = []

        for file_path in files:
            run_name = Path(file_path).stem[:50]
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            artifact_dir = context.artifact_manager.create_subdir(f"{run_name}_{timestamp}")
            legacy_config.OUTPUT_DIR = artifact_dir

            workflow_step = context.start_step(
                "workflow_file_started",
                parent_step_id=context.parent_step_id,
                workflow=self.name,
                input_file=file_path,
                artifact_dir=str(artifact_dir),
            )

            if context.app_config.run.mode == "dry_run":
                file_result = self._run_dry_run_file(context, file_path, workflow_step, run_name)
            else:
                file_result = self._run_orchestrator_file(context, client, file_path, workflow_step, run_name)

            summaries.append(file_result)
            context.finish_step(
                "workflow_file_finished",
                workflow_step,
                status="success",
                metadata={
                    "input_file": file_path,
                    "artifact_dir": str(artifact_dir),
                    "cst_script_path": file_result.get("cst_script_path", ""),
                },
            )

        context.trace_logger.add_section(
            "workflow_summary",
            {
                "workflow": self.name,
                "mode": context.app_config.run.mode,
                "files_processed": len(files),
                "results": summaries,
            },
        )
        return {
            "files_processed": len(files),
            "results": summaries,
        }

    def _run_dry_run_file(self, context, file_path: str, workflow_step: str, run_name: str) -> dict:
        documents_folder = _stage_single_file(file_path)
        file_artifact_root = Path(legacy_config.OUTPUT_DIR)

        with self._legacy_output_dir(file_artifact_root / "documents"):
            load_result = context.invoke_tool(
                "load_documents",
                {"documents_folder": documents_folder},
                parent_step_id=workflow_step,
            )
        load_message = self._require_agent_message(load_result.output, "load_documents")
        context.state_manager.save_snapshot(
            f"documents_loaded_{run_name}",
            {
                "input_file": file_path,
                "documents_folder": documents_folder,
                "documents_artifact_dir": str(file_artifact_root / "documents"),
                "status": load_message.status,
            },
        )

        with self._legacy_output_dir(file_artifact_root / "extraction"):
            extraction_result = context.invoke_agent(
                "multimodal_extraction",
                {
                    "mode": "full",
                    "documents_folder": documents_folder,
                    "documents_content": load_message.content.get("documents_content", ""),
                },
                parent_step_id=workflow_step,
            )
        extraction_message = self._require_agent_message(extraction_result.output, "multimodal_extraction")
        context.state_manager.save_snapshot(
            f"multimodal_extraction_{run_name}",
            {
                "status": extraction_message.status,
                "confidence": extraction_message.confidence,
                "artifact_dir": str(file_artifact_root / "extraction"),
                "has_image_path": bool(extraction_message.content.get("image_path", ""))
                if isinstance(extraction_message.content, dict) else False,
            },
        )

        with self._legacy_output_dir(file_artifact_root / "validation"):
            validation_result = context.invoke_agent(
                "validation_and_topology",
                {
                    "mode": "full",
                    "extracted_parameters": extraction_message.content,
                    "image_path": extraction_message.content.get("image_path", "")
                    if isinstance(extraction_message.content, dict) else "",
                },
                parent_step_id=workflow_step,
            )
        validation_message = self._require_agent_message(validation_result.output, "validation_and_topology")
        validation_content = validation_message.content if isinstance(validation_message.content, dict) else {}
        context.state_manager.save_snapshot(
            f"validation_topology_{run_name}",
            {
                "status": validation_message.status,
                "confidence": validation_message.confidence,
                "artifact_dir": str(file_artifact_root / "validation"),
                "complexity": validation_content.get("complexity", "unknown"),
                "has_topology": bool(validation_content.get("topology_info", "")),
            },
        )
        topology_dir = file_artifact_root / "topology"
        topology_dir.mkdir(parents=True, exist_ok=True)
        if validation_content.get("topology_info"):
            (topology_dir / "topology.txt").write_text(
                str(validation_content.get("topology_info", "")),
                encoding="utf-8",
            )

        with self._legacy_output_dir(file_artifact_root / "code_generation"):
            encoding_result = context.invoke_agent(
                "encoding",
                {
                    "mode": "generate_only",
                    "validated_parameters": validation_message.content.get("validated_parameters", "")
                    if isinstance(validation_message.content, dict) else validation_message.content,
                    "topology_info": validation_message.content.get("topology_info", "")
                    if isinstance(validation_message.content, dict) else "",
                    "cst_background": load_message.content.get("cst_background", ""),
                    "reference_code": load_message.content.get("reference_code", ""),
                },
                parent_step_id=workflow_step,
            )
        encoding_message = self._require_agent_message(encoding_result.output, "encoding")
        context.state_manager.save_snapshot(
            f"encoding_result_{run_name}",
            {
                "status": encoding_message.status,
                "confidence": encoding_message.confidence,
                "artifact_dir": str(file_artifact_root / "code_generation"),
                "script_path": encoding_message.content.get("script_path", "")
                if isinstance(encoding_message.content, dict) else "",
            },
        )

        context.state_manager.save_snapshot(
            f"dry_run_{run_name}",
            {
                "input_file": file_path,
                "documents_artifact_dir": str(file_artifact_root / "documents"),
                "extraction_artifact_dir": str(file_artifact_root / "extraction"),
                "validation_artifact_dir": str(file_artifact_root / "validation"),
                "topology_artifact_dir": str(topology_dir),
                "code_generation_artifact_dir": str(file_artifact_root / "code_generation"),
                "multimodal_extraction_status": extraction_message.status,
                "validation_status": validation_message.status,
                "encoding_status": encoding_message.status,
                "script_path": encoding_message.content.get("script_path", "")
                if isinstance(encoding_message.content, dict) else "",
            },
        )
        return {
            "input_file": file_path,
            "artifact_dir": str(file_artifact_root),
            "summary": "dry_run completed through code generation",
            "cst_script_path": encoding_message.content.get("script_path", "")
            if isinstance(encoding_message.content, dict) else "",
        }

    def _run_orchestrator_file(self, context, client, file_path: str, workflow_step: str, run_name: str) -> dict:
        documents_folder = _stage_single_file(file_path)
        registry = build_tool_registry(routing=context.app_config.provider_refs)
        orchestrator = Orchestrator(
            client=client,
            registry=registry,
            provider=context.app_config.provider_refs.get("orchestrator", "orchestrator"),
            max_iterations=25,
        )
        result = orchestrator.run(
            documents_folder=documents_folder,
            run_metadata={
                "input_file": file_path,
                "start_time": datetime.now().isoformat(timespec="seconds"),
            },
        )
        context.trace_logger.capture_orchestrator(orchestrator)
        context.state_manager.save_snapshot(
            f"orchestrator_{run_name}",
            {
                "input_file": file_path,
                "state": orchestrator.state,
                "execution_log": orchestrator.execution_log,
            },
        )
        for log_entry in orchestrator.execution_log:
            context.event_writer.emit(
                "orchestrator_action",
                parent_step_id=workflow_step,
                status=log_entry.get("status"),
                input_file=file_path,
                action=log_entry.get("action"),
                tool=log_entry.get("tool"),
                confidence=log_entry.get("confidence"),
                metadata={"reasoning": log_entry.get("reasoning", "")[:200]},
            )
        return {
            "input_file": file_path,
            "artifact_dir": str(legacy_config.OUTPUT_DIR),
            "summary": result.get("final_summary", ""),
            "cst_script_path": result.get("cst_script_path", ""),
        }

    @staticmethod
    def _build_provider_settings(context) -> dict[str, dict]:
        settings = {}
        for role, provider_name in context.app_config.provider_refs.items():
            provider = context.providers[provider_name]
            settings[provider_name] = {
                "api_key": provider.api_key,
                "base_url": provider.base_url,
                "model": provider.model,
            }
        return settings

    @staticmethod
    def _require_agent_message(message, name: str):
        status = getattr(message, "status", "error")
        if status != "success":
            feedback = getattr(message, "feedback", None) or f"{name} returned status={status}"
            raise RuntimeError(feedback)
        return message

    @staticmethod
    @contextmanager
    def _legacy_output_dir(path: Path):
        previous = legacy_config.OUTPUT_DIR
        path.mkdir(parents=True, exist_ok=True)
        legacy_config.OUTPUT_DIR = path
        try:
            yield path
        finally:
            legacy_config.OUTPUT_DIR = previous
