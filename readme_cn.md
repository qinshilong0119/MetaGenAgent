# MetaGenAgent：基于多模型协同的超表面单元结构自动建模 Agent 系统

MetaGenAgent 是一个 LLM 驱动的多智能体系统，能够从学术论文（PDF）中自动提取电磁超表面（Metasurface）单元结构的设计参数，生成 CST Studio Suite 全波仿真建模脚本，并通过闭环反馈机制实现自动执行与修复。系统采用异构多模型协作架构，将文本理解、视觉分析、参数验证、代码生成等任务路由到各自最优的大语言模型，由中央编排器（Orchestrator）通过 Plan-Execute-Reflect 智能决策循环动态调度。

**输入**：一篇超表面研究论文（PDF）  
**输出**：可直接运行的 CST 仿真项目（.cst 文件），包含完整几何模型、材料定义、边界条件、端口配置、求解器设置及 S 参数结果

---

## 1. 研究动机与问题定义

### 1.1 背景

电磁超表面（Metasurface）是由亚波长尺度的人工单元结构（meta-atom）周期排列而成的二维平面结构。研究者在设计新型超表面时，通常需要：

1. 阅读参考论文，理解目标单元结构的几何形状和材料组成
2. 手动提取所有设计参数（尺寸、材料介电常数、频率范围等）
3. 在全波仿真软件（如 CST Studio Suite）中逐步建立三维模型
4. 设置边界条件、激励端口、求解器参数
5. 运行仿真并验证结果

这一过程耗时且容易出错，尤其对于复杂结构（含布尔运算、多层叠加、旋转对称的 meta-atom），手动建模的准确性高度依赖工程师的经验。

### 1.2 核心挑战

| 挑战 | 具体表现 |
|------|---------|
| 参数分散 | 设计参数散布在论文正文、表格、图片标注、补充材料中 |
| 隐性几何知识 | 论文往往只给出关键尺寸，省略子特征的位置偏移、角度等"显而易见"的信息 |
| 构造逻辑缺失 | 论文图片展示最终形状，但不说明如何用基本体（长方体、圆柱）+ 布尔运算构建 |
| 仿真设置依赖经验 | 求解器类型、网格精度、端口配置等需要领域专业知识 |
| 代码调试困难 | CST Python API 文档有限，运行时错误信息不够明确 |

### 1.3 目标

设计并实现一个全自动系统：**输入一篇超表面论文 PDF，输出一个可直接运行的 CST Studio Suite 仿真项目（.cst 文件）**，包含完整的几何模型、材料定义、边界条件、端口配置和求解器设置，以及逐参数点的 S 参数仿真结果。

---

## 2. 系统架构

### 2.1 总体架构

MetaGenAgent 采用 **Orchestrator-Workers** 架构模式，由一个 LLM 驱动的中央编排器动态调度多个专家 Agent（Worker）。

```
+------------------------------------------------------------------+
|                    Orchestrator 编排器 (GPT)                        |
|              Plan-Execute-Reflect 智能决策循环                       |
|                                                                    |
|  [系统 Prompt]      [对话上下文]       [累积状态 State]              |
|  (工具清单+         (messages)        (key-value store)            |
|   决策启发规则)                                                     |
|                                                                    |
|  Action 类型: plan | execute | reflect | finish                   |
+----------------------------------+---------------------------------+
                                   |
                                   | JSON action 指令
                                   v
+--------------------------------------------------------------------+
|                         ToolRegistry 工具注册表                       |
|                                                                    |
|  +----------------+  +----------------+  +---------------------+   |
|  | load_documents |  | extract_images |  | extract_text_       |   |
|  | (非 LLM)       |  | (非 LLM)       |  | parameters (GPT)    |   |
|  +----------------+  +----------------+  +---------------------+   |
|                                                                    |
|  +----------------+  +----------------+  +---------------------+   |
|  | extract_visual |  | validate_      |  | re_extract_         |   |
|  | (Gemini)       |  | parameters(GPT)|  | parameters (GPT)    |   |
|  +----------------+  +----------------+  +---------------------+   |
|                                                                    |
|  +----------------+  +----------------+  +---------------------+   |
|  | analyze_       |  | generate_cst_  |  | run_cst_code        |   |
|  | topology (GPT) |  | code (Claude)  |  | (非 LLM, subprocess) |   |
|  +----------------+  +----------------+  +---------------------+   |
|                                                                    |
|  +----------------+                                                |
|  | fix_cst_code   |                                                |
|  | (Claude)       |                                                |
|  +----------------+                                                |
+--------------------------------------------------------------------+
```

### 2.2 异构多模型路由

