"""
MetaGenAgent 主入口
初始化 LLM 客户端、注册所有工具、启动 Orchestrator 编排器

用法:
    python main_agent_system.py <pdf文件或文档目录>
    python main_agent_system.py                       # 使用环境变量 META_GEN_DOCUMENTS_FOLDER

示例:
    python main_agent_system.py ./papers/metasurface.pdf   # 单文件，跑一次
    python main_agent_system.py ./papers/                  # 文件夹，遍历每个 PDF/TXT 各跑一次
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

import config
from config import CST_EXEC_TIMEOUT, DEFAULT_DOCUMENTS_FOLDER, MODEL_ROUTING

from agents import (
    EncodingAgent,
    MultimodalExtractionAgent,
    ValidationTopologyAgent,
)
from core import Orchestrator, ToolRegistry
from core.protocol import ToolDefinition
from llm_client import LLMClient
from tools.document_loader import load_documents_handler


def build_tool_registry(routing: dict | None = None) -> ToolRegistry:
    """
    注册所有可用工具/Agent。
    1 个 Tool (load_documents) + 3 个 Agent (extraction, validation_topology, encoding)
    """
    registry = ToolRegistry()
    routing = routing or {}

    # ---- Tool: 文档加载（纯 I/O，无 LLM）----

    registry.register(ToolDefinition(
        name="load_documents",
        description="加载技术文档（PDF/TXT）和 CST 背景参考资料。这是第一步，必须先调用。",
        parameters={
            "type": "object",
            "properties": {
                "documents_folder": {
                    "type": "string",
                    "description": "文档目录路径",
                },
            },
            "required": ["documents_folder"],
        },
        handler=load_documents_handler,
        handler_type="tool",
    ))

    # ---- Agent: 多模态参数提取 (GPT + Gemini) ----

    registry.register(ToolDefinition(
        name="multimodal_extraction",
        description=(
            "多模态参数提取：从文档文本和图片中提取超表面几何、材料、仿真参数。"
            "支持 mode: full(图像评分+文本+视觉提取) / text_only / visual_only / re_extract(带反馈重提取)。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["full", "text_only", "visual_only", "re_extract"],
                    "description": "提取模式: full=完整流程, text_only=仅文本, visual_only=仅视觉, re_extract=反馈重提取",
                },
                "documents_folder": {
                    "type": "string",
                    "description": "PDF 文件所在目录（full 模式用于图像提取）",
                },
                "documents_content": {
                    "type": "string",
                    "description": "技术文档的全文内容",
                },
                "image_path": {
                    "type": "string",
                    "description": "图片文件路径（visual_only 模式需要）",
                },
                "feedback": {
                    "type": "string",
                    "description": "验证失败的反馈信息（re_extract 模式需要）",
                },
                "previous_result": {
                    "type": "string",
                    "description": "上一次提取结果（re_extract 模式需要）",
                },
            },
            "required": [],
        },
        handler=MultimodalExtractionAgent(
            provider=routing.get("text_extraction", MODEL_ROUTING["text_extraction"]),
            vision_provider=routing.get("vision", MODEL_ROUTING["vision"]),
        ),
        provider=routing.get("text_extraction", MODEL_ROUTING["text_extraction"]),
        handler_type="agent",
    ))

    # ---- Agent: 验证与拓扑分析 (GPT) ----

    registry.register(ToolDefinition(
        name="validation_and_topology",
        description=(
            "验证提取参数的完整性和物理合理性，对复杂结构自动执行拓扑分析。"
            "拓扑分析在有 image_path 时改走视觉模型，先看图再分析对称性/连通性/原语数量后再产出建模序列。"
            "验证失败返回 needs_retry + feedback，由 Orchestrator 决定是否重新提取。"
            "支持 mode: full(验证+按需拓扑) / validate_only / topology_only。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["full", "validate_only", "topology_only"],
                    "description": "分析模式: full=验证+按需拓扑, validate_only=仅验证, topology_only=仅拓扑",
                },
                "extracted_parameters": {
                    "type": "string",
                    "description": "待验证的参数（JSON 字符串或文本描述）",
                },
                "validated_parameters": {
                    "type": "string",
                    "description": "验证通过的参数（topology_only 模式需要）",
                },
                "image_path": {
                    "type": "string",
                    "description": "单元结构图片路径（拓扑分析有图时启用视觉推理；通常由系统自动注入）",
                },
            },
            "required": [],
        },
        handler=ValidationTopologyAgent(
            provider=routing.get("validation", MODEL_ROUTING["validation"]),
            vision_provider=routing.get("vision", MODEL_ROUTING["vision"]),
        ),
        provider=routing.get("validation", MODEL_ROUTING["validation"]),
        handler_type="agent",
    ))

    # ---- Agent: 编码（代码生成 + 执行 + 自我修复）(Claude) ----

    registry.register(ToolDefinition(
        name="encoding",
        description=(
            "生成 CST Python 建模脚本，自动执行并在出错时自我修复（内部最多重试 3 次）。"
            "返回最终执行结果。mode: full(生成+执行+修复) / generate_only(仅生成)。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["full", "generate_only"],
                    "description": "编码模式: full=生成+执行+自动修复, generate_only=仅生成代码",
                },
                "validated_parameters": {
                    "type": "string",
                    "description": "验证通过的参数",
                },
                "cst_background": {
                    "type": "string",
                    "description": "CST API 参考资料",
                },
                "topology_info": {
                    "type": "string",
                    "description": "拓扑分析结果",
                },
                "reference_code": {
                    "type": "string",
                    "description": "CST 参考代码示例",
                },
            },
            "required": ["validated_parameters"],
        },
        handler=EncodingAgent(
            provider=routing.get("code_generation", MODEL_ROUTING["code_generation"]),
        ),
        provider=routing.get("code_generation", MODEL_ROUTING["code_generation"]),
        handler_type="agent",
    ))

    return registry


SUPPORTED_DOC_EXTS = (".pdf", ".txt")


def _stage_single_file(file_path: str) -> str:
    """把单个 PDF/TXT 复制到临时工作目录，返回该目录路径（document_loader 处理目录）"""
    work_dir = str(config.OUTPUT_DIR / "_input_documents")
    # 清空再复制，避免上一轮残留文件被一起读入
    if os.path.isdir(work_dir):
        shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir, exist_ok=True)
    dest = os.path.join(work_dir, os.path.basename(file_path))
    shutil.copy2(file_path, dest)
    return work_dir


def collect_inputs(input_path: str) -> list[str]:
    """
    展开用户输入：
    - 文件 → [该文件路径]
    - 目录 → 目录下所有 PDF/TXT 文件列表（按文件名排序）
    """
    input_path = os.path.abspath(input_path)

    if os.path.isfile(input_path):
        ext = os.path.splitext(input_path)[1].lower()
        if ext not in SUPPORTED_DOC_EXTS:
            print(f"错误: 不支持的文件格式 '{ext}'，仅支持 .pdf 和 .txt")
            return []
        return [input_path]

    if os.path.isdir(input_path):
        files = []
        for name in sorted(os.listdir(input_path)):
            full = os.path.join(input_path, name)
            if os.path.isfile(full) and os.path.splitext(name)[1].lower() in SUPPORTED_DOC_EXTS:
                files.append(full)
        if not files:
            print(f"错误: 目录中未找到 PDF/TXT 文件: {input_path}")
        return files

    print(f"错误: 路径不存在: {input_path}")
    return []


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description="MetaGenAgent - 超表面单元结构自动建模系统",
        epilog="示例:\n"
               "  python main_agent_system.py ./papers/metasurface.pdf\n"
               "  python main_agent_system.py ./papers/\n"
               "  python main_agent_system.py  (使用环境变量 META_GEN_DOCUMENTS_FOLDER)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=None,
        help="输入 PDF/TXT 文件路径或包含文档的目录路径",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        help=f"CST 脚本执行超时（秒），默认 {CST_EXEC_TIMEOUT}",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=25,
        help="Orchestrator 最大迭代次数，默认 25",
    )
    parser.add_argument(
        "--no-execute",
        action="store_true",
        help="只生成代码，不自动执行 CST 脚本",
    )
    return parser.parse_args()


def run_one(file_path: str, client: LLMClient, args) -> dict:
    """
    针对单个输入文件跑一轮完整流程。
    - 创建独立输出目录
    - 把全局 config.OUTPUT_DIR 切换到该目录
    - 计时并把耗时透传给 Orchestrator
    """
    file_name = os.path.basename(file_path)
    run_name = os.path.splitext(file_name)[0]
    if len(run_name) > 50:
        run_name = run_name[:50]

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_output = Path(__file__).resolve().parent / "output_cache"
    run_dir = base_output / f"{run_name}_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=True)

    config.OUTPUT_DIR = run_dir

    print("\n" + "#" * 60)
    print(f"# 处理文件: {file_name}")
    print(f"# 输出目录: {run_dir}")
    print("#" * 60)

    documents_folder = _stage_single_file(file_path)

    registry = build_tool_registry()
    orchestrator = Orchestrator(
        client=client,
        registry=registry,
        max_iterations=args.max_iterations,
    )

    start_ts = time.time()
    start_iso = datetime.now().isoformat(timespec="seconds")

    try:
        result = orchestrator.run(
            documents_folder=documents_folder,
            run_metadata={
                "input_file": file_path,
                "start_time": start_iso,
                "start_ts": start_ts,
            },
        )
    except Exception as exc:
        elapsed = time.time() - start_ts
        print(f"\n[错误] {file_name} 运行失败: {exc}")
        print(f"耗时: {elapsed:.1f} 秒")
        return {"input_file": file_path, "elapsed": elapsed, "error": str(exc)}

    elapsed = time.time() - start_ts
    print(f"\n本轮耗时: {elapsed:.1f} 秒 ({elapsed/60:.2f} 分钟)")

    if result.get("cst_script_path"):
        print(f"CST 脚本: {result['cst_script_path']}")
    print(f"执行报告: {config.OUTPUT_DIR / 'final_report.txt'}")

    return {"input_file": file_path, "elapsed": elapsed, "output_dir": str(run_dir)}


def main():
    """主入口：初始化所有组件并启动编排器"""

    args = parse_args()

    # 确定输入：优先命令行参数，其次环境变量
    if args.input:
        input_path = os.path.abspath(args.input)
    else:
        input_path = DEFAULT_DOCUMENTS_FOLDER

    if not input_path:
        print(
            "错误: 未指定输入文档。\n\n"
            "用法:\n"
            "  python main_agent_system.py <pdf文件或文档目录>\n"
            "  python main_agent_system.py                       # 使用环境变量\n\n"
            "示例:\n"
            "  python main_agent_system.py ./papers/metasurface.pdf  # 单文件\n"
            "  python main_agent_system.py ./papers/                 # 文件夹，遍历每个文件\n\n"
            "或设置环境变量:\n"
            "  export META_GEN_DOCUMENTS_FOLDER=/path/to/your/documents"
        )
        sys.exit(1)

    files = collect_inputs(input_path)
    if not files:
        sys.exit(1)

    # 应用超时覆盖
    if args.timeout:
        config.CST_EXEC_TIMEOUT = args.timeout

    if args.no_execute:
        print("模式: 仅生成代码（不自动执行）")
        config.NO_EXECUTE = True
    else:
        config.NO_EXECUTE = getattr(config, "NO_EXECUTE", False)

    print("初始化 MetaGenAgent...")
    client = LLMClient()

    if len(files) == 1:
        print(f"单文件模式: {files[0]}")
    else:
        print(f"批量模式: 检测到 {len(files)} 个文件，将依次处理")
        for idx, f in enumerate(files, 1):
            print(f"  [{idx}] {os.path.basename(f)}")

    summaries = []
    batch_start = time.time()

    for idx, file_path in enumerate(files, 1):
        if len(files) > 1:
            print(f"\n========== [{idx}/{len(files)}] ==========")
        summary = run_one(file_path, client, args)
        summaries.append(summary)

    if len(files) > 1:
        total = time.time() - batch_start
        print("\n" + "=" * 60)
        print("  批量处理完成")
        print("=" * 60)
        for s in summaries:
            name = os.path.basename(s["input_file"])
            if "error" in s:
                print(f"  [失败] {name}  ({s['elapsed']:.1f}s)  {s['error']}")
            else:
                print(f"  [完成] {name}  ({s['elapsed']:.1f}s)  → {s['output_dir']}")
        print(f"\n  总耗时: {total:.1f} 秒 ({total/60:.2f} 分钟)")


if __name__ == "__main__":
    main()
