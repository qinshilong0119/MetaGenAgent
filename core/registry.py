"""
工具注册表
管理所有可被 Orchestrator 调用的工具，并能转换为 OpenAI function-calling 格式
"""

from __future__ import annotations

from .protocol import AgentMessage, ToolDefinition


class ToolRegistry:
    """
    工具注册表，持有所有可用工具的定义。
    Orchestrator 用它来：
    1. 生成 tools 列表传给 LLM（OpenAI function-calling 格式）
    2. 根据名称查找并执行对应工具
    """

    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool_def: ToolDefinition):
        """注册一个新工具"""
        self._tools[tool_def.name] = tool_def

    def get(self, name: str) -> ToolDefinition | None:
        """根据名称获取工具定义"""
        return self._tools.get(name)

    def to_openai_tools(self) -> list[dict]:
        """
        转换为 OpenAI API 的 tools 格式。
        Orchestrator 将此列表传给 LLM，让 LLM 决定调用哪个工具。
        """
        return [
            {
                "type": "function",
                "function": {
                    "name": td.name,
                    "description": td.description,
                    "parameters": td.parameters,
                },
            }
            for td in self._tools.values()
        ]

    def all_names(self) -> list[str]:
        """返回所有已注册的工具名称"""
        return list(self._tools.keys())

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools
