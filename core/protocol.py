"""
Agent 协议定义
定义 Agent 之间通信的结构化消息格式和工具注册信息
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional

@dataclass
class AgentMessage:
    """
    Agent 之间传递的结构化消息。

    替代原先的纯字符串传递，让 Orchestrator 能基于置信度和状态做决策。

    属性:
        agent_name: 产生此消息的 agent 名称
        content: 结构化结果（dict 或 str）
        confidence: 置信度 0.0~1.0，Orchestrator 据此判断是否需要重试
        status: "success" | "needs_retry" | "error"
        feedback: 给上游 agent 的反馈信息（如 "缺少基板厚度参数"）
        metadata: 附加信息（时间戳、token 用量等）
    """
    agent_name: str
    content: Any
    confidence: float = 1.0
    status: str = "success"
    feedback: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        # 自动记录创建时间
        if "timestamp" not in self.metadata:
            self.metadata["timestamp"] = datetime.now().isoformat()

    @property
    def is_success(self) -> bool:
        return self.status == "success"

    @property
    def is_error(self) -> bool:
        return self.status == "error"

    @property
    def needs_retry(self) -> bool:
        return self.status == "needs_retry"

    def to_tool_result_str(self) -> str:
        """
        将消息转为字符串，用于塞回 Orchestrator 对话的 tool result。
        包含 status 和 confidence 以便 Orchestrator 决策。
        """
        parts = [f"[status: {self.status}, confidence: {self.confidence:.2f}]"]
        if self.feedback:
            parts.append(f"[feedback: {self.feedback}]")
        # content 可能是 dict 或 str
        if isinstance(self.content, dict):
            import json
            parts.append(json.dumps(self.content, indent=2, ensure_ascii=False))
        else:
            parts.append(str(self.content))
        return "\n".join(parts)


@dataclass
class ToolDefinition:
    """
    工具定义，描述一个可被 Orchestrator 调用的工具。

    属性:
        name: 工具名称（如 "extract_text_parameters"）
        description: 自然语言描述，LLM 据此决定何时调用
        parameters: JSON Schema 格式的输入参数定义
        handler: 执行函数，签名为 (input_data: dict) -> AgentMessage
        provider: 该工具使用哪个模型 provider（非 LLM 工具为 None）
    """
    name: str
    description: str
    parameters: dict
    handler: Callable[[dict], AgentMessage]
    provider: Optional[Any] = None
    handler_type: str = "tool"  # "tool" | "agent"