系统的核心设计原则是 **"任务-模型最优匹配"**：不同子任务具有不同的能力需求，应路由到最擅长该能力的模型。

| 任务角色 | 所需能力 | 选用模型 | 选择依据 |
|---------|---------|---------|---------|
| 编排决策 | 指令遵循、JSON 结构化输出、多轮推理 | GPT | 指令遵循能力强，JSON 输出稳定 |
| 文本参数提取 | 长文本理解、信息抽取、表格解析 | GPT | 长上下文窗口，结构化抽取能力强 |
| 视觉参数提取 | 图像理解、几何测量、比例推断 | Gemini | 多模态原生支持，视觉推理能力优 |
| 参数验证 | 物理知识推理、一致性检查 | GPT | 推理链完整，判断力强 |
| 拓扑分析 | 空间推理、构建序列规划 | GPT | 结构化输出稳定 |
| 代码生成 | 代码生成质量、API 知识、长代码完整性 | Claude | 代码生成能力突出，长输出不截断 |
| 代码修复 | 错误分析、代码理解、精确修改 | Claude | 代码理解和修复能力强 |

路由策略通过 `config.py` 中的 `MODEL_ROUTING` 字典配置，可灵活切换：

```python
MODEL_ROUTING = {
    "orchestrator": ModelProvider.GPT,
    "text_extraction": ModelProvider.GPT,
    "vision": ModelProvider.GEMINI,
    "validation": ModelProvider.GPT,
    "topology": ModelProvider.GPT,
    "code_generation": ModelProvider.CLAUDE,
    "code_fix": ModelProvider.CLAUDE,
}
```

### 2.3 通信协议

所有 Agent 间的通信通过结构化的 `AgentMessage` 协议：

```python
@dataclass
class AgentMessage:
    agent_name: str          # 产生此消息的 Agent
    content: Any             # 结构化结果（dict 或 str）
    confidence: float        # 置信度 0.0~1.0
    status: str              # "success" | "needs_retry" | "error"
    feedback: Optional[str]  # 给上游的反馈信息
    metadata: dict           # 附加元数据（时间戳等）
```

Orchestrator 根据返回的 `confidence` 值和 `status` 字段动态决定下一步操作——是继续推进、重试当前步骤还是切换策略。

### 2.4 Orchestrator 编排器：Plan-Execute-Reflect 决策循环

编排器采用 **Plan-Execute-Reflect** 智能决策循环，LLM 通过 4 种 action 类型自主驱动流程：

```json
{"action": "plan", "plan": {"complexity": "complex", "planned_steps": [...], "skip_reasons": {...}}}
{"action": "execute", "tool": "xxx", "arguments": {...}, "reasoning": "选择此工具的原因"}
{"action": "reflect", "reflection": {"completeness": "...", "strategy_effectiveness": "...", "next_action": "..."}}
{"action": "finish", "summary": "最终总结"}
```

**决策循环流程**：

```
初始化: 系统 Prompt（智能决策指南）+ 用户目标
    |
    v
    LLM 输出 Plan（评估文档类型/复杂度、制定策略、决定跳过哪些步骤）
    |
    v
+-> LLM 选择 Action -------------------------------------------+
|       |                                                       |
|       +-- action: execute                                     |
|       |       -> 执行工具 -> 结果回传 -> 更新 State             |
|       |       -> 关键节点自动注入反思提示 ----------------------+
|       |
|       +-- action: reflect
|       |       -> 评估进展、发现问题、调整策略
|       |       -> 基于反思决定下一步 ---------------------------+
|       |
|       +-- action: finish -> 保存推理轨迹和报告，流程结束
|       |
|       +-- action: plan（策略调整后可重新规划）
|               -> 更新计划 ------------------------------------+
|
+--- 超过 max_iterations -> 强制结束并报告
```

**与固定 Workflow 的本质区别**：

| 维度 | 固定 Workflow | Plan-Execute-Reflect Agent |
|------|-------------|---------------------------|
| 执行路径 | 始终 1->2->3->...->10 | 根据文档内容动态决定（可跳过步骤） |
| 决策依据 | 预设 if-else 规则 | LLM 语义推理 + reasoning 字段解释 |
| 策略调整 | 无 | 反思后可切换策略（如文本优先 -> 视觉优先） |
| 错误处理 | fix -> retry | 反思分析根因（语法错误 vs 架构问题）-> 决定修复还是重新生成 |
| 可解释性 | 无 | 每步附带 reasoning，Plan/Reflect 记录保存到文件 |

**智能决策示例**：

