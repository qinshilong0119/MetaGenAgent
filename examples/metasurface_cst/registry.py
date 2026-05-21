from __future__ import annotations

from metagen.runtime.registry import RuntimeRegistry


class LazyMetasurfaceCstWorkflow:
    name = "metasurface_cst"

    def run(self, context):
        from .workflow import MetasurfaceCstWorkflow

        return MetasurfaceCstWorkflow().run(context)


def register_workflows(registry: RuntimeRegistry) -> None:
    registry.register_workflow(LazyMetasurfaceCstWorkflow.name, LazyMetasurfaceCstWorkflow)
    registry.register_tool("load_documents", load_documents_runtime_handler, description="load documents for metasurface workflow")
    registry.register_agent(
        "multimodal_extraction",
        multimodal_extraction_runtime_handler,
        description="extract parameters from text and images",
    )
    registry.register_agent(
        "validation_and_topology",
        validation_and_topology_runtime_handler,
        description="validate parameters and analyze topology",
    )
    registry.register_agent(
        "encoding",
        encoding_runtime_handler,
        description="generate code and optionally execute",
    )


def load_documents_runtime_handler(context, payload: dict):
    from tools.document_loader import load_documents_handler

    return load_documents_handler(payload)


def multimodal_extraction_runtime_handler(context, payload: dict):
    from agents import MultimodalExtractionAgent

    agent = MultimodalExtractionAgent(
        provider=context.app_config.provider_refs.get("text_extraction", "text_extraction"),
        vision_provider=context.app_config.provider_refs.get("vision", "vision"),
    )
    agent.client = context.llm_client
    return agent.execute(payload)


def validation_and_topology_runtime_handler(context, payload: dict):
    from agents import ValidationTopologyAgent

    agent = ValidationTopologyAgent(
        provider=context.app_config.provider_refs.get("validation", "validation"),
        vision_provider=context.app_config.provider_refs.get("vision", "vision"),
    )
    agent.client = context.llm_client
    return agent.execute(payload)


def encoding_runtime_handler(context, payload: dict):
    from agents import EncodingAgent

    agent = EncodingAgent(
        provider=context.app_config.provider_refs.get("code_generation", "code_generation"),
    )
    agent.client = context.llm_client
    return agent.execute(payload)
