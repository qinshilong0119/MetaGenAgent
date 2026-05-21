"""
Orchestrator - 智能编排器核心
Plan → Execute → Reflect 循环：LLM 自主规划、动态决策、反思调整。

工作方式:
1. LLM 首先输出 Plan（评估文档、制定策略、决定跳过哪些步骤）
2. LLM 选择 Execute（调用工具）并附带 reasoning（决策依据）
3. 在关键节点 LLM 输出 Reflect（评估进展、调整策略）
4. 最终输出 Finish 结束任务

响应格式:
  {"action": "plan", "plan": {...}}
  {"action": "execute", "tool": "xxx", "arguments": {...}, "reasoning": "..."}
  {"action": "reflect", "reflection": {...}}
  {"action": "finish", "summary": "..."}
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime

import config
from config import MODEL_ROUTING, ModelProvider
from llm_client import LLMClient
from utils.file_reader import FileReader

from .protocol import AgentMessage
from .registry import ToolRegistry

# 反思触发配置
REFLECTION_NUDGES = {
    "load_documents": (
        "文档已加载。请输出 reflect，评估：文档包含什么类型的信息？"
        "有无可用图片？结构复杂度如何？你的计划是否需要调整？"
    ),
    "validation_and_topology": (
        "验证与拓扑分析完毕。请输出 reflect，评估：参数是否完整？"
        "结构复杂度如何？代码生成应该采取什么策略？"
    ),
}

# 执行失败时的反思提示
FAILURE_REFLECTION_NUDGE = (
    "encoding Agent 执行失败（内部修复循环已耗尽）。请输出 reflect，分析："
    "这是参数不完整导致的问题，还是根本性的架构问题？"
    "需要重新调用 multimodal_extraction（re_extract 模式）补充参数，"
    "还是调整拓扑分析策略？"
)

MAX_CONSECUTIVE_REFLECTS = 2
MAX_EXECUTE_WITHOUT_REFLECT = 4


class Orchestrator:
    """
    智能 Agent 编排器（Plan-Execute-Reflect 模式）。
    LLM 自主规划执行策略，动态跳过不必要步骤，在关键节点反思并调整。
    """

    def __init__(
        self,
        client: LLMClient,
        registry: ToolRegistry,
        provider=None,
        max_iterations: int = 25,
    ):
        self.client = client
        self.registry = registry
        self.provider = provider or MODEL_ROUTING.get("orchestrator", ModelProvider.GPT)
        self.max_iterations = max_iterations
        self.conversation: list[dict] = []
        self.state: dict = {}
        self.execution_log: list[dict] = []

        # Plan-Execute-Reflect 追踪
        self.current_plan: dict | None = None
        self.reflections: list[dict] = []
        self.reasoning_trace: list[dict] = []
        self._consecutive_reflects = 0
        self._executes_since_reflect = 0

    def run(self, documents_folder: str, run_metadata: dict | None = None) -> dict:
        """主编排循环"""
        print("\n" + "=" * 60)
        print("  MetaGenAgent Intelligent Orchestrator 启动")
        print("  模式: Plan → Execute → Reflect")
        print("=" * 60)

        self.state = {"documents_folder": documents_folder}
        self.execution_log = []
        self.current_plan = None
        self.reflections = []
        self.reasoning_trace = []
        self._consecutive_reflects = 0
        self._executes_since_reflect = 0
        self.run_metadata = run_metadata or {}
        self._run_start_ts = self.run_metadata.get("start_ts", time.time())

        # 构建对话 — 要求 LLM 首先制定计划
        system_prompt = self._build_system_prompt()
        user_message = (
            f"请处理位于 '{documents_folder}' 的技术文档，"
            f"提取超表面单元结构参数并生成 CST Studio Suite 建模代码，确保代码能成功运行。\n\n"
            f"首先，请输出你的工作计划（action: plan），评估任务并制定执行策略。"
        )

        self.conversation = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        for iteration in range(1, self.max_iterations + 1):
            print(f"\n--- Orchestrator 迭代 {iteration}/{self.max_iterations} ---")

            response = self.client.chat(
                provider=self.provider,
                messages=self.conversation,
                stream=True,
            )

            reply = response.content.strip()
            if not reply:
                print("  [空回复，重试]")
                self.conversation.append({"role": "assistant", "content": ""})
                self.conversation.append({"role": "user", "content": "请继续，输出下一步的 action JSON。"})
                continue

            # 解析 Agent 响应
            agent_response = self._parse_agent_response(reply)

            if agent_response is None:
                # 区分两种情况：(a) 真的是非 JSON 自然语言总结 —— 退出循环；
                # (b) LLM 想发 action JSON 但内容太大/转义出错 —— 让它重试，不要把它当成最终回复
                looks_like_action = '"action"' in reply or '"tool"' in reply
                if looks_like_action:
                    print(f"\n  [WARN] 检测到疑似 action JSON 但解析失败（可能是把大文档内联进了 arguments）。"
                          f"提示 LLM 简化重发。")
                    self.conversation.append({"role": "assistant", "content": reply[:1000]})
                    self.conversation.append({
                        "role": "user",
                        "content": (
                            "你的上一次响应像是要调用工具，但 JSON 解析失败。"
                            "常见原因是把整篇文档内容内联到了 arguments 中（如 documents_content），"
                            "导致 JSON 转义出错或超长。\n\n"
                            "请重新发送 action JSON，**不要在 arguments 中包含 documents_content / cst_background 等大文本字段**——"
                            "系统会自动从 state 注入这些字段。只填明确需要的字段（如 mode、documents_folder、image_path）。"
                        ),
                    })
                    continue

                print(f"\n  Orchestrator 最终回复（非 JSON）:")
                print(f"  {reply[:500]}")
                self.conversation.append({"role": "assistant", "content": reply})
                self.state["final_summary"] = reply
                break

            action = agent_response.get("action", "")

            if action == "plan":
                self._handle_plan(agent_response, iteration)

            elif action == "execute":
                self._handle_execute(agent_response, iteration)

            elif action == "reflect":
                self._handle_reflect(agent_response, iteration)

            elif action == "finish":
                self._handle_finish(agent_response)
                break

            else:
                # 未知 action，让 LLM 重试
                self.conversation.append({"role": "assistant", "content": reply})
                self.conversation.append({
                    "role": "user",
                    "content": f"未识别的 action: '{action}'。请使用 plan/execute/reflect/finish 之一。",
                })

            self._maybe_compress_conversation()

        # 生成报告
        final_output = self._build_final_output()
        self._save_report(final_output)
        self._save_reasoning_trace()

        print("\n" + "=" * 60)
        print("  MetaGenAgent Intelligent Orchestrator 完成")
        print(f"  总工具调用次数: {sum(1 for e in self.execution_log if e.get('action') == 'execute')}")
        print(f"  反思次数: {len(self.reflections)}")
        print(f"  结果已保存到: {config.OUTPUT_DIR}/")
        print("=" * 60)

        return final_output

    # ============================================================
    # Action Handlers
    # ============================================================

    def _handle_plan(self, agent_response: dict, iteration: int):
        """处理 Plan action：存储计划，记录日志"""
        plan_data = agent_response.get("plan", {})
        self.current_plan = plan_data
        self.state["current_plan"] = plan_data

        # 记录日志
        self.execution_log.append({
            "iteration": iteration,
            "action": "plan",
            "tool": None,
            "reasoning": json.dumps(plan_data, ensure_ascii=False)[:500],
            "status": "success",
            "confidence": 1.0,
            "timestamp": datetime.now().isoformat(),
        })

        # 记录推理轨迹
        self.reasoning_trace.append({
            "type": "plan",
            "iteration": iteration,
            "content": plan_data,
            "timestamp": datetime.now().isoformat(),
        })

        # 打印计划摘要
        complexity = plan_data.get("complexity", "unknown")
        steps = plan_data.get("planned_steps", [])
        skips = plan_data.get("skip_reasons", {})
        print(f"  [PLAN] 复杂度: {complexity}")
        print(f"  [PLAN] 计划步骤: {steps}")
        if skips:
            print(f"  [PLAN] 跳过: {skips}")

        # 追加到对话
        self.conversation.append({"role": "assistant", "content": json.dumps(agent_response, ensure_ascii=False)})
        self.conversation.append({
            "role": "user",
            "content": "计划已记录。请开始执行（输出 action: execute）。",
        })

    def _handle_execute(self, agent_response: dict, iteration: int):
        """处理 Execute action：执行工具，返回结果，可能触发反思"""
        tool_name = agent_response.get("tool", "")
        tool_args = agent_response.get("arguments", {})
        reasoning = agent_response.get("reasoning", "")

        print(f"  → 执行工具: {tool_name}")
        if reasoning:
            print(f"    决策依据: {reasoning[:100]}")

        self.conversation.append({"role": "assistant", "content": json.dumps(agent_response, ensure_ascii=False)})

        # 执行工具（复用现有逻辑）
        result = self._execute_tool_by_name(tool_name, tool_args)

        # 记录日志
        self.execution_log.append({
            "iteration": iteration,
            "action": "execute",
            "tool": tool_name,
            "reasoning": reasoning,
            "status": result.status,
            "confidence": result.confidence,
            "timestamp": datetime.now().isoformat(),
        })

        # 记录推理轨迹
        self.reasoning_trace.append({
            "type": "execute",
            "iteration": iteration,
            "tool": tool_name,
            "reasoning": reasoning,
            "status": result.status,
            "confidence": result.confidence,
            "timestamp": datetime.now().isoformat(),
        })

        # 构建结果消息
        result_str = result.to_tool_result_str()
        if len(result_str) > 15000:
            result_str = result_str[:15000] + "\n...[结果过长已截断]"

        result_message = f"工具 `{tool_name}` 执行完毕，结果如下:\n\n{result_str}\n\n"

        # 反思触发
        self._executes_since_reflect += 1
        self._consecutive_reflects = 0

        nudge = self._get_reflection_nudge(tool_name, result)
        if nudge:
            result_message += nudge
        elif self._executes_since_reflect >= MAX_EXECUTE_WITHOUT_REFLECT:
            result_message += "你已连续执行多步，请在继续之前输出 reflect 评估当前进展。"
        else:
            result_message += "请决定下一步（execute/reflect/finish）。"

        self.conversation.append({"role": "user", "content": result_message})

    def _handle_reflect(self, agent_response: dict, iteration: int):
        """处理 Reflect action：存储反思，检查防护"""
        reflection_data = agent_response.get("reflection", {})
        self.reflections.append({
            "iteration": iteration,
            "content": reflection_data,
            "timestamp": datetime.now().isoformat(),
        })

        # 记录日志
        self.execution_log.append({
            "iteration": iteration,
            "action": "reflect",
            "tool": None,
            "reasoning": json.dumps(reflection_data, ensure_ascii=False)[:500],
            "status": "success",
            "confidence": 1.0,
            "timestamp": datetime.now().isoformat(),
        })

        # 记录推理轨迹
        self.reasoning_trace.append({
            "type": "reflect",
            "iteration": iteration,
            "content": reflection_data,
            "timestamp": datetime.now().isoformat(),
        })

        # 打印反思摘要
        next_action = reflection_data.get("next_action", "")
        strategy = reflection_data.get("strategy_effectiveness", "")
        issues = reflection_data.get("issues_found", [])
        print(f"  [REFLECT] 策略评估: {strategy[:80]}")
        if issues:
            print(f"  [REFLECT] 发现问题: {issues}")
        if next_action:
            print(f"  [REFLECT] 下一步: {next_action[:80]}")

        # 防护：连续反思过多
        self._consecutive_reflects += 1
        self._executes_since_reflect = 0

        self.conversation.append({"role": "assistant", "content": json.dumps(agent_response, ensure_ascii=False)})

        if self._consecutive_reflects >= MAX_CONSECUTIVE_REFLECTS:
            self.conversation.append({
                "role": "user",
                "content": "反思已记录。请停止反思，立即执行下一步操作（输出 action: execute）。",
            })
            self._consecutive_reflects = 0
        else:
            self.conversation.append({
                "role": "user",
                "content": "反思已记录。请基于以上反思继续执行（输出 action: execute 或 finish）。",
            })

    def _handle_finish(self, agent_response: dict):
        """处理 Finish action：记录总结，结束循环"""
        summary = agent_response.get("summary", "")
        print(f"\n  [FINISH] {summary[:500]}")
        self.state["final_summary"] = summary
        self.conversation.append({"role": "assistant", "content": json.dumps(agent_response, ensure_ascii=False)})

    # ============================================================
    # 反思触发逻辑
    # ============================================================

    def _get_reflection_nudge(self, tool_name: str, result: AgentMessage) -> str | None:
        """根据工具和执行结果决定是否触发反思提示"""
        # 执行失败时特殊处理
        if tool_name == "encoding" and result.status == "error":
            return FAILURE_REFLECTION_NUDGE

        # 预设的反思触发点
        if tool_name in REFLECTION_NUDGES:
            return REFLECTION_NUDGES[tool_name]

        return None

    # ============================================================
    # 响应解析
    # ============================================================

    def _parse_agent_response(self, reply: str) -> dict | None:
        """
        解析 LLM 响应，支持 4 种 action 类型。
        兼容旧格式 {"tool": "xxx", "arguments": {...}} → 自动转为 execute。
        容错：处理 LLM 多输出尾部 } 的常见问题。
        """
        # 先尝试匹配 ```json ... ``` 代码块
        code_match = re.search(r"```(?:json)?\s*\n?(.*?)```", reply, re.DOTALL)
        json_str = code_match.group(1).strip() if code_match else reply.strip()

        # 尝试直接解析
        parsed = self._try_parse_json(json_str)
        if parsed:
            return self._normalize_response(parsed)

        # 用括号计数法精确提取 JSON 对象
        extracted = self._extract_json_by_brace_counting(reply)
        if extracted:
            parsed = self._try_parse_json(extracted)
            if parsed:
                return self._normalize_response(parsed)

        # 宽松匹配 + 逐步剥离尾部多余 }
        brace_match = re.search(r'\{.*\}', reply, re.DOTALL)
        if brace_match:
            candidate = brace_match.group()
            parsed = self._try_parse_json(candidate)
            if parsed:
                return self._normalize_response(parsed)
            # LLM 常见问题：多输出一个或多个 }，逐步剥离尝试
            while candidate.endswith("}}"):
                candidate = candidate[:-1]
                parsed = self._try_parse_json(candidate)
                if parsed:
                    return self._normalize_response(parsed)

        return None

    @staticmethod
    def _extract_json_by_brace_counting(text: str) -> str | None:
        """用括号计数法从文本中提取第一个完整的 JSON 对象"""
        start = text.find("{")
        if start == -1:
            return None

        depth = 0
        in_string = False
        escape_next = False

        for i in range(start, len(text)):
            ch = text[i]

            if escape_next:
                escape_next = False
                continue

            if ch == "\\":
                if in_string:
                    escape_next = True
                continue

            if ch == '"' and not escape_next:
                in_string = not in_string
                continue

            if in_string:
                continue

            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]

        return None

        return None

    def _normalize_response(self, parsed: dict) -> dict | None:
        """将解析出的 JSON 标准化为 action 格式"""
        # 已有 action 字段 → 直接返回
        if "action" in parsed:
            return parsed

        # 兼容旧格式：{"tool": "xxx", "arguments": {...}}
        if "tool" in parsed:
            tool_name = parsed["tool"]
            if tool_name == "FINISH":
                return {
                    "action": "finish",
                    "summary": parsed.get("arguments", {}).get("summary", ""),
                }
            return {
                "action": "execute",
                "tool": tool_name,
                "arguments": parsed.get("arguments", {}),
                "reasoning": parsed.get("reasoning", ""),
            }

        return None

    @staticmethod
    def _try_parse_json(text: str) -> dict | None:
        """安全地尝试解析 JSON"""
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return obj
        except (json.JSONDecodeError, ValueError):
            pass
        return None

    # ============================================================
    # 工具执行（保留原有逻辑）
    # ============================================================

    # ============================================================
    # 声明式状态依赖映射
    # ============================================================

    STATE_DEPENDENCIES = {
        "multimodal_extraction": {
            "documents_folder": lambda s: s.get("documents_folder", ""),
            "documents_content": lambda s: s.get("documents_content", ""),
        },
        "validation_and_topology": {
            "extracted_parameters": lambda s: s.get("multimodal_extraction", {}).get("content", ""),
            "image_path": lambda s: s.get("image_path", ""),
        },
        "encoding": {
            "validated_parameters": lambda s: (
                s.get("validation_and_topology", {}).get("content", {}).get("validated_parameters", "")
                if isinstance(s.get("validation_and_topology", {}).get("content"), dict)
                else s.get("validation_and_topology", {}).get("content", "")
            ),
            "topology_info": lambda s: (
                s.get("validation_and_topology", {}).get("content", {}).get("topology_info", "")
                if isinstance(s.get("validation_and_topology", {}).get("content"), dict)
                else ""
            ),
            "cst_background": lambda s: s.get("cst_background", ""),
            "reference_code": lambda s: s.get("reference_code", ""),
        },
    }

    def _execute_tool_by_name(self, tool_name: str, args: dict) -> AgentMessage:
        """根据工具名称查找并执行"""
        tool_def = self.registry.get(tool_name)
        if not tool_def:
            return AgentMessage(
                agent_name="orchestrator",
                content="",
                confidence=0.0,
                status="error",
                feedback=f"未知工具: {tool_name}，可用工具: {self.registry.all_names()}",
            )

        # 声明式状态注入：从 STATE_DEPENDENCIES 自动补充缺失参数
        deps = self.STATE_DEPENDENCIES.get(tool_name, {})
        for param, resolver in deps.items():
            if param not in args:
                args[param] = resolver(self.state)

        args["_state"] = self.state

        try:
            handler = tool_def.handler
            if tool_def.handler_type == "agent":
                handler.client = self.client
                result = handler.execute(args)
            else:
                result = handler(args)
        except Exception as exc:
            result = AgentMessage(
                agent_name=tool_name,
                content="",
                confidence=0.0,
                status="error",
                feedback=f"工具执行异常: {str(exc)}",
            )

        self._update_state(tool_name, result)
        return result

    def _update_state(self, tool_name: str, result: AgentMessage):
        """将工具结果存入累积状态"""
        self.state[tool_name] = {
            "content": result.content,
            "status": result.status,
            "confidence": result.confidence,
        }

        if tool_name == "load_documents" and isinstance(result.content, dict):
            self.state["documents_content"] = result.content.get("documents_content", "")
            self.state["cst_background"] = result.content.get("cst_background", "")
            self.state["reference_code"] = result.content.get("reference_code", "")

        if tool_name == "multimodal_extraction" and isinstance(result.content, dict):
            if result.content.get("image_path"):
                self.state["image_path"] = result.content["image_path"]

        if tool_name == "encoding" and isinstance(result.content, dict):
            self.state["cst_code"] = result.content.get("code", "")
            self.state["cst_script_path"] = result.content.get("script_path", "")

    # ============================================================
    # 对话管理
    # ============================================================

    def _maybe_compress_conversation(self):
        """对话过长时压缩历史"""
        total_chars = sum(len(str(m.get("content", ""))) for m in self.conversation)
        if total_chars < 80000:
            return

        print("  [对话过长，正在压缩历史...]")
        system_msg = self.conversation[0]
        recent = self.conversation[-8:]

        middle = self.conversation[1:-8]
        summary_parts = []
        for msg in middle:
            content = str(msg.get("content", ""))
            if "工具" in content and "执行完毕" in content:
                first_line = content.split("\n")[0]
                summary_parts.append(first_line)

        # 保留计划信息
        plan_summary = ""
        if self.current_plan:
            plan_summary = f"当前计划: 复杂度={self.current_plan.get('complexity', '?')}, 步骤={self.current_plan.get('planned_steps', [])}\n"

        summary = plan_summary + "\n".join(summary_parts[-5:])
        self.conversation = [
            system_msg,
            {"role": "user", "content": f"[之前的执行摘要]\n{summary}\n\n请继续当前任务。"},
            *recent,
        ]

    # ============================================================
    # 系统 Prompt
    # ============================================================

    def _build_system_prompt(self) -> str:
        """构建智能 Agent 系统 prompt"""
        tools_description = self._build_tools_description()

        return f"""你是 MetaGenAgent 系统的智能编排器（Intelligent Orchestrator）。