| 场景 | Agent 决策 |
|------|-----------|
| 简单矩形 patch 结构 | 跳过 topology 分析和视觉提取，直接生成代码 |
| 文本提取 confidence > 0.85 | 跳过视觉参数提取 |
| 纯文本文档无图片 | 跳过 extract_images 和 extract_visual |
| 代码失败且是架构性错误 | 不做简单 fix，重新拓扑分析后重新生成 |
| 文本提取质量差（全部 unspecified） | 反思后切换为视觉优先策略 |

**反思触发机制**：系统在三个关键节点自动提示 LLM 进行反思：
1. **文档加载后** — 评估文档类型、图片数量、结构复杂度，确认或调整计划
2. **参数验证后** — 评估参数完整性和置信度，决定代码生成策略
3. **代码执行失败后** — 分析失败根因（语法错误 vs 架构问题），决定修复策略

**防护机制**：
- 连续 2 次 reflect 后注入"请停止反思，执行下一步"
- 连续 4 次 execute 无 reflect 时，注入反思提示
- 兼容旧格式 `{"tool": "xxx", "arguments": {...}}` 自动转换为新 action 格式

**累积状态管理**：Orchestrator 维护一个 `state: dict`，每次工具执行后自动将关键结果写入 state（如 `documents_content`、`image_path`、`cst_script_path`），后续工具调用时从 state 中自动补充缺失参数，避免 LLM 在 JSON 中传递超长文本。

**对话压缩**：当对话总字符数超过 80,000 时，自动压缩历史消息，只保留系统 prompt + 最近 8 轮 + 中间轮次的工具调用摘要。

---

## 3. 工作流程

### 3.1 主流程概览

```
+=====================================================================+
|                     输入: 超表面论文 PDF                                |
+===================================+=================================+
                                    |
          +-------------------------+-------------------------+
          |        Phase 1: 信息获取                            |
          |                                                    |
          |  [load_documents]                                  |
          |    - 读取 PDF 全文 (PyMuPDF)                       |
          |    - 加载 CST API 参考资料                          |
          |                                                    |
          |  [extract_images]                                  |
          |    - 提取 PDF 页面区域图片                          |
          |    - 过滤小图 (<150x150)                           |
          |    - 合并相邻子图                                   |
          |    - Gemini 视觉评分 (0-10 分)                     |
          |    - 选出最佳单元结构图                              |
          +-------------------------+-------------------------+
                                    |
          +-------------------------+-------------------------+
          |        Phase 2: 多模态参数提取                       |
          |                                                    |
          |  [extract_text_parameters] (GPT)                   |
          |    - 从文本提取几何/材料/仿真参数                    |
          |    - 输出结构化 JSON                                |
          |                                                    |
          |  [extract_visual_parameters] (Gemini)              |
          |    - 多模态分析最佳结构图                            |
          |    - 推断缺失位置参数                                |
          |    - 输出 construction_sequence                     |
          |    - 标注推断值: source = image_estimated            |
          +-------------------------+-------------------------+
                                    |
          +-------------------------+-------------------------+
          |        Phase 3: 验证与分析                           |
          |                                                    |
          |  [validate_parameters] (GPT)                       |
          |    - 完整性 + 物理合理性 + 一致性验证                |
          |    - 参数来源标注 (text_explicit vs image_estimated) |
          |    +-- PASS --> 继续                                |
          |    +-- FAIL --> [re_extract_parameters] (最多 3 轮)  |
          |                                                    |
          |  [analyze_topology] (GPT)                          |
          |    - 层叠顺序 + Z 坐标范围                          |
          |    - CST 构造步骤 (基本体 + 布尔运算)               |
          |    - 建模注意事项                                   |
          +-------------------------+-------------------------+
                                    |
          +-------------------------+-------------------------+
          |        Phase 4: 代码生成与执行                       |
          |                                                    |
          |  [generate_cst_code] (Claude)                      |
          |    - 完整 CST Python 脚本                          |
          |    - 参数扫描循环 (Python 控制)                      |
          |    - 逐点 S 参数导出                                |
          |                                                    |
          |  [run_cst_code] (CST Python 3.6, subprocess)       |
          |    +-- 成功 --> FINISH                              |
          |    +-- 失败 --> [fix_cst_code] (Claude, 最多 3 轮)  |
          +-------------------------+-------------------------+
                                    |
+=====================================================================+
|  输出: .cst 项目 + results/ S 参数文件 + 执行报告 + 推理轨迹          |
+=====================================================================+
```

### 3.2 Phase 1：文档加载与图片提取

**文档加载**（`load_documents_handler`）：
- 递归读取目标目录下所有 PDF（使用 PyMuPDF 全文提取）和 TXT 文件
- 同时加载 CST API 参考资料（VBA 语法、接口说明、示例代码）作为背景知识

