"""
验证与拓扑分析 Agent（对应论文架构图 c）
合并: 参数验证 + 拓扑分析

使用 GPT 模型完成验证和拓扑分析
内部决策: 验证通过后评估复杂度，复杂结构自动执行拓扑分析
"""

import json

import config
from config import MODEL_ROUTING
from core.protocol import AgentMessage
from utils.file_reader import FileReader
from utils.prompt_templates import PromptTemplates

from .base_agent import BaseAgent


class ValidationTopologyAgent(BaseAgent):
    """
    验证与拓扑分析 Agent。

    内部能力:
    1. 参数验证 — 完整性 + 物理合理性检查
    2. 拓扑分析 — 层结构 + CST 建模步骤

    内部决策 (mode="full"):
    - 验证通过后评估结构复杂度
    - 简单结构 → 跳过拓扑分析
    - 复杂结构 → 自动执行拓扑分析

    Orchestrator 通过 mode 参数控制:
    - mode="full": 验证 + 自动决定是否做拓扑 (默认)
    - mode="validate_only": 仅验证
    - mode="topology_only": 仅拓扑分析
    """

    def __init__(self, provider=None, vision_provider=None):
        super().__init__(
            name="validation_and_topology",
            provider=provider or MODEL_ROUTING["validation"],
        )
        # 拓扑分析有图时改走视觉模型，看清结构再拆解
        self.vision_provider = vision_provider or MODEL_ROUTING["vision"]

    def execute(self, input_data: dict) -> AgentMessage:
        mode = input_data.get("mode", "full")

        if mode == "full":
            return self._validate_and_analyze(input_data)
        elif mode == "validate_only":
            return self._validate(input_data)
        elif mode == "topology_only":
            return self._analyze_topology(input_data)
        else:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback=f"未知 mode: {mode}",
            )

    # ------------------------------------------------------------------
    # mode="full": 验证 → 评估复杂度 → 按需拓扑分析
    # ------------------------------------------------------------------

    def _validate_and_analyze(self, input_data: dict) -> AgentMessage:
        """完整流程: 验证 → 复杂度评估 → 按需拓扑"""
        # 1. 参数验证
        validation_result = self._validate(input_data)

        if validation_result.status == "needs_retry":
            # 验证失败，返回给 Orchestrator 处理（外部循环）
            return validation_result

        if validation_result.is_error:
            return validation_result

        # 2. 验证通过，评估是否需要拓扑分析
        validated_text = validation_result.content
        needs_topology = self._assess_complexity(validated_text)

        if not needs_topology:
            print("  [ValidationTopology] 简单结构，跳过拓扑分析")
            return AgentMessage(
                agent_name=self.name,
                content={
                    "validated_parameters": validated_text,
                    "topology_info": "",
                    "complexity": "simple",
                },
                confidence=validation_result.confidence,
                status="success",
            )

        # 3. 复杂结构，执行拓扑分析（图片可用则走视觉调用）
        print("  [ValidationTopology] 复杂结构，执行拓扑分析...")
        topology_input = {
            "validated_parameters": validated_text,
            "image_path": input_data.get("image_path", ""),
        }
        topology_result = self._analyze_topology(topology_input)

        return AgentMessage(
            agent_name=self.name,
            content={
                "validated_parameters": validated_text,
                "topology_info": topology_result.content,
                "complexity": "complex",
            },
            confidence=min(validation_result.confidence, topology_result.confidence),
            status="success",
        )

    # ------------------------------------------------------------------
    # 参数验证 (GPT)
    # ------------------------------------------------------------------

    def _validate(self, input_data: dict) -> AgentMessage:
        """验证提取参数的完整性和物理合理性"""
        extracted_parameters = input_data.get("extracted_parameters", "")

        if isinstance(extracted_parameters, dict):
            params_str = json.dumps(extracted_parameters, indent=2, ensure_ascii=False)
        else:
            params_str = str(extracted_parameters)

        if not params_str.strip():
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="未提供待验证参数",
            )

        prompt = PromptTemplates.get_parameter_validation_prompt(params_str)
        print(f"\n[ValidationTopology] 参数验证 (provider: {self._provider_label(self.provider)})...")
        print("=" * 50)

        response = self._chat_with_runtime(
            input_data,
            provider=self.provider,
            operation="parameter_validation",
            messages=self._build_messages(
                system_prompt="You are a strict electromagnetic parameter validation expert.",
                user_prompt=prompt,
            ),
            stream=True,
        )

        validation_text = response.content
        feedback = None

        if "VERDICT: PASS" in validation_text:
            status = "success"
            confidence = 0.9
        elif "VERDICT: FAIL" in validation_text:
            status = "needs_retry"
            confidence = 0.3
            feedback = self._extract_issues(validation_text)
        else:
            status = "success"
            confidence = 0.6

        FileReader.save_txt(str(config.OUTPUT_DIR / "validation.md"), validation_text)

        print("=" * 50)
        return AgentMessage(
            agent_name=self.name,
            content=validation_text,
            confidence=confidence,
            status=status,
            feedback=feedback,
        )

    # ------------------------------------------------------------------
    # 拓扑分析 (GPT)
    # ------------------------------------------------------------------

    def _analyze_topology(self, input_data: dict) -> AgentMessage:
        """
        分析单元结构的拓扑信息，生成 CST 建模步骤。
        有 image_path 时走视觉调用让模型直接"看图"分析；否则退回纯文本。
        prompt 强制显式四步推理：对称性 → 独立块数 → 连通关系 → 拆解。
        """
        validated_parameters = input_data.get("validated_parameters", "")
        image_path = input_data.get("image_path", "")

        if not validated_parameters:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="未提供验证通过的参数",
            )

        prompt = self._build_topology_prompt(validated_parameters, has_image=bool(image_path))
        system_prompt = (
            "You are a metamaterial topology analysis expert and CST Studio Suite modeling specialist. "
            "Before producing a construction sequence you MUST first reason explicitly about symmetry, "
            "primitive count, and connectivity. Skipping the reasoning steps is not allowed."
        )

        if image_path:
            print(f"\n[ValidationTopology] 拓扑分析 (vision provider: {self._provider_label(self.vision_provider)})...")
            print("=" * 50)
            response_content = self._vision_with_runtime(
                input_data,
                provider=self.vision_provider,
                operation="topology_analysis_vision",
                prompt=f"{system_prompt}\n\n{prompt}",
                image_path=image_path,
                stream=True,
            )
        else:
            print(f"\n[ValidationTopology] 拓扑分析 (text-only, provider: {self._provider_label(self.provider)})...")
            print("=" * 50)
            response = self._chat_with_runtime(
                input_data,
                provider=self.provider,
                operation="topology_analysis_text",
                messages=self._build_messages(
                    system_prompt=system_prompt,
                    user_prompt=prompt,
                ),
                stream=True,
            )
            response_content = response.content

        FileReader.save_txt(str(config.OUTPUT_DIR / "topology.md"), response_content)

        # 简单置信度评估：检查是否完成了五步推理（有 Step 1/2/3/4/5 的标题）
        reasoning_complete = all(
            f"Step {i}" in response_content or f"step {i}" in response_content.lower()
            for i in (1, 2, 3, 4, 5)
        )
        confidence = 0.9 if (image_path and reasoning_complete) else (0.85 if reasoning_complete else 0.7)

        print("=" * 50)
        return AgentMessage(
            agent_name=self.name,
            content=response_content,
            confidence=confidence,
            status="success",
        )

    @staticmethod
    def _build_topology_prompt(validated_parameters: str, has_image: bool) -> str:
        """生成显式四步推理的拓扑分析 prompt"""
        image_clause = (
            "You are also given the unit-cell figure from the paper. **Look at the image first** before reasoning — "
            "your decomposition must match what is visually present in the figure, not what the parameter list "
            "alone might suggest."
            if has_image else
            "No unit-cell figure is available; rely only on the textual parameter description below. "
            "If you cannot determine a structural detail with confidence, say so explicitly."
        )

        return f"""{image_clause}

[Validated Parameters]
{validated_parameters}

[CRITICAL: Required Reasoning Order]

You MUST output your analysis in the EXACT five-step order below. Do NOT jump to a construction sequence before completing Steps 1–4. The construction sequence (Step 5) is only valid if it is consistent with what you observed in Steps 1–4.

---

## Step 1: Symmetry Analysis

Identify the symmetry of the metal pattern (top layer; repeat for bottom layer if different).
- Rotational symmetry: 4-fold (90°) / 2-fold (180°) / none
- Mirror symmetry: x-axis / y-axis / both / diagonal / none
- Centro-symmetric: yes / no
- Note any chirality or asymmetric features

Why this matters: symmetry tells you whether the unit cell is a single connected blob, a pair of identical blobs, four-fold rotated copies, etc. This directly determines how many primitives you must place and where.

## Step 2: Parameter Relationship Audit (CRITICAL — DO NOT SKIP)

Before drawing anything, **scan the validated parameters and search for arithmetic relations between numerical values**. These relations almost always encode a hidden structural composition that the construction sequence must respect.

For every pair/triple of length parameters, test these patterns (allow ±1% tolerance for rounding):

  Pattern A:  X = k·Y + Z       → "X is composed of k segments of length Y separated by gap Z"
  Pattern B:  X = k·Y           → "X is k copies of Y, OR X is the full version while Y is the half"
  Pattern C:  X = Y + Z         → "X spans both Y and Z back-to-back"
  Pattern D:  X = (Y - Z) / k   → "X is k equal portions of (Y minus Z)"
  Pattern E:  X = Y/2           → "Y is the full extent, X is a half-width / center-to-edge offset"

Output as a checklist. For EVERY relation you discover, state:
  - The arithmetic identity (e.g., "lr = 2·ws + s   →  3.07 = 2·1.535 + 0.35  ✓")
  - The structural interpretation (e.g., "the bar of length lr is split into TWO arms of length ws by a center gap of width s")
  - Which primitives in Step 3 will need to be re-decomposed because of this relation

Then list the constraints you will carry into Steps 3–5:
  - "Because lr = 2·ws + s, the H bar MUST be modeled as two separate arms of length ws separated by gap s — NOT as one continuous bar of length lr."
  - …

If you find NO arithmetic relations after honest checking, write: "No exploitable arithmetic relations found among parameters." Do not omit this step.

This step is the most common failure mode in earlier runs — agents see ws and lr as independent and build the H as a single bar, missing the embedded gap. **Do this audit thoroughly.**

### Step 2b: Parameter Coverage Audit (also mandatory)

After listing arithmetic relations, output a **Parameter Coverage Table**. For EVERY length/width/gap parameter in the validated input:

  | Symbol | Value | What it measures (from boundary_trace if available) | Will be used in Step 5 as |
  |--------|-------|---------------------------------------------------|---------------------------|
  | lr     | 3.07  | length of central H bar                            | y-extent of HTop/HBot     |
  | s      | 0.35  | center break of H bar (from boundary_trace.G1)     | gap between HLeft/HRight  |
  | …      |       |                                                    |                           |

Then state explicitly:
- "All parameters are covered by Step 5 construction." OR
- "Unused parameter: <symbol> — possible reasons: (a) it duplicates another parameter via a Step 2 relation; (b) we are missing a structural feature it describes."

[CRITICAL] Do **not** invent new symbols (e.g. "wh", "t_arm", "w_c") to fill in widths the figure doesn't label. Instead:
- If a feature has no labeled dimension, mark it as `unlabeled_<feature_name>` and flag it as a known gap in extraction.
- The code generator will assign a sensible default later — it is NOT your job to make one up here.

## Step 3: Primitive Count and Inventory

Count the **distinct independent metal regions** in the figure (or in the description if no figure), USING the constraints from Step 2.
- Total independent metal regions: N
- For each region, give a one-line description (shape family, approximate location):
  - Region 1: <description>
  - Region 2: <description>
  - ...

A "region" here means a topologically connected piece of metal. Two pieces touching at a single line are still one region; two pieces with a gap between them are two regions. **If Step 2 revealed a gap-bearing relation (e.g., X = 2·Y + s), the two halves are TWO separate regions, not one.**

If you are uncertain about region count (e.g., the image shows what could be one notched piece OR two close pieces), state both interpretations and pick the one most consistent with Step 2's relations and the parameters.

## Step 4: Connectivity Graph

For each region from Step 3, decompose it into the minimum set of CST primitives (Brick / Cylinder / Sphere) and describe how they combine, RESPECTING the constraints from Step 2:
- Which primitives within a region are merged (Boolean Add)?
- Which primitives are subtracted (holes, slots, gaps)?
- Are any primitives transformed (rotated, mirrored)?

Output as a graph or indented list per region:
  Region 1: <primitive A> ⊕ <primitive B> ⊖ <primitive C>   (means A∪B with C subtracted)
  Region 2: <primitive D>
  ...

Sanity check (state explicitly):
  - Does the total number of merged primitives match what you'd expect for the symmetry from Step 1?
  - Did you respect every relation listed in Step 2? (List each relation and confirm: "lr = 2·ws + s → built as two ws-long arms with s gap ✓")
  - Did every parameter from Step 2b's Coverage Table land on a primitive here? List any parameter that didn't and explain why (redundant via relation / missing feature / etc.).
  - Are there any "hidden" features (vias, embedded pins) that the parameters mention but the figure may not show clearly?

## Step 5: CST Construction Sequence

ONLY after Steps 1–4 are filled in, produce the formal construction sequence the code generator will translate to VBA.

[Part A: Layer Stack Summary]
List all layers from bottom to top with z-coordinate ranges, materials, and shape family. Example:
  Layer 1 (Ground): z=0 to z=t_met, material=Copper, full-period brick
  Layer 2 (Substrate): z=t_met to z=t_met+h_sub, material=FR-4, full-period brick
  Layer 3 (Top metal): z=t_met+h_sub to z=2*t_met+h_sub, material=Copper, complex (see steps)

[Part B: Step-by-step Construction]
For each primitive to create, output one of:
  Step N: [Create] <ShapeType> "<name>" in component "<component>", material "<material>", <dim ranges as parameter expressions>
  Step N: [Boolean] <Add|Subtract|Intersect> "<comp:target>" / "<comp:tool>"
  Step N: [Transform] <Rotate|Mirror|Move> "<comp:name>" with <params>

Use parameter NAMES (not literals) in dimensions wherever the parameter list provides them. The first arg of Add/Subtract is the surviving target; the second is the consumed tool.

[Part C: Modeling Notes]
- Symmetry shortcuts (can we build half and mirror, or build one and rotate copies?)
- Risky details (overlapping bricks, thin layers smaller than expected mesh, Boolean order pitfalls)
- Whether parametric design is implied (multi-bit coding, rotation states) — but do NOT add a sweep loop; the code generator will only build one default state

[Output Discipline]

- Begin with the literal heading "## Step 1: Symmetry Analysis" and proceed in order.
- Do not skip any of the five steps even if the structure looks simple.
- Step 2 is mandatory even if you suspect no relations — write the checklist anyway.
- Step 2b (Parameter Coverage Table) is also mandatory.
- Do not output a CST construction sequence inside Steps 1–4 — only Step 5.
- If a step's answer is "none" or "trivial", say so and move on; do not omit the heading.

[Hard Rule: No Invented Parameters]

In Step 5, every dimension expression MUST come from the validated parameters list (or be `unlabeled_<feature>` flagged in Step 2b). Do NOT introduce a numeric literal like "0.35" or a new symbol like "wh", "w_c", "t_arm" to patch a dimension the figure didn't label. If you absolutely need a placeholder, write `unlabeled_<descriptive_name>` (e.g. `unlabeled_h_bar_width`) and add a final note: "PLACEHOLDER: <name> represents <feature> which is not labeled in the figure; downstream code generator will assign a default."

This rule exists because invented constants silently make models that look complete but mismatch the paper geometry. Surfacing the gap is much more useful than hiding it under a fabricated value.
"""


    # ------------------------------------------------------------------
    # 内部辅助方法
    # ------------------------------------------------------------------

    @staticmethod
    def _assess_complexity(validation_text: str) -> bool:
        """评估结构复杂度，决定是否需要拓扑分析"""
        complexity_keywords = [
            "boolean", "subtract", "intersect", "rotate", "mirror",
            "multi-layer", "multilayer", "stacked", "nested",
            "circular", "cylinder", "ring", "disk", "arc",
            "polygon", "L-shape", "T-shape", "cross", "split",
            "via", "hole", "slot", "notch",
        ]
        text_lower = validation_text.lower()
        matches = sum(1 for kw in complexity_keywords if kw in text_lower)
        # 匹配 2 个以上复杂度关键词认为需要拓扑分析
        return matches >= 2

    @staticmethod
    def _extract_issues(validation_text: str) -> str:
        """从验证结果中提取问题摘要"""
        lines = validation_text.split("\n")
        issues = []
        capturing = False
        for line in lines:
            if "missing" in line.lower() or "problematic" in line.lower() or "problem" in line.lower():
                capturing = True
            elif capturing and line.strip().startswith("-"):
                issues.append(line.strip())
            elif capturing and not line.strip():
                capturing = False
        return "\n".join(issues) if issues else "验证未通过，请查看详细报告"