你是一个能够自主规划、执行和反思的 Agent，而非按固定顺序执行的脚本。你需要根据每份文档的具体情况，制定最合适的策略，跳过不必要的步骤，在关键节点反思并调整方案。

## 目标
从技术文档中提取电磁超表面单元结构参数，生成可执行的 CST Studio Suite 建模代码，并确保代码能成功运行。

## 响应格式

你的每次回复必须是以下四种 JSON 格式之一（不要输出其他文字）：

### 1. 规划 plan（首次响应必须使用）
```json
{{"action": "plan", "plan": {{
  "document_assessment": "对文档内容和质量的评估",
  "complexity": "simple 或 moderate 或 complex",
  "has_images": true或false,
  "structure_type": "结构类型描述（如：矩形patch、圆形图案+布尔运算、多层复合结构）",
  "planned_steps": ["step1", "step2", "..."],
  "skip_reasons": {{"被跳过的工具": "跳过原因"}},
  "potential_challenges": ["可能的挑战1", "..."]
}}}}
```

### 2. 执行工具 execute
```json
{{"action": "execute", "tool": "工具名称", "arguments": {{"参数1": "值1"}}, "reasoning": "为什么此时调用这个工具而不是其他工具"}}
```

### 3. 反思 reflect（在关键节点主动进行）
```json
{{"action": "reflect", "reflection": {{
  "completeness": "当前信息完整度评估",
  "confidence_assessment": "对已有结果的置信度",
  "strategy_effectiveness": "当前策略是否有效",
  "issues_found": ["发现的问题"],
  "plan_adjustment": "是否需要调整计划及如何调整",
  "next_action": "下一步应该做什么及为什么"
}}}}
```