**图片提取与评分**（`extract_images_handler`）：
1. 使用 PyMuPDF 从 PDF 中定位所有嵌入图片的页面区域
2. 过滤小图片（< 150x150 像素），排除 logo、公式截图等
3. 合并相邻图片区域（距离 < 50px 的矩形聚类），避免把一个 Figure 的子图拆成碎片
4. 使用 `page.get_pixmap(clip=rect, matrix=2.0)` 渲染，保留文字标注和矢量图层
5. 逐张送入 Gemini 视觉模型评分（0-10 分），选出包含最多建模信息的图片

### 3.3 Phase 2：多模态参数提取

**文本参数提取**（`ParameterExtractionAgent`，GPT）：
- 从论文全文中提取：几何参数（周期、层厚、图案尺寸）、材料参数（介电常数、损耗角正切）、仿真设置参数（频率范围、边界条件）
- 输出结构化 JSON，按层（geometry_layer_1, layer_2, ...）组织

**视觉参数提取**（`VisualUnderstandingAgent`，Gemini）：
- 对最佳结构图进行多模态分析，补充文本中可能遗漏的信息
- **构造序列输出**（`construction_sequence`）：将图中的复杂形状分解为 CST 基本体 + 布尔运算步骤
- **缺失参数推断**：当图中可见某特征的位置但论文未给出精确数值时，通过视觉比例分析估算，并标注来源

```json
{
  "inferred_parameters": {
    "small_circle_offset_x": {
      "value": "4.2",
      "unit": "mm",
      "source": "image_estimated",
      "confidence": 0.6,
      "reasoning": "两个小圆心距离圆盘中心约 70% 半径处，R=6mm -> offset 约 4.2mm"
    }
  }
}
```

### 3.4 Phase 3：验证与拓扑分析

**参数验证**（`ParameterValidationAgent`，GPT）：

验证维度：
- **完整性**：关键参数（频率、周期、层厚、材料）是否齐全
- **合理性**：数值是否在物理可接受范围（epsilon_r: 1~100，tan_delta: 0.0001~0.1）
- **一致性**：参数间是否矛盾（如层厚之和超过总高度）
- **可建模性**：参数组合是否支持有效的 CST 建模

验证输出包含：
- `VERDICT: PASS / FAIL`：决定是否触发重提取
- 参数来源标注：明确区分 `text_explicit`（论文明确给出）和 `image_estimated`（视觉推断）参数
- 推断参数警告：在最终报告中专门列出所有由视觉模型估算的参数值，提示用户手动核实

**反馈重提取**（`ReExtractionAgent`，GPT）：
- 当验证返回 FAIL 时自动触发
- 将验证反馈（"缺少基板厚度"、"介电常数超出合理范围"）注入增强 prompt
- 引导模型重新检查文档，补充或修正问题参数
- 最多重提取 3 轮

**拓扑分析**（`TopologyAnalysisAgent`，GPT）：

输出结构化的 CST 建模指令序列，分三部分：

```
[Part 1: Layer Stack Summary]
逐层列出 Z 坐标范围、材料、形状

[Part 2: Construction Steps]
Step 1: [Create] Cylinder "base_disk", material "Copper", radius R, z: h to h+t
Step 2: [Create] Brick "center_strip", material "Copper", x: -L/2 to L/2
Step 3: [Boolean] Add "Metal:center_strip" into "Metal:base_disk"
Step 4: [Create] Cylinder "hole_1", radius r, center (-offset, 0)
Step 5: [Boolean] Subtract "Metal:hole_1" from "Metal:base_disk"

[Part 3: Modeling Notes]
对称性、布尔运算顺序注意事项、参数扫描需求
```

### 3.5 Phase 4：代码生成与自动执行

**代码生成**（`CSTCodeGenerationAgent`，Claude）：

输入：验证通过的参数 + 拓扑分析结果 + CST API 参考资料

生成的脚本遵循严格的架构规则：
```python
import cst; import cst.interface

de = cst.interface.DesignEnvironment()
mws = de.new_mws()
modeler = mws.modeler

# 所有建模步骤通过 modeler.add_to_history(title, vba_command)
modeler.add_to_history("define units", vba_string)
modeler.add_to_history("change solver type", 'ChangeSolverType "HF Frequency Domain"')
modeler.add_to_history("create substrate", vba_brick_block)
modeler.add_to_history("create metal pattern", vba_cylinder_block)
modeler.add_to_history("boolean subtract", 'Solid.Subtract "comp:target", "comp:tool"')
# ...

# 单次求解：modeler.run_solver()
# 参数扫描：Python 控制循环（见下文）
```

