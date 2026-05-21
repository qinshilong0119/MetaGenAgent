"""
编码 Agent（对应论文架构图 d）
合并: 代码生成 + 代码执行 + 代码自我修复

使用 Claude 模型生成和修复代码，内部闭环执行 + 修复
"""

import config
from config import MODEL_ROUTING
from core.protocol import AgentMessage
from utils.file_reader import FileReader
from utils.prompt_templates import PromptTemplates

from .base_agent import BaseAgent


class EncodingAgent(BaseAgent):
    """
    编码 Agent。

    内部闭环:
    1. 代码生成 (Claude)
    2. 代码执行 (subprocess, 调用 cst_executor)
    3. 执行失败 → 自我分析修复 (Claude) → 重新执行
    4. 最多重试 MAX_FIX_ATTEMPTS 次

    Orchestrator 只看到一次调用，Agent 内部完成生成→执行→修复循环。

    mode 参数:
    - mode="full": 生成 + 执行 + 自动修复 (默认)
    - mode="generate_only": 仅生成代码不执行
    """

    MAX_FIX_ATTEMPTS = 3

    def __init__(self, provider=None):
        super().__init__(
            name="encoding",
            provider=provider or MODEL_ROUTING["code_generation"],
        )

    def execute(self, input_data: dict) -> AgentMessage:
        mode = input_data.get("mode", "full")
        if getattr(config, "NO_EXECUTE", False) and mode == "full":
            mode = "generate_only"

        if mode == "generate_only":
            return self._generate_code(input_data)
        elif mode == "full":
            return self._generate_and_execute(input_data)
        else:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback=f"未知 mode: {mode}",
            )

    # ------------------------------------------------------------------
    # mode="full": 生成 → 执行 → 修复闭环
    # ------------------------------------------------------------------

    def _generate_and_execute(self, input_data: dict) -> AgentMessage:
        """核心闭环: 生成 → 执行 → 修复"""
        # 1. 生成代码
        code_result = self._generate_code(input_data)
        if code_result.is_error:
            return code_result

        script_path = code_result.content["script_path"]
        current_code = code_result.content["code"]

        # 2. 执行
        exec_result = self._run_code(script_path)
        if exec_result.is_success:
            return self._build_final_result(exec_result, script_path, current_code, fix_attempts=0)

        # 3. 执行失败 → 修复循环
        for attempt in range(1, self.MAX_FIX_ATTEMPTS + 1):
            print(f"\n[Encoding] 代码执行失败，开始第 {attempt} 次自我修复...")

            error_output = ""
            if isinstance(exec_result.content, dict):
                error_output = exec_result.content.get("stderr", "")

            fix_result = self._fix_code(current_code, error_output, attempt)
            if fix_result.is_error:
                continue

            current_code = fix_result.content["fixed_code"]
            script_path = fix_result.content["script_path"]

            # 重新执行
            exec_result = self._run_code(script_path)
            if exec_result.is_success:
                return self._build_final_result(exec_result, script_path, current_code, fix_attempts=attempt)

        # 修复次数用尽
        return AgentMessage(
            agent_name=self.name,
            content={
                "code": current_code,
                "script_path": script_path,
                "fix_attempts": self.MAX_FIX_ATTEMPTS,
                "last_error": exec_result.feedback or "执行失败",
            },
            confidence=0.1,
            status="error",
            feedback=f"代码经过 {self.MAX_FIX_ATTEMPTS} 次修复后仍执行失败",
        )

    # ------------------------------------------------------------------
    # 代码生成 (Claude)
    # ------------------------------------------------------------------

    def _generate_code(self, input_data: dict) -> AgentMessage:
        """生成 CST 建模代码"""
        validated_parameters = input_data.get("validated_parameters", "")
        cst_background = input_data.get("cst_background", "")
        topology_info = input_data.get("topology_info", "")
        reference_code = input_data.get("reference_code", "")

        if not validated_parameters:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="未提供验证通过的参数",
            )

        prompt = PromptTemplates.get_code_generation_prompt(
            validated_parameters, cst_background, topology_info, reference_code,
        )

        print(f"\n[Encoding] 代码生成 (provider: {self._provider_label(self.provider)})...")
        print("=" * 50)

        response = self._chat_with_runtime(
            input_data,
            provider=self.provider,
            operation="code_generation",
            messages=self._build_messages(
                system_prompt="You are a senior CST Studio Suite code generation expert.",
                user_prompt=prompt,
            ),
            stream=True,
        )

        code = self._extract_code(response.content)
        save_path = str(config.OUTPUT_DIR / "encoding_code.py")
        FileReader.save_txt(save_path, code)

        has_import = "import" in code or "cst" in code.lower()
        has_structure = len(code) > 200
        confidence = 0.85 if (has_import and has_structure) else 0.5

        print("=" * 50)
        return AgentMessage(
            agent_name=self.name,
            content={"code": code, "script_path": save_path},
            confidence=confidence,
            status="success" if confidence > 0.6 else "needs_retry",
            feedback=None if confidence > 0.6 else "生成的代码可能不完整",
        )

    # ------------------------------------------------------------------
    # 代码修复 (Claude) — 内部自我修复
    # ------------------------------------------------------------------

    def _fix_code(self, original_code: str, error_output: str, attempt: int) -> AgentMessage:
        """分析错误并修复 CST 代码"""
        if not original_code or not error_output:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="缺少原始代码或错误信息",
            )

        prompt = f"""以下 CST Studio Suite Python 脚本运行时出错，请分析错误原因并修复代码。

原始代码:
```python
{original_code}
```

错误输出:
```
{error_output}
```

要求:
1. 仔细分析错误的根本原因
2. 修复代码，确保可以直接运行
3. 只返回修复后的完整 Python 代码（放在 ```python ``` 代码块中）
4. 保持原有建模功能不变，只修复错误

[强制架构规则 - 必须遵守]

脚本由 CST 自带 Python 3.6 执行（cst.interface 可用），必须遵循以下模式:

1. 使用 cst.interface API:
   - import cst; import cst.interface
   - de = cst.interface.DesignEnvironment()
   - mws = de.new_mws()
   - modeler = mws.modeler

2. 所有建模步骤必须通过 modeler.add_to_history(title, vba_command) 添加到 CST 历史树:
   - 每个操作（单位、材料、几何体、边界、端口、求解器设置）都是独立的 add_to_history 调用
   - title 是用户在 CST 历史树中看到的名称
   - vba_command 是 VBA 代码字符串（用 \\n 连接多行）

3. 必须切换求解器类型为频域求解器（CST 默认是 Transient 求解器，不支持 Unit Cell 边界条件）:
   modeler.add_to_history("change solver type", 'ChangeSolverType "HF Frequency Domain"')
   这一步必须在定义边界条件和端口之前执行！

4. 保存使用 mws.save(path)（不要用 COM 的 SaveAs）

5. **本流水线只生成 CST 模型，不运行仿真**:
   - 严禁调用 modeler.run_solver()
   - 严禁加 Python 循环对 sweep_values 反复调用 run_solver()
   - 严禁导出 S 参数（ASCIIExport / SelectTreeItem）— 没有结果可导
   - 修复时如果原代码包含 run_solver / 导出 / 求解循环，请直接删除这些部分
   - 脚本流程应为: 配置参数 → 建几何 → 边界/端口 → FDSolver 设置 → mws.save → de.close()

6. 参数化设计（多比特编码、旋转角度等）的修复策略:
   - 用 StoreParameter 把可变参数注册到 CST 参数表
   - 几何表达式里使用参数名（不要硬编码数值）
   - 只用默认值建一份模型，不要循环跑多个状态
   - 用户会在 CST 里手动配置 sweep 并启动仿真

7. 不要使用:
   - COM 自动化（win32com, comtypes）
   - sys.version_info 检查或版本切换逻辑
   - 任何与 cst.interface 无关的 CST 访问方式
   - FDSolver.Start / ParameterSweep.Start 放进 add_to_history()
   - full_history_rebuild()（CST 2022 Python API 可能不存在）

8. 不要在修复时删除 ChangeSolverType 调用！如果原代码有但你的修复版没有，Unit Cell 设置会失败。
"""

        print(f"\n[Encoding] 代码修复 (第 {attempt} 次, provider: {self._provider_label(self.provider)})...")
        print("=" * 50)

        response = self._chat_with_runtime(
            {"_runtime_context": None, "_runtime_parent_step_id": None},
            provider=self.provider,
            operation="code_fix",
            messages=self._build_messages(
                system_prompt="You are a CST Studio Suite Python scripting expert. "
                              "The script runs under CST's bundled Python 3.6 with cst.interface available. "
                              "All modeling must use modeler.add_to_history() to write into CST's History Tree. "
                              "Fix the code error while preserving the modeling functionality.",
                user_prompt=prompt,
            ),
            stream=True,
        )

        fixed_code = self._extract_code(response.content)
        save_path = str(config.OUTPUT_DIR / f"encoding_fix_v{attempt}.py")
        FileReader.save_txt(save_path, fixed_code)

        has_meaningful_change = fixed_code != original_code
        confidence = 0.75 if has_meaningful_change else 0.3

        print("=" * 50)
        return AgentMessage(
            agent_name=self.name,
            content={"fixed_code": fixed_code, "script_path": save_path},
            confidence=confidence,
            status="success" if has_meaningful_change else "needs_retry",
            feedback=None if has_meaningful_change else "修复后的代码与原始代码相同",
        )

    # ------------------------------------------------------------------
    # 代码执行 — 直接调用 cst_executor
    # ------------------------------------------------------------------

    @staticmethod
    def _run_code(script_path: str) -> AgentMessage:
        """执行 CST Python 脚本"""
        from tools.cst_executor import run_cst_code_handler
        return run_cst_code_handler({"script_path": script_path})

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    @staticmethod
    def _build_final_result(exec_result: AgentMessage, script_path: str, code: str, fix_attempts: int) -> AgentMessage:
        """构建最终成功结果"""
        return AgentMessage(
            agent_name="encoding",
            content={
                "code": code,
                "script_path": script_path,
                "execution": exec_result.content,
                "fix_attempts": fix_attempts,
            },
            confidence=exec_result.confidence,
            status="success",
        )