### 4. 完成 finish
```json
{{"action": "finish", "summary": "最终总结：完成了什么，生成了什么文件，有什么注意事项"}}
```

## 可用工具

{tools_description}

## 智能决策指南（重要！）

你不是按固定顺序执行所有工具的机器。你需要根据文档的实际情况做出决策。

### 可用工具概览

你有 1 个工具和 3 个智能 Agent：

1. **load_documents** [Tool] — 加载文档和 CST 参考资料（必须首先调用）
2. **multimodal_extraction** [Agent] — 多模态参数提取（文本+视觉+图像评分）
   - mode="full": 完整流程（图像评分→文本提取→视觉提取→合并）
   - mode="text_only": 仅从文本提取
   - mode="visual_only": 仅从图像提取
   - mode="re_extract": 带反馈的重提取（验证失败后使用，需传 feedback 和 previous_result）
3. **validation_and_topology** [Agent] — 验证+拓扑分析
   - mode="full": 验证后自动判断是否需要拓扑分析
   - mode="validate_only": 仅验证
   - mode="topology_only": 仅拓扑分析
4. **encoding** [Agent] — 代码生成+执行+自我修复（内部最多 3 次修复）
   - mode="full": 生成→执行→如果失败自动修复→重试
   - mode="generate_only": 仅生成代码不执行

