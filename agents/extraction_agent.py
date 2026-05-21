"""
多模态参数提取 Agent（对应论文架构图 b）
合并: 文本提取 + 视觉提取 + 图像评分 + 反馈重提取

使用 GPT 做文本提取，Gemini 做视觉分析和图像评分
"""

import json
import os
import re
import shutil

import config
from config import MODEL_ROUTING
from core.protocol import AgentMessage
from utils.file_reader import FileReader
from utils.image_extractor import ImageExtractor
from utils.prompt_templates import PromptTemplates

from .base_agent import BaseAgent


class MultimodalExtractionAgent(BaseAgent):
    """
    多模态参数提取 Agent。

    内部能力:
    1. 图像评分 — 从 PDF 提取图片，Gemini 评分选最佳
    2. 文本提取 — GPT 从文档文本提取参数
    3. 视觉提取 — Gemini 从图片提取参数
    4. 反馈重提取 — GPT 带反馈信息重新提取

    Orchestrator 通过 mode 参数控制:
    - mode="full": 完整流程 (图像评分 → 文本提取 → 视觉提取 → 合并)
    - mode="text_only": 仅文本提取
    - mode="visual_only": 仅视觉提取
    - mode="re_extract": 带反馈的重提取
    """

    def __init__(self, provider=None, vision_provider=None):
        super().__init__(
            name="multimodal_extraction",
            provider=provider or MODEL_ROUTING["text_extraction"],
        )
        self.vision_provider = vision_provider or MODEL_ROUTING["vision"]

    def execute(self, input_data: dict) -> AgentMessage:
        mode = input_data.get("mode", "full")

        if mode == "full":
            return self._full_extraction(input_data)
        elif mode == "text_only":
            return self._extract_text(input_data)
        elif mode == "visual_only":
            return self._extract_visual(input_data)
        elif mode == "re_extract":
            return self._re_extract(input_data)
        else:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback=f"未知 mode: {mode}",
            )

    # ------------------------------------------------------------------
    # mode="full": 完整多模态提取流程
    # ------------------------------------------------------------------

    def _full_extraction(self, input_data: dict) -> AgentMessage:
        """图像评分（单张最佳）→ 文本提取 → 视觉提取 → 合并"""
        documents_content = input_data.get("documents_content", "")
        documents_folder = input_data.get("documents_folder", "")

        # 1. 文本参数提取
        text_result = None
        if documents_content:
            text_result = self._extract_text(input_data)
            print(f"  文本提取完成: confidence={text_result.confidence:.2f}")

        # 2. 图像评分 + 视觉提取
        visual_result = None
        image_path = input_data.get("image_path", "")
        # LLM 有时会捏造 image_path（如 "1.pdf_page_3.png"），实际并不存在。
        # 如果传进来的路径不是真实文件，就当它没传，走 _score_images 兜底。
        if image_path and not os.path.isfile(image_path):
            print(f"[MultimodalExtraction] LLM 传入的 image_path 不存在: {image_path!r}，回退到自动选图")
            image_path = ""

        if not image_path and documents_folder:
            # 没有提供有效图片路径，从 PDF 中提取并评分选最佳
            score_result = self._score_images(documents_folder)
            # 注意：_score_images 现在永远兜底返回至少一张（除非真没有任何图片），
            # 不再因为评分 <3 静默跳过视觉
            if score_result.content.get("image_path"):
                image_path = score_result.content["image_path"]

        if image_path:
            visual_input = {
                "image_path": image_path,
                "context_text": input_data.get("context_text", ""),
            }
            visual_result = self._extract_visual(visual_input)
            print(f"  视觉提取完成: confidence={visual_result.confidence:.2f}")

        # 3. 合并结果
        if text_result is None and visual_result is None:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="文本和视觉提取均未执行，请检查输入参数",
            )

        combined_content = {}
        combined_confidence = 0.0

        if text_result and text_result.content:
            combined_content["text_extraction"] = text_result.content
            combined_confidence = max(combined_confidence, text_result.confidence)

        if visual_result and visual_result.content:
            combined_content["visual_extraction"] = visual_result.content
            combined_confidence = max(combined_confidence, visual_result.confidence)

        if image_path:
            combined_content["image_path"] = image_path

        return AgentMessage(
            agent_name=self.name,
            content=combined_content,
            confidence=combined_confidence,
            status="success" if combined_confidence >= 0.5 else "needs_retry",
        )

    # ------------------------------------------------------------------
    # mode="text_only": 文本参数提取 (GPT)
    # ------------------------------------------------------------------

    def _extract_text(self, input_data: dict) -> AgentMessage:
        """从文档文本中提取参数"""
        documents_content = input_data.get("documents_content", "")
        if not documents_content:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="未提供文档内容",
            )

        prompt = PromptTemplates.get_parameter_txt_prompt(documents_content)
        print(f"\n[MultimodalExtraction] 文本参数提取 (provider: {self._provider_label(self.provider)})...")
        print("=" * 50)

        response = self._chat_with_runtime(
            input_data,
            provider=self.provider,
            operation="text_extraction",
            messages=self._build_messages(
                system_prompt="You are a professional electromagnetic simulation parameter extraction expert.",
                user_prompt=prompt,
            ),
            stream=True,
        )

        parsed = self._parse_json_response(response.content)
        content = parsed if parsed else response.content
        confidence = 0.85 if parsed else 0.5

        FileReader.save_txt(str(config.OUTPUT_DIR / "multimodal_extraction_text.md"), response.content)
        if parsed:
            FileReader.save_txt(
                str(config.OUTPUT_DIR / "multimodal_extraction_text.json"),
                json.dumps(parsed, indent=2, ensure_ascii=False),
            )

        print("=" * 50)
        return AgentMessage(
            agent_name=self.name,
            content=content,
            confidence=confidence,
            status="success" if parsed else "needs_retry",
        )

    # ------------------------------------------------------------------
    # mode="visual_only": 视觉参数提取 (Gemini)
    # ------------------------------------------------------------------

    def _extract_visual(self, input_data: dict) -> AgentMessage:
        """从图像中提取参数"""
        image_path = input_data.get("image_path", "")
        context_text = input_data.get("context_text", "")

        if not image_path:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="未提供图片路径",
            )

        prompt = PromptTemplates.get_multimodal_image_analysis_prompt()
        if context_text:
            prompt = f"{prompt}\n\nAdditional text context:\n{context_text}"

        print(f"\n[MultimodalExtraction] 视觉参数提取 (provider: {self._provider_label(self.vision_provider)})...")
        print("=" * 50)

        response_text = self._vision_with_runtime(
            input_data,
            provider=self.vision_provider,
            operation="vision_extraction",
            prompt=prompt,
            image_path=image_path,
            stream=True,
        )

        parsed = self._parse_json_response(response_text)
        content = parsed if parsed else response_text
        confidence = 0.80 if parsed else 0.4

        FileReader.save_txt(str(config.OUTPUT_DIR / "multimodal_extraction_visual.md"), response_text)
        if parsed:
            FileReader.save_txt(
                str(config.OUTPUT_DIR / "multimodal_extraction_visual.json"),
                json.dumps(parsed, indent=2, ensure_ascii=False),
            )

        print("=" * 50)
        return AgentMessage(
            agent_name=self.name,
            content=content,
            confidence=confidence,
            status="success" if parsed else "needs_retry",
        )

    # ------------------------------------------------------------------
    # 图像评分 (Gemini) — 内部使用，不单独暴露给 Orchestrator
    # ------------------------------------------------------------------

    def _score_images(self, documents_folder: str) -> AgentMessage:
        """
        从 PDF 中提取图片并用 Gemini 评分选最佳一张。
        与旧版相比，去掉了 score < 3 的硬阈值——只要至少有一张图被打分成功，
        就返回最高分那张，避免视觉提取被静默跳过。
        """
        if not documents_folder or not os.path.exists(documents_folder):
            return AgentMessage(
                agent_name=self.name,
                content={"image_path": "", "context_text": ""},
                confidence=0.0,
                status="error",
                feedback=f"PDF 目录不存在: {documents_folder}",
            )

        save_dir = os.path.join(documents_folder, "savePicture")
        os.makedirs(save_dir, exist_ok=True)

        pdf_files = [name for name in os.listdir(documents_folder) if name.lower().endswith(".pdf")]
        if not pdf_files:
            return AgentMessage(
                agent_name=self.name,
                content={"image_path": "", "context_text": ""},
                confidence=0.3,
                status="needs_retry",
                feedback="目录中未找到 PDF 文件",
            )

        print(f"找到 {len(pdf_files)} 个 PDF 文件，开始提取图片...")

        all_images_info = []
        for pdf_file in pdf_files:
            pdf_path = os.path.join(documents_folder, pdf_file)
            print(f"  处理: {pdf_file}")
            try:
                images_info = ImageExtractor.extract_images_from_pdf(pdf_path, save_dir=save_dir)
                all_images_info.extend(images_info)
                print(f"    提取了 {len(images_info)} 张图片")
            except Exception as exc:
                print(f"  处理失败: {exc}")

        if not all_images_info:
            return AgentMessage(
                agent_name=self.name,
                content={"image_path": "", "context_text": ""},
                confidence=0.2,
                status="needs_retry",
                feedback="未能从 PDF 中提取任何图片",
            )

        print(f"\n总共提取了 {len(all_images_info)} 张图片，开始使用 Gemini 视觉模型评估...")

        evaluation_prompt = """请评估这张图片是否包含电磁超表面单元结构的建模信息。

评估标准（按重要性排序）：
1. 是否显示了超表面单元的几何结构（金属图案、基板层、尺寸标注）
2. 是否包含结构参数标注（长度、宽度、厚度、周期等）
3. 是否显示了单元的剖面图或三维视图
4. 图片清晰度和信息完整性

请用 0-10 分评分，并简要说明理由。

输出格式：
分数: X
理由: [一句话说明]"""

        best_image = None
        best_score = -1
        best_reason = ""

        for idx, img_info in enumerate(all_images_info):
            img_path = img_info["path"]
            print(f"  [{idx+1}/{len(all_images_info)}] 评估: {os.path.basename(img_path)}", end=" ")

            try:
                response = self._vision_with_runtime(
                    {},
                    provider=self.vision_provider,
                    operation="vision_image_scoring",
                    prompt=evaluation_prompt,
                    image_path=img_path,
                    stream=False,
                )

                score = -1
                reason = ""
                for line in response.split("\n"):
                    if "分数" in line or "score" in line.lower():
                        match = re.search(r"(\d+(?:\.\d+)?)", line)
                        if match:
                            score = float(match.group(1))
                    if "理由" in line or "reason" in line.lower():
                        reason = line.split(":", 1)[-1].strip()

                print(f"→ 分数: {score}")
                if score > best_score:
                    best_score = score
                    best_image = img_info
                    best_reason = reason

            except Exception as exc:
                print(f"→ 评估失败: {exc}")
                continue

        # 不再因为评分 <3 静默跳过——只要有候选图就返回最高分那张
        if best_image is None:
            return AgentMessage(
                agent_name=self.name,
                content={"image_path": "", "context_text": ""},
                confidence=0.2,
                status="needs_retry",
                feedback="所有图片评分均失败，无候选图",
            )

        best_image_dir = os.path.join(save_dir, "best_image")
        os.makedirs(best_image_dir, exist_ok=True)
        best_filename = os.path.basename(best_image["path"])
        best_path = os.path.join(best_image_dir, best_filename)
        shutil.copy2(best_image["path"], best_path)

        print(f"\n最佳图片: {best_filename}")
        print(f"  分数: {best_score}/10")
        print(f"  理由: {best_reason}")
        print(f"  保存路径: {best_path}")

        return AgentMessage(
            agent_name=self.name,
            content={
                "image_path": best_path,
                "context_text": best_image.get("context_text", ""),
                "gemini_score": best_score,
                "gemini_reason": best_reason,
            },
            confidence=min(0.9, best_score / 10.0) if best_score >= 0 else 0.3,
            status="success",
        )

    # ------------------------------------------------------------------
    # mode="re_extract": 反馈驱动的重提取 (GPT)
    # ------------------------------------------------------------------

    def _re_extract(self, input_data: dict) -> AgentMessage:
        """带反馈的重新提取 — Orchestrator 验证失败后重新派发"""
        documents_content = input_data.get("documents_content", "")
        previous_result = input_data.get("previous_result", "")
        feedback = input_data.get("feedback", "")
        round_number = input_data.get("round_number", 1)

        if not documents_content:
            return AgentMessage(
                agent_name=self.name,
                content="",
                confidence=0.0,
                status="error",
                feedback="未提供文档内容，无法重新提取",
            )

        base_prompt = PromptTemplates.get_parameter_txt_prompt(documents_content)
        enhanced_prompt = f"""{base_prompt}

=== 重要补充信息 ===

上一次提取的结果如下:
{previous_result}

验证反馈（请针对这些问题重新提取和修正）:
{feedback}

请根据反馈信息，重新检查文档并补充/修正参数。确保结果完整且物理合理。
"""

        print(f"\n[MultimodalExtraction] 第 {round_number} 轮重提取 (provider: {self._provider_label(self.provider)})...")
        print("=" * 50)

        response = self._chat_with_runtime(
            input_data,
            provider=self.provider,
            operation="text_re_extraction",
            messages=self._build_messages(
                system_prompt="You are a professional electromagnetic simulation parameter extraction expert. "
                              "Pay special attention to the feedback and correct/supplement the missing parameters.",
                user_prompt=enhanced_prompt,
            ),
            stream=True,
        )

        parsed = self._parse_json_response(response.content)
        content = parsed if parsed else response.content
        confidence = 0.80 if parsed else 0.45

        FileReader.save_txt(
            str(config.OUTPUT_DIR / f"multimodal_extraction_re_round_{round_number}.md"),
            response.content,
        )

        print("=" * 50)
        return AgentMessage(
            agent_name=self.name,
            content=content,
            confidence=confidence,
            status="success" if parsed else "needs_retry",
        )