支持的建模能力：
- 基本形体：Brick（长方体）、Cylinder（圆柱）、Sphere（球）、Polygon Extrude（多边形拉伸）
- 布尔运算：Solid.Add（合并）、Solid.Subtract（裁剪）、Solid.Intersect（相交）
- 变换操作：Rotate（旋转）、Mirror（镜像）、Move（平移）
- 参数扫描：Python 循环控制的多状态扫描

**参数扫描执行**（Python 控制循环）：

对于编码超表面等需要扫描多组参数的设计，系统生成 Python 循环而非依赖 CST 内置 ParameterSweep（因为 `ParameterSweep.Start` 和 `FDSolver.Start` 一样属于 action 命令，不能在 `add_to_history` 或 `run_solver` 中调用）：

```python
sweep_values = [0, 22.5, 45, 67.5, 90, 112.5, 135, 157.5]

for i, val in enumerate(sweep_values):
    # A: 更新 CST 参数表中的参数值
    modeler.add_to_history("StoreParameter: phi=%s" % val,
                           'StoreParameter "phi", "%s"' % val)

    # B: 运行求解器（CST 自动检测参数变化，执行参数化重建后求解）
    modeler.run_solver()

    # C: 导出本次 S 参数（重要！下次 run_solver 会覆盖上一次的结果）
    export_vba = '\n'.join([
        'SelectTreeItem "1D Results\S-Parameters\SZmax(1),Zmax(1)"',
        'With ASCIIExport',
        '    .Reset',
        '    .FileName "results/S_params_phi_%s.txt"' % val,
        '    .Execute',
        'End With',
    ])
    modeler.add_to_history("export S-params phi=%s" % val, export_vba)

    # D: 保存项目（防止数据丢失）
    mws.save(PROJECT_PATH)
```

关键技术细节：
- `StoreParameter` 更新 CST 全局参数表，`run_solver()` 自动检测参数变化并执行参数化重建（仅重建依赖变更参数的几何体）
- 每次 `run_solver()` 会**覆盖**上一次的仿真结果，因此必须在下一次求解前导出 S 参数
- 几何尺寸必须使用参数表达式（如 `.Angle "0", "0", "phi"`），不能用硬编码数值
- 导出失败时自动 fallback 为按参数值另存项目文件（如 `project_phi_45.cst`）

**代码执行**（`run_cst_code_handler`）：
- 使用 CST Studio Suite 2022 内置的 Python 3.6 解释器（`cst.interface` 仅在此环境可用）
- 自动注入 CST Python 库路径和 DLL 依赖到环境变量
- 安全限制：只允许执行 `output_cache/` 目录下的脚本
- 超时保护：默认 60 分钟

**代码修复**（`CSTCodeFixAgent`，Claude）：
- 接收原始代码 + 完整的 stderr 错误信息
- 分析错误根因并生成修复后的完整代码
- 包含强制规则保护（如不得删除 `ChangeSolverType` 调用、不得将求解器启动放入 `add_to_history`、参数扫描必须用 Python 循环）
- 修复后自动重新执行，最多 3 轮

### 3.6 闭环反馈机制

系统包含两个关键反馈回路：

**回路 1：参数验证闭环**
```
extract_parameters -------> validate_parameters
       ^                           |
       |                      FAIL + 具体反馈
       |                      ("缺少基板厚度"
       |                       "介电常数超出范围")
       |                           v
       +---------- re_extract_parameters
                   (带反馈信息重提取)
```

**回路 2：代码执行闭环**
```
generate_cst_code -------> run_cst_code
       ^                         |
       |                   ERROR + stderr
       |                         v
       |               Orchestrator 反思:
       |               语法错误 -> fix_cst_code
       |               架构错误 -> 重新 topology + 重新生成
       |                         |
       +------------ fix_cst_code
                     (分析错误并修复)
```

两个回路均由 Orchestrator 的 LLM 推理驱动，而非硬编码条件判断。

---

## 4. 关键技术设计

### 4.1 统一 LLM 客户端

所有模型调用通过统一的 `LLMClient` 类，底层均使用 OpenAI SDK 兼容接口：

```python
class LLMClient:
    def chat(self, provider: ModelProvider, messages, stream, ...) -> ChatResponse
    def vision(self, provider: ModelProvider, prompt, image_path, ...) -> str
```

优势：
- 任意 LLM 代理服务（支持 OpenAI 格式）均可接入
- 模型切换只需修改配置，不改代码
- 内置重试机制（指数退避）和图片自动压缩

### 4.2 图片提取与预处理

核心改进：使用 **页面区域渲染** 替代传统的 **嵌入图片提取**。

