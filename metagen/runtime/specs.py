from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class InvocationResult:
    kind: str
    name: str
    status: str
    output: Any
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_success(self) -> bool:
        return self.status == "success"


@dataclass
class AgentSpec:
    name: str
    handler: Callable[[Any, dict], Any]
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolSpec:
    name: str
    handler: Callable[[Any, dict], Any]
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowSpec:
    name: str
    workflow_cls: type
    description: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