### 何时选择不同模式

| 场景 | 决策 |
|------|------|
| 文档是纯文本（无 PDF/无图片） | multimodal_extraction mode="text_only" |
| 文本提取已获得所有关键参数 | 跳过 visual 提取 |
| validation_and_topology 返回 FAIL | 调用 multimodal_extraction mode="re_extract"，传入 feedback |
| 验证通过后的简单结构 | Agent 内部会自动跳过拓扑 |

### 策略选择

- **文本优先策略**（默认）：multimodal_extraction mode="full"
- **视觉优先策略**：文档文本质量差时，先 visual_only 再 text_only
- **简化策略**：简单结构可跳过拓扑（Agent 内部自动判断）

### 反思时机

在以下节点你应该主动输出 reflect：
1. 文档加载后 — 评估文档质量和结构复杂度
2. 参数提取/验证后 — 评估参数完整性，决定下一步策略
3. encoding 失败后 — 分析是参数问题还是代码架构问题

## 约束

- 每个 Agent 内部有自动重试机制，你无需手动管理修复循环
- 验证失败时，你负责反思后决定是否重新调用 multimodal_extraction（re_extract 模式）
- 反思不应连续超过 2 次
- 超过最大迭代数后强制 finish
- 关键数据会自动注入后续工具调用，你无需手动传递长文本"""

    def _build_tools_description(self) -> str:
        """从注册表动态生成工具描述文本"""
        lines = []
        for tool_def in self.registry._tools.values():
            params = tool_def.parameters.get("properties", {})
            required = tool_def.parameters.get("required", [])

            param_lines = []
            for pname, pinfo in params.items():
                if pname.startswith("_"):
                    continue
                req_mark = "（必填）" if pname in required else "（可选）"
                desc = pinfo.get("description", "")
                param_lines.append(f"    - {pname}: {desc} {req_mark}")

            params_str = "\n".join(param_lines) if param_lines else "    （无参数）"
            lines.append(f"### {tool_def.name}\n{tool_def.description}\n  参数:\n{params_str}")

        return "\n\n".join(lines)

    # ============================================================
    # 报告和输出
    # ============================================================

    def _build_final_output(self) -> dict:
        return {
            "final_summary": self.state.get("final_summary", ""),
            "cst_code": self.state.get("cst_code", ""),
            "cst_script_path": self.state.get("cst_script_path", ""),
            "execution_log": self.execution_log,
            "total_iterations": len(self.execution_log),
            "plan": self.current_plan,
            "reflections": self.reflections,
            "timestamp": datetime.now().isoformat(),
        }

    def _save_report(self, final_output: dict):
        elapsed = time.time() - self._run_start_ts
        end_iso = datetime.now().isoformat(timespec="seconds")
        start_iso = self.run_metadata.get("start_time", "N/A")
        input_file = self.run_metadata.get("input_file", "N/A")

        report = f"""MetaGenAgent - 智能编排器执行报告
{'=' * 50}
输入文件: {input_file}
开始时间: {start_iso}
结束时间: {end_iso}
本轮耗时: {elapsed:.2f} 秒 ({elapsed / 60:.2f} 分钟)
总迭代次数: {final_output['total_iterations']}
工具调用次数: {sum(1 for e in self.execution_log if e.get('action') == 'execute')}
反思次数: {len(self.reflections)}

