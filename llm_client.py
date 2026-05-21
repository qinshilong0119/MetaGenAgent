"""
统一 LLM 客户端
所有 provider (GPT/Gemini/Claude) 均通过 OpenAI 兼容接口访问，
提供统一的 chat() 和 vision() 方法
"""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any, Optional

import httpx
from openai import OpenAI

from config import (
    CLAUDE_API_BASE,
    CLAUDE_API_KEY,
    CLAUDE_MODEL,
    GEMINI_API_BASE,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GPT_API_BASE,
    GPT_API_KEY,
    GPT_MODEL,
    LLM_MAX_RETRIES,
    LLM_MAX_TOKENS,
    LLM_RETRY_DELAY,
    MAX_IMAGE_BYTES,
    ModelProvider,
)


class LLMClient:
    """
    统一的 LLM 客户端，支持 GPT / Gemini / Claude 三个 provider。
    所有调用走 OpenAI SDK 兼容接口。
    """

    def __init__(self, provider_settings: Optional[dict[Any, dict]] = None):
        # 创建不走系统代理的 httpx 客户端（Windows 系统代理会导致 TLS 握手失败）
        # trust_env=False 彻底忽略 HTTP_PROXY/HTTPS_PROXY 环境变量
        no_proxy_client = httpx.Client(proxy=None, trust_env=False, timeout=120.0)

        resolved_settings = {
            ModelProvider.GPT: {
                "api_key": GPT_API_KEY,
                "base_url": GPT_API_BASE,
                "model": GPT_MODEL,
            },
            ModelProvider.GEMINI: {
                "api_key": GEMINI_API_KEY,
                "base_url": GEMINI_API_BASE,
                "model": GEMINI_MODEL,
            },
            ModelProvider.CLAUDE: {
                "api_key": CLAUDE_API_KEY,
                "base_url": CLAUDE_API_BASE,
                "model": CLAUDE_MODEL,
            },
        }
        if provider_settings:
            for provider, settings in provider_settings.items():
                resolved_settings[provider] = {
                    **resolved_settings.get(provider, {}),
                    **settings,
                }

        # 为每个 provider 创建独立的 OpenAI 客户端
        self._clients = {}
        for provider, settings in resolved_settings.items():
            self._clients[provider] = OpenAI(
                api_key=settings["api_key"],
                base_url=settings["base_url"],
                http_client=no_proxy_client,
            )
        # 每个 provider 的默认模型
        self._models = {
            provider: settings["model"]
            for provider, settings in resolved_settings.items()
        }

    def chat(
        self,
        provider,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        stream: bool = True,
        max_tokens: int = LLM_MAX_TOKENS,
        model: Optional[str] = None,
    ) -> "ChatResponse":
        """
        统一的文本对话接口，支持 tool calling。

        参数:
            provider: 使用哪个模型服务商
            messages: OpenAI 格式的消息列表
            tools: OpenAI 格式的工具定义列表（用于 function calling）
            stream: 是否流式输出（编排器调用时关闭，专家 agent 调用时开启）
            max_tokens: 最大输出 token 数
            model: 覆盖默认模型名称

        返回:
            ChatResponse 包含 content, tool_calls, raw_response
        """
        client = self._clients[provider]
        use_model = model or self._models[provider]

        request_kwargs = {
            "model": use_model,
            "messages": messages,
            "stream": stream,
            "max_tokens": max_tokens,
        }
        # 只有传入 tools 时才加到请求里，避免不支持的 provider 报错
        if tools:
            request_kwargs["tools"] = tools
            request_kwargs["tool_choice"] = "auto"

        response = self._request_with_retry(client=client, request_kwargs=request_kwargs)

        if stream:
            return self._handle_stream_response(response)
        else:
            return self._handle_sync_response(response)

    def vision(
        self,
        provider,
        prompt: str,
        image_path: str,
        stream: bool = True,
        max_tokens: int = LLM_MAX_TOKENS,
        model: Optional[str] = None,
    ) -> str:
        """
        统一的多模态（图文）接口。

        参数:
            provider: 使用哪个模型服务商（通常是 Gemini）
            prompt: 文本提示词
            image_path: 本地图片路径
            stream: 是否流式输出
            model: 覆盖默认模型名称

        返回:
            模型的文本回复
        """
        client = self._clients[provider]
        use_model = model or self._models[provider]
        image_url = self.local_image_to_data_url(image_path)

        messages = [
            {
                "role": "system",
                "content": (
                    "You are a professional visual-understanding expert skilled at extracting details, "
                    "analyzing structures, identifying objects, and reasoning about images."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_url}},
                    {"type": "text", "text": prompt},
                ],
            },
        ]

        request_kwargs = {
            "model": use_model,
            "messages": messages,
            "stream": stream,
            "max_tokens": max_tokens,
        }

        response = self._request_with_retry(client=client, request_kwargs=request_kwargs)

        if stream:
            return self._handle_stream_response(response).content
        else:
            return self._handle_sync_response(response).content

    # ============================================================
    # 响应处理
    # ============================================================

    def _handle_stream_response(self, response) -> "ChatResponse":
        """处理流式响应，实时打印内容并收集完整结果"""
        content = ""
        tool_calls_data = {}  # 按 index 收集 tool_call 的增量片段

        for chunk in response:
            # 部分 OpenAI 兼容服务会发空 choices 的 keep-alive / 元信息 chunk，跳过
            if not getattr(chunk, "choices", None):
                continue
            delta = chunk.choices[0].delta

            # 处理 reasoning_content（DeepSeek 等模型的思考过程，灰色斜体显示）
            reasoning_content = getattr(delta, "reasoning_content", None)
            if reasoning_content:
                self._safe_print(f"\033[90m\033[3m{reasoning_content}\033[0m", end="")

            # 处理普通文本内容
            if delta.content:
                content += delta.content
                self._safe_print(delta.content, end="")

            # 处理 tool_calls 的增量片段
            if hasattr(delta, "tool_calls") and delta.tool_calls:
                for tc in delta.tool_calls:
                    idx = tc.index
                    if idx not in tool_calls_data:
                        tool_calls_data[idx] = {"id": "", "function": {"name": "", "arguments": ""}}
                    if tc.id:
                        tool_calls_data[idx]["id"] = tc.id
                    if tc.function:
                        if tc.function.name:
                            tool_calls_data[idx]["function"]["name"] += tc.function.name
                        if tc.function.arguments:
                            tool_calls_data[idx]["function"]["arguments"] += tc.function.arguments

        print()  # 换行

        # 将收集到的 tool_calls 转为结构化对象
        tool_calls = None
        if tool_calls_data:
            tool_calls = [
                ToolCallResult(
                    id=tc_data["id"],
                    function_name=tc_data["function"]["name"],
                    arguments=tc_data["function"]["arguments"],
                )
                for tc_data in tool_calls_data.values()
            ]

        return ChatResponse(content=content, tool_calls=tool_calls, raw_response=None)

    @staticmethod
    def _safe_print(text: str, end: str = ""):
        """安全打印，处理 Windows GBK 终端无法显示的 Unicode 字符"""
        try:
            print(text, end=end, flush=True)
        except UnicodeEncodeError:
            # 替换无法编码的字符
            safe_text = text.encode("gbk", errors="replace").decode("gbk")
            print(safe_text, end=end, flush=True)

    def _handle_sync_response(self, response) -> "ChatResponse":
        """处理非流式响应（编排器使用）"""
        message = response.choices[0].message
        content = message.content or ""

        tool_calls = None
        if hasattr(message, "tool_calls") and message.tool_calls:
            tool_calls = [
                ToolCallResult(
                    id=tc.id,
                    function_name=tc.function.name,
                    arguments=tc.function.arguments,
                )
                for tc in message.tool_calls
            ]

        return ChatResponse(content=content, tool_calls=tool_calls, raw_response=response)

    # ============================================================
    # 重试逻辑
    # ============================================================

    def _request_with_retry(self, client: OpenAI, request_kwargs: dict):
        """带重试的请求封装，最多重试 4 次"""
        max_retries = LLM_MAX_RETRIES + 2  # 默认重试 4 次（比普通调用多）
        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                return client.chat.completions.create(**request_kwargs)
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    wait = LLM_RETRY_DELAY * attempt  # 递增等待
                    print(
                        f"模型请求失败 ({exc})，{wait}秒后重试 "
                        f"[{attempt}/{max_retries - 1}]..."
                    )
                    time.sleep(wait)
                else:
                    print(f"模型请求在 {max_retries - 1} 次重试后仍然失败: {exc}")
        raise last_error

    # ============================================================
    # 图片编码工具方法
    # ============================================================

    @staticmethod
    def local_image_to_data_url(image_path: str) -> str:
        """将本地图片转为 data URL，超大图片自动压缩"""
        encoded, media_type = LLMClient.encode_image(image_path)
        return f"data:{media_type};base64,{encoded}"

    @staticmethod
    def encode_image(image_path: str) -> tuple[str, str]:
        """读取图片并返回 (base64编码, media_type)，超大图片自动压缩"""
        raw = Path(image_path).read_bytes()
        if len(raw) <= MAX_IMAGE_BYTES:
            media_type = LLMClient._image_media_type(image_path)
            return base64.b64encode(raw).decode("utf-8"), media_type

        # 图片过大，用 Pillow 压缩
        try:
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError(
                f"图片 {image_path} 超过 {MAX_IMAGE_BYTES} 字节，需要 Pillow 进行压缩。"
            ) from exc

        image = Image.open(io.BytesIO(raw))
        if image.mode == "RGBA":
            image = image.convert("RGB")

        # 先尝试降低 JPEG 质量
        quality = 85
        while quality >= 30:
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=quality)
            data = buffer.getvalue()
            if len(data) <= MAX_IMAGE_BYTES:
                return base64.b64encode(data).decode("utf-8"), "image/jpeg"
            quality -= 10

        # 质量压缩不够，再缩小尺寸
        scale = 2
        while scale <= 8:
            buffer = io.BytesIO()
            resized = image.resize((image.width // scale, image.height // scale), Image.LANCZOS)
            resized.save(buffer, format="JPEG", quality=50)
            data = buffer.getvalue()
            if len(data) <= MAX_IMAGE_BYTES:
                return base64.b64encode(data).decode("utf-8"), "image/jpeg"
            scale *= 2

        # 兜底：最大程度压缩
        buffer = io.BytesIO()
        resized = image.resize((image.width // scale, image.height // scale), Image.LANCZOS)
        resized.save(buffer, format="JPEG", quality=30)
        return base64.b64encode(buffer.getvalue()).decode("utf-8"), "image/jpeg"

    @staticmethod
    def _image_media_type(path: str) -> str:
        """根据文件后缀推断 media type"""
        suffix = Path(path).suffix.lower()
        return {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }.get(suffix, "image/png")


# ============================================================
# 响应数据类
# ============================================================

class ToolCallResult:
    """一次 tool call 的结果"""
    def __init__(self, id: str, function_name: str, arguments: str):
        self.id = id
        self.function_name = function_name
        self.arguments = arguments

    def __repr__(self):
        return f"ToolCallResult(id={self.id!r}, function={self.function_name!r})"


class ChatResponse:
    """
    统一的聊天响应对象

    属性:
        content: 模型返回的文本内容
        tool_calls: 模型请求调用的工具列表（如果有）
        raw_response: 原始响应对象（非流式时可用）
    """
    def __init__(self, content: str, tool_calls: Optional[list[ToolCallResult]] = None, raw_response=None):
        self.content = content
        self.tool_calls = tool_calls
        self.raw_response = raw_response

    @property
    def has_tool_calls(self) -> bool:
        """是否包含 tool call 请求"""
        return bool(self.tool_calls)

    def __repr__(self):
        tc_info = f", tool_calls={len(self.tool_calls)}" if self.tool_calls else ""
        return f"ChatResponse(content_len={len(self.content)}{tc_info})"