| 方式 | 原理 | 问题 |
|------|------|------|
| `doc.extract_image(xref)` | 提取 PDF 中嵌入的原始位图 | 丢失文字标注（W、L、P 等参数标记） |
| `page.get_pixmap(clip=rect)` | 渲染页面指定区域 | 保留所有图层（文字、矢量、位图） |

同时实现了：
- **小图过滤**：< 150x150 像素的图片（logo、公式、图标）直接跳过
- **子图合并**：基于矩形距离的贪心聚类算法，将同一 Figure 的 (a)(b)(c) 子图合并为单张完整图片
- **路径安全**：截断长文件名（<= 50 字符），避免 Windows MAX_PATH 260 字符限制

### 4.3 构造序列（Construction Sequence）

解决 "论文图片只展示最终形状，不说明如何构建" 的问题。

视觉模型和拓扑分析模型被要求输出 **逐步 CST 建模指令**：

```
Step 1: [Create] Cylinder -- 基本圆盘
Step 2: [Create] Brick -- 中心矩形条
Step 3: [Boolean] Add -- 合并矩形条到圆盘
Step 4: [Create] Cylinder -- 小圆孔 1
Step 5: [Boolean] Subtract -- 从圆盘中挖去小圆孔
Step 6: [Transform] Rotate -- 整体旋转 45 度
```

代码生成 Agent 根据此序列直接转译为 VBA + `add_to_history` 调用。

### 4.4 缺失参数视觉推断与来源追踪

学术论文经常省略"显而易见"的位置参数。系统通过视觉模型进行比例推断：

1. Gemini 识别图中未标注的特征（如小圆的位置）
2. 利用已知标注尺寸作为参照，通过视觉比例估算未知值
3. 所有推断值标注 `"source": "image_estimated"` + 推断依据
4. 验证报告和最终报告中明确列出这些近似值，提示用户手动核实

### 4.5 CST 仿真执行环境

```
+--------------------------------------------------+
|  MetaGenAgent (系统 Python 3.10+)                  |
|                                                    |
|  生成脚本 -> output_cache/xxx/03_code_generation.py |
|  调用: subprocess.run([CST_PYTHON_EXE, script])    |
|  环境注入: PYTHONPATH + PATH (DLL)                  |
+------------------------+-------------------------+
                         |
                         v
+--------------------------------------------------+
|  CST Python 3.6 解释器                              |
|  (CST Studio Suite 2022/AMD64/python/)             |
|                                                    |
|  import cst.interface                              |
|  modeler.add_to_history(title, vba) -> 写入历史树   |
|  modeler.run_solver()               -> 启动求解器   |
|  mws.save(path)                     -> 保存项目     |
+--------------------------------------------------+
```

关键约束：
- CST 2022 的 `cst.interface` 仅支持其内置 Python 3.6
- 所有建模操作必须通过 `modeler.add_to_history()` 写入 CST 历史树
- 求解器启动必须用 `modeler.run_solver()`，不能放在 `add_to_history()` 中（Structure Macro 限制）
- 参数扫描必须用 Python 循环控制（`ParameterSweep.Start` 同属 action 命令，不能从 Python API 调用）
- 每次 `run_solver()` 覆盖上一次结果，必须在下一次求解前导出 S 参数
- 单元结构仿真必须切换到频域求解器（`ChangeSolverType "HF Frequency Domain"`），默认的瞬态求解器不支持 Unit Cell 边界条件

### 4.6 JSON 解析容错

LLM 输出的 JSON 常带有多余的尾部花括号。系统实现了基于 **花括号计数** 的鲁棒解析器：

```python
def _extract_json_by_brace_counting(self, text):
    # 从第一个 { 开始，逐字符计数 { 和 } 的嵌套深度
    # 正确处理字符串字面量和转义字符
    # 当深度回到 0 时截取子串，忽略后续多余的 }
```

支持的容错场景：
- 正常 JSON（直接解析）
- 多 1-2 个尾部 `}`（花括号计数截取）
- 嵌套 plan/reflect 格式（正确处理内层 JSON）
- 旧格式兼容（`{"tool": "xxx"}` 自动转为 `{"action": "execute", "tool": "xxx"}`）

---

## 5. 项目结构

