from __future__ import annotations

from metagen.providers.base import ResolvedProvider

from .specs import AgentSpec, ToolSpec, WorkflowSpec


class WorkflowBase:
    name = ""

    def run(self, context):
        raise NotImplementedError


class RuntimeRegistry:
    def __init__(self):
        self.workflows: dict[str, WorkflowSpec] = {}
        self.agents: dict[str, AgentSpec] = {}
        self.tools: dict[str, ToolSpec] = {}
        self.providers: dict[str, ResolvedProvider] = {}

    def register_workflow(self, name: str, workflow_cls: type[WorkflowBase]) -> None:
        self.workflows[name] = WorkflowSpec(name=name, workflow_cls=workflow_cls)

    def register_agent(self, name: str, handler: object, description: str = "", metadata: dict | None = None) -> None:
        self.agents[name] = AgentSpec(
            name=name,
            handler=handler,
            description=description,
            metadata=metadata or {},
        )

    def register_tool(self, name: str, handler: object, description: str = "", metadata: dict | None = None) -> None:
        self.tools[name] = ToolSpec(
            name=name,
            handler=handler,
            description=description,
            metadata=metadata or {},
        )

    def register_provider(self, provider: ResolvedProvider) -> None:
        self.providers[provider.name] = provider

    def get_workflow(self, name: str) -> type[WorkflowBase]:
        if name not in self.workflows:
            raise KeyError(f"Unknown workflow: {name}")
        return self.workflows[name].workflow_cls

    def get_agent(self, name: str) -> AgentSpec:
        if name not in self.agents:
            raise KeyError(f"Unknown agent: {name}")
        return self.agents[name]

    def get_tool(self, name: str) -> ToolSpec:
        if name not in self.tools:
            raise KeyError(f"Unknown tool: {name}")
        return self.tools[name]

    def get_provider(self, name: str) -> ResolvedProvider:
        if name not in self.providers:
            raise KeyError(f"Unknown provider: {name}")
        return self.providers[name]
