"""
文档加载工具（纯文件 I/O，无 LLM 调用）
封装文件读取逻辑，作为 Orchestrator 可调用的工具
"""

import os

import config
from config import CST_BACKGROUND_FILES
from core.protocol import AgentMessage
from utils.file_reader import FileReader


def load_documents_handler(input_data: dict) -> AgentMessage:
    """
    加载技术文档内容（PDF + TXT）。

    input_data:
        documents_folder: str - 文档所在目录路径
    """
    documents_folder = input_data.get("documents_folder", "")
    if not documents_folder or not os.path.exists(documents_folder):
        return AgentMessage(
            agent_name="load_documents",
            content="",
            confidence=0.0,
            status="error",
            feedback=f"文档目录不存在: {documents_folder}",
        )

    # 读取所有文档内容
    documents_content = FileReader.read_documents_folder(documents_folder)

    # 读取 CST 背景资料
    cst_background = ""
    reference_code = ""
    for file_info in CST_BACKGROUND_FILES:
        content = FileReader.read_txt(file_info["path"])
        if content:
            cst_background += f"\n\n--- {file_info['name']} ---\n{content}"
        if file_info["name"] == "CST Example Code":
            reference_code = content if content else ""

    # 保存合并内容供后续参考
    combined = f"Technical document content:\n{documents_content}\n\nCST background:\n{cst_background}"
    FileReader.save_txt(str(config.OUTPUT_DIR / "input_documents.md"), combined)

    if not documents_content:
        return AgentMessage(
            agent_name="load_documents",
            content={"documents_content": "", "cst_background": cst_background, "reference_code": reference_code},
            confidence=0.3,
            status="needs_retry",
            feedback="文档目录为空或无法读取",
        )

    return AgentMessage(
        agent_name="load_documents",
        content={
            "documents_content": documents_content,
            "cst_background": cst_background,
            "reference_code": reference_code,
        },
        confidence=1.0,
        status="success",
    )