```
MetaGenAgent/
|-- main_agent_system.py            # 主入口：参数解析、工具注册、启动 Orchestrator
|-- config.py                       # 全局配置：模型路由、API 密钥、路径常量
|-- llm_client.py                   # 统一 LLM 客户端（GPT/Gemini/Claude 通过 OpenAI 兼容接口）
|
|-- core/                           # Agent 框架核心层
|   |-- protocol.py                 # AgentMessage + ToolDefinition 数据协议
|   |-- registry.py                 # ToolRegistry 工具注册表
|   +-- orchestrator.py             # Orchestrator 编排器（Plan-Execute-Reflect 循环）
|
|-- agents/                         # 专家 Agent 实现层
|   |-- base_agent.py               # Agent 基类（统一接口、消息构建、JSON/代码提取）
|   |-- parameter_agent.py          # 文本参数提取 Agent (GPT)
|   |-- visual_understanding_agent.py  # 视觉参数提取 Agent (Gemini)
|   |-- validation_agent.py         # 参数验证 Agent (GPT)
|   |-- topology_agent.py           # 拓扑分析 Agent (GPT)
|   |-- code_agent.py               # CST 代码生成 Agent (Claude)
|   |-- code_fix_agent.py           # 代码修复 Agent (Claude)
|   |-- re_extraction_agent.py      # 反馈重提取 Agent (GPT)
|   +-- document_loader.py          # 文档/图像加载 Handler（非 LLM）
|
|-- tools/                          # 非 LLM 工具
|   +-- cst_executor.py             # CST 脚本执行器（subprocess + 环境注入）
|
|-- utils/                          # 工具函数库
|   |-- file_reader.py              # 文件 I/O（PDF 读取、TXT 保存）
|   |-- image_extractor.py          # PDF 图片提取（区域渲染 + 子图合并 + 评分）
|   +-- prompt_templates.py         # Prompt 模板（参数提取/验证/代码生成）
|
|-- docs/                           # 文档
|   +-- paper_figures.md            # 论文图表 Mermaid 源码（8 张）
|
|-- reference_materials/            # CST API 参考资料（VBA 语法、接口文档）
|-- output_cache/                   # 运行输出目录（每次运行生成独立子目录）
+-- requirements.txt                # Python 依赖
```

---

## 6. 输出产物

每次运行在 `output_cache/{文档名}_{时间戳}/` 下生成：

| 文件 | 内容 | 阶段 |
|------|------|------|
| `00_agent_reasoning.txt` | Agent 规划、反思、决策推理全记录 | 全程 |
| `00_input_documents.txt` | 合并后的论文全文 + CST 背景资料 | Phase 1 |
| `savePicture/` | 提取的所有图片 + `best_image/` 最佳图片 | Phase 1 |
| `01_parameter_extraction_raw.txt` | 文本参数提取原始输出 | Phase 2 |
| `01_parameter_extraction_structured.json` | 结构化 JSON 参数 | Phase 2 |
| `01_parameter_extraction_visual.txt` | 视觉参数提取 + 推断参数 | Phase 2 |
| `01_parameter_re_extraction_round_N.txt` | 第 N 轮重提取结果 | Phase 3 |
| `02_parameter_validation.txt` | 验证报告（含推断参数来源标注） | Phase 3 |
| `02_topology_analysis.txt` | 拓扑分析 + CST 建模指令序列 | Phase 3 |
| `03_code_generation.py` | 生成的 CST Python 脚本 | Phase 4 |
| `03_code_generation_fixed_vN.py` | 第 N 次修复后的脚本 | Phase 4 |
| `*.cst` | CST 仿真项目文件 | Phase 4 |
| `results/` | 逐参数点导出的 S 参数文件 | Phase 4 |
| `99_final_report.txt` | 执行报告（含推断参数警告） | 最终 |

---

## 7. 快速开始

### 7.1 环境要求

- Python 3.9+（系统运行环境）
- CST Studio Suite 2022（仿真执行环境，可选）
- 可访问的 LLM API（GPT、Gemini、Claude，均通过 OpenAI 兼容接口）

### 7.2 安装

```bash
pip install -r requirements.txt
```

主要依赖：`openai`、`PyMuPDF`、`Pillow`、`httpx`

### 7.3 配置

编辑 `config.py` 或设置环境变量：

```bash
# LLM API 配置（三个 Provider，均使用 OpenAI 兼容接口）
export GPT_API_BASE="https://your-endpoint/v1"
export GPT_API_KEY="your-key"
export GPT_MODEL="gpt-4o"

export GEMINI_API_BASE="https://your-endpoint/v1"
export GEMINI_API_KEY="your-key"
export GEMINI_MODEL="gemini-2.0-flash"

export CLAUDE_API_BASE="https://your-endpoint/v1"
export CLAUDE_API_KEY="your-key"
export CLAUDE_MODEL="claude-sonnet-4-20250514"

# CST 路径（如需自动执行仿真）
export CST_INSTALL_DIR="D:\Program Files (x86)\CST Studio Suite 2022"
```

### 7.4 运行

