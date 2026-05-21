"""
Agent 基类
所有专家 Agent 继承此类，接收统一的 LLMClient 注入，返回结构化的 AgentMessage
"""

from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from types import SimpleNamespace

from core.protocol import AgentMessage


class BaseAgent(ABC):
    """
    Agent 基类。

    与旧版的区别：
    - 不再自己管理 LLM 路由（由外部注入 client）
    - execute() 返回 AgentMessage 而非纯字符串
    - provider 在构造时指定，由 MODEL_ROUTING 配置决定
    """

    def __init__(self, name: str, provider):
        self.name = name
        self.provider = provider
        self.client = None  # 由 Orchestrator 或外部注入 LLMClient 实例

    @abstractmethod
    def execute(self, input_data: dict) -> AgentMessage:
        """
        执行 agent 任务。
        input_data: 工具调用的参数字典
        返回: 结构化的 AgentMessage
        """

    def _build_messages(self, system_prompt: str, user_prompt: str) -> list[dict]:
        """构造标准的 messages 列表"""
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    @staticmethod
    def _parse_json_response(response: str) -> dict | None:
        """尝试从模型输出中提取 JSON 对象"""
        try:
            json_match = re.search(r"\{.*\}", response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
        except json.JSONDecodeError as exc:
            print(f"JSON 解析失败: {exc}")
        return None

    @staticmethod
    def _extract_code(response: str) -> str:
        """从模型输出中提取代码块（```python ... ``` 或 ``` ... ```）"""
        # 尝试匹配 ```python ... ``` 代码块
        code_match = re.search(r"```(?:python)?\s*\n(.*?)```", response, re.DOTALL)
        if code_match:
            return code_match.group(1).strip()
        # 没有代码块标记，返回原文
        return response.strip()

    @staticmethod
    def _provider_label(provider) -> str:
        return getattr(provider, "value", str(provider))

    def _chat_with_runtime(self, input_data: dict, *, provider, operation: str, **kwargs):
        runtime_context = input_data.get("_runtime_context")
        parent_step_id = input_data.get("_runtime_parent_step_id")
        provider_name = self._provider_label(provider)
        if runtime_context:
            resolved = runtime_context.providers.get(provider_name)
            if resolved and resolved.type == "mock":
                mock_text = resolved.mock_responses.get(operation, "")
                runtime_context.record_provider_call(
                    provider_name=provider_name,
                    operation=operation,
                    parent_step_id=parent_step_id,
                    status="success",
                    duration_ms=0,
                    metadata={"mock": True},
                )
                return SimpleNamespace(content=mock_text)
        start = time.perf_counter()
        try:
            response = self.client.chat(provider=provider, **kwargs)
            if runtime_context:
                runtime_context.record_provider_call(
                    provider_name=provider_name,
                    operation=operation,
                    parent_step_id=parent_step_id,
                    status="success",
                    duration_ms=int((time.perf_counter() - start) * 1000),
                )
            return response
        except Exception as exc:
            if runtime_context:
                runtime_context.record_provider_call(
                    provider_name=provider_name,
                    operation=operation,
                    parent_step_id=parent_step_id,
                    status="error",
                    duration_ms=int((time.perf_counter() - start) * 1000),
                    metadata={"error": str(exc)},
                )
            raise

    def _vision_with_runtime(self, input_data: dict, *, provider, operation: str, **kwargs):
        runtime_context = input_data.get("_runtime_context")
        parent_step_id = input_data.get("_runtime_parent_step_id")
        provider_name = self._provider_label(provider)
        if runtime_context:
            resolved = runtime_context.providers.get(provider_name)
            if resolved and resolved.type == "mock":
                mock_text = resolved.mock_responses.get(operation, "")
                runtime_context.record_provider_call(
                    provider_name=provider_name,
                    operation=operation,
                    parent_step_id=parent_step_id,
                    status="success",
                    duration_ms=0,
                    metadata={"mock": True},
                )
                return mock_text
        start = time.perf_counter()
        try:
            response = self.client.vision(provider=provider, **kwargs)
            if runtime_context:
                runtime_context.record_provider_call(
                    provider_name=provider_name,
                    operation=operation,
                    parent_step_id=parent_step_id,
                    status="success",
                    duration_ms=int((time.perf_counter() - start) * 1000),
                )
            return response
        except Exception as exc:
            if runtime_context:
                runtime_context.record_provider_call(
                    provider_name=provider_name,
                    operation=operation,
                    parent_step_id=parent_step_id,
                    status="error",
                    duration_ms=int((time.perf_counter() - start) * 1000),
                    metadata={"error": str(exc)},
                )
            raise