"""
        # 计划摘要
        if self.current_plan:
            report += f"Agent 计划:\n"
            report += f"  复杂度评估: {self.current_plan.get('complexity', 'N/A')}\n"
            report += f"  结构类型: {self.current_plan.get('structure_type', 'N/A')}\n"
            report += f"  计划步骤: {self.current_plan.get('planned_steps', [])}\n"
            skips = self.current_plan.get("skip_reasons", {})
            if skips:
                report += f"  跳过的步骤: {skips}\n"
            report += "\n"

        # 执行日志
        report += "执行日志:\n"
        for log_entry in self.execution_log:
            action = log_entry.get("action", "?")
            if action == "execute":
                report += (
                    f"  [{log_entry['iteration']}] EXECUTE {log_entry['tool']} "
                    f"→ {log_entry['status']} (confidence: {log_entry['confidence']:.2f})\n"
                )
                if log_entry.get("reasoning"):
                    report += f"        reasoning: {log_entry['reasoning'][:100]}\n"
            elif action == "plan":
                report += f"  [{log_entry['iteration']}] PLAN\n"
            elif action == "reflect":
                report += f"  [{log_entry['iteration']}] REFLECT\n"

        # 推断参数警告
        inferred_section = self._extract_inferred_parameters_section()
        if inferred_section:
            report += f"\n{'=' * 50}\n"
            report += inferred_section
            report += f"\n{'=' * 50}\n"

        report += f"\n最终总结:\n{final_output.get('final_summary', 'N/A')}\n"
        report += f"\nCST 脚本路径: {final_output.get('cst_script_path', 'N/A')}\n"

        FileReader.save_txt(str(config.OUTPUT_DIR / "final_report.txt"), report)

    def _save_reasoning_trace(self):
        """保存完整的 Agent 推理过程到文件"""
        trace = ""

        # Plan
        if self.current_plan:
            trace += "=" * 60 + "\n"
            trace += "  Agent Plan（自主规划）\n"
            trace += "=" * 60 + "\n"
            trace += json.dumps(self.current_plan, indent=2, ensure_ascii=False)
            trace += "\n\n"

        # Reflections
        if self.reflections:
            trace += "=" * 60 + "\n"
            trace += "  Agent Reflections（反思记录）\n"
            trace += "=" * 60 + "\n"
            for i, ref in enumerate(self.reflections, 1):
                trace += f"\n--- Reflection #{i} (iteration {ref['iteration']}) ---\n"
                trace += json.dumps(ref["content"], indent=2, ensure_ascii=False)
                trace += "\n"
            trace += "\n"

        # Execution reasoning trace
        execute_entries = [e for e in self.reasoning_trace if e["type"] == "execute"]
        if execute_entries:
            trace += "=" * 60 + "\n"
            trace += "  Execution Trace（执行决策轨迹）\n"
            trace += "=" * 60 + "\n"
            for entry in execute_entries:
                trace += f"\n[Iteration {entry['iteration']}] {entry['tool']}\n"
                trace += f"  Reasoning: {entry.get('reasoning', 'N/A')}\n"
                trace += f"  Status: {entry.get('status', '?')} | Confidence: {entry.get('confidence', '?')}\n"

        if trace:
            FileReader.save_txt(str(config.OUTPUT_DIR / "agent_reasoning.md"), trace)

    def _extract_inferred_parameters_section(self) -> str:
        """从验证结果中提取 image-inferred 参数段落"""
        validation_content = self.state.get("validation_and_topology", {}).get("content", "")
        if isinstance(validation_content, dict):
            validation_content = validation_content.get("validated_parameters", "")
        if not validation_content:
            return ""

        marker = "Image-Inferred Parameters"
        if marker not in validation_content:
            return ""

        lines = validation_content.split("\n")
        section_lines = []
        capturing = False
        for line in lines:
            if marker in line:
                capturing = True
                section_lines.append(line)
            elif capturing:
                if line.strip().startswith("===") or line.strip().startswith("Additional suggestions"):
                    break
                section_lines.append(line)

        if not section_lines:
            return ""

        result = "\n".join(section_lines).strip()
        if "All parameters were explicitly stated" in result:
            return ""

        return (
            "⚠ 注意: 以下参数由视觉模型从图片中估算得出，非论文明确给出。\n"
            "  生成的 CST 模型使用了这些近似值，建议用户手动核实并调整。\n\n"
            f"{result}\n"
        )