```bash
# 处理单个 PDF 文件
python main_agent_system.py ./papers/metasurface_paper.pdf

# 处理整个文档目录
python main_agent_system.py ./papers/

# 只生成代码不执行（无 CST 环境时）
python main_agent_system.py ./papers/metasurface_paper.pdf --no-execute

# 设置最大迭代次数
python main_agent_system.py ./papers/ --max-iterations 30

# 设置 CST 执行超时（秒）
python main_agent_system.py ./papers/paper.pdf --timeout 7200
```

---

## 8. 与现有方法的比较

| 维度 | 传统手动建模 | 固定流水线 (Workflow) | MetaGenAgent |
|------|------------|---------------------|--------------|
| 控制流 | 人工逐步操作 | 固定 N 步顺序执行 | Plan-Execute-Reflect 自主决策 |
| 决策能力 | 人工判断 | 预设 if-else | LLM 语义推理 + reasoning |
| 步骤选择 | 人工取舍 | 全部执行 | 动态跳过不必要步骤 |
| 参数来源 | 人工阅读论文 | 单一文本提取 | 文本 + 视觉多模态融合 |
| 缺失参数 | 凭经验猜测 | 标记缺失，中止 | 视觉模型推断 + 来源标注 |
| 复杂结构 | 手动分解构建 | 只支持简单形体 | 构造序列 + 布尔运算链 |
| 参数扫描 | 手动修改参数逐次运行 | 不支持或固定配置 | Python 循环自动扫描 + 逐点导出 |
| 错误处理 | 人工排查修复 | 无/简单重试 | 反思分析根因 -> 修复或重新生成 |
| 策略调整 | 人工切换 | 无 | 反思后自动切换策略 |
| 可解释性 | 依赖人 | 无 | Plan/Reflect/Reasoning 全记录 |
| 模型使用 | 无 | 单一模型 | 异构多模型最优路由 |
| 人工干预 | 全程 | 参数输入 + 错误处理 | 仅最终验证（推断参数核实） |

---

## 9. 局限性与未来工作

### 当前局限

1. **视觉推断精度有限**：Gemini 对复杂结构的位置估算仍有较大误差（+/-10-20%），需要人工微调
2. **CST API 覆盖有限**：当前主要支持 Brick、Cylinder 和基本布尔运算，对曲面、参数化曲线等复杂几何支持不足
3. **单论文假设**：系统假设一篇论文只描述一种单元结构，多结构对比类论文需要人工指定目标
4. **仿真结果验证**：系统只确保代码能运行，不自动对比仿真结果（S 参数）与论文数据
5. **CST 版本依赖**：当前仅支持 CST Studio Suite 2022 的 Python 3.6 接口

### 未来方向

1. **仿真结果闭环**：增加结果提取 Agent，自动对比 S 参数曲线与论文数据，偏差过大时调整参数重新仿真
2. **跨论文知识积累**：建立已验证结构的知识库，相似结构可复用经验参数
3. **交互式修正**：支持用户在可视化界面上直接拖拽调整推断参数
4. **更多仿真软件**：扩展到 HFSS、COMSOL 等其他全波仿真平台

---

## 10. Token 消耗估计

单次完整运行（无重试）的典型消耗：

| Agent | 模型 | 输入 tokens | 输出 tokens | 约成本 (USD) |
|-------|------|------------|------------|-------------|
| Orchestrator (全程) | GPT | ~40,000 | ~5,000 | $0.30 |
| 文本参数提取 | GPT | ~20,000 | ~3,000 | $0.15 |
| 视觉参数提取 | Gemini | ~5,000 + 图片 | ~3,000 | $0.05 |
| 图片评估 (N 张) | Gemini | ~1,000 x N | ~200 x N | $0.01 x N |
| 参数验证 | GPT | ~10,000 | ~3,000 | $0.10 |
| 拓扑分析 | GPT | ~10,000 | ~5,000 | $0.12 |
| 代码生成 | Claude | ~30,000 | ~10,000 | $0.60 |
| 代码修复 (若触发) | Claude | ~15,000 | ~8,000 | $0.45 |
| **总计** | -- | ~130,000 | ~37,000 | **~$1.8-2.5** |

包含重试时单次运行约 $2.0-3.5。

---

## 11. 论文图表

论文所需的系统架构图、流程图等 Mermaid 源码见 [`docs/paper_figures.md`](docs/paper_figures.md)，包含 8 张图：

1. 系统总体架构图
2. Plan-Execute-Reflect 决策循环图
3. 完整流水线详细流程图
4. 多模型路由策略图
5. 反馈闭环详细图
6. CST 执行环境图
7. 参数扫描执行流程图
8. 智能决策场景对比图

可在 https://mermaid.live 粘贴渲染为 SVG/PNG。

---

## 12. 许可证

[待定]
