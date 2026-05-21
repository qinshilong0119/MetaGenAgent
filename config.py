"""
MetaGenAgent 全局配置文件
定义模型 provider、路由映射、路径常量等
"""

import os
from enum import Enum
from pathlib import Path


# ============================================================
# 基础路径配置
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output_cache"
PROMPT_DIR = BASE_DIR / "reference_materials"


# ============================================================
# 模型 Provider 枚举
# ============================================================

class ModelProvider(Enum):
    """支持的 LLM 服务商"""
    GPT = "gpt"
    GEMINI = "gemini"
    CLAUDE = "claude"


# ============================================================
# 各 Provider 的 API 配置
# 所有 provider 均通过 OpenAI 兼容接口访问
# ============================================================

# GPT（用于文本提取、验证、拓扑分析）
# GPT_API_BASE = os.environ.get("GPT_API_BASE", "http://34.96.214.178:3000/v1")
# GPT_API_KEY = os.environ.get("GPT_API_KEY", "")
# GPT_MODEL = os.environ.get("GPT_MODEL", "gpt-5.5")
GPT_API_BASE = os.environ.get("GPT_API_BASE", "https://api.deepseek.com/v1")
GPT_API_KEY = os.environ.get("GPT_API_KEY", "")
GPT_MODEL = os.environ.get("GPT_MODEL", "deepseek-v4-pro")

# Gemini（用于图片/视觉分析）
# GEMINI_API_BASE = os.environ.get("GEMINI_API_BASE", "http://34.96.214.178:3000/v1")
# GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gpt-5.5")
GEMINI_API_BASE = os.environ.get("GEMINI_API_BASE", "https://dashscope.aliyuncs.com/compatible-mode/v1")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "qwen3.6-plus")
# Claude（用于代码生成和代码修复）
# CLAUDE_API_BASE = os.environ.get("CLAUDE_API_BASE", "http://34.96.214.178:3000/v1")
# CLAUDE_API_KEY = os.environ.get("CLAUDE_API_KEY", "")
# CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-4-6")
CLAUDE_API_BASE = os.environ.get("CLAUDE_API_BASE", "https://dashscope.aliyuncs.com/compatible-mode/v1")
CLAUDE_API_KEY = os.environ.get("CLAUDE_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "qwen3.6-max-preview")


# ============================================================
# 模型路由映射
# 定义每个任务角色使用哪个 provider
# ============================================================

MODEL_ROUTING = {
    "orchestrator": ModelProvider.GPT,       # 编排器（需要 function calling 支持）
    "text_extraction": ModelProvider.GPT,    # 文本参数提取
    "vision": ModelProvider.GEMINI,          # 图像/视觉分析
    "validation": ModelProvider.GPT,         # 参数验证
    "topology": ModelProvider.GPT,           # 拓扑分析
    "code_generation": ModelProvider.CLAUDE, # CST 代码生成
    "code_fix": ModelProvider.CLAUDE,        # CST 代码修复
}


# ============================================================
# LLM 调用参数
# ============================================================

LLM_MAX_RETRIES = int(os.environ.get("LLM_MAX_RETRIES", "2"))
LLM_RETRY_DELAY = float(os.environ.get("LLM_RETRY_DELAY", "2"))
LLM_MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "65536"))
MAX_IMAGE_BYTES = int(os.environ.get("META_GEN_MAX_IMAGE_BYTES", "3500000"))


# ============================================================
# CST 执行环境配置
# ============================================================

# CST 安装根目录
CST_INSTALL_DIR = os.environ.get(
    "CST_INSTALL_DIR",
    r"D:\Program Files (x86)\CST Studio Suite 2022",
)

# CST 自带 Python 3.6 解释器（用于运行 CST 脚本，因为 cst.interface 需要此版本）
CST_PYTHON_EXE = os.environ.get(
    "CST_PYTHON_EXE",
    os.path.join(CST_INSTALL_DIR, "AMD64", "python", "python.exe"),
)

# CST Python 库路径
CST_PYTHON_PATHS = [
    os.path.join(CST_INSTALL_DIR, "AMD64", "python_cst_libraries"),
]

# CST AMD64 目录（DLL 依赖）
CST_AMD64_DIR = os.path.join(CST_INSTALL_DIR, "AMD64")

# CST 脚本执行超时（秒），默认 60 分钟（含仿真时间）
CST_EXEC_TIMEOUT = int(os.environ.get("CST_EXEC_TIMEOUT", "3600"))
NO_EXECUTE = os.environ.get("META_GEN_NO_EXECUTE", "0") == "1"


# ============================================================
# 输入文档和参考材料
# ============================================================

DEFAULT_DOCUMENTS_FOLDER = os.environ.get("META_GEN_DOCUMENTS_FOLDER", "")

CST_BACKGROUND_FILES = [
    {"name": "CST Interface Description", "path": str(PROMPT_DIR / "SrCd_CST_api_interface.txt")},
    {"name": "CST Results Interface", "path": str(PROMPT_DIR / "SrCd_CST_api_results.txt")},
    {"name": "CST EDA Interface", "path": str(PROMPT_DIR / "SrCd_CST_api_eda.txt")},
    {"name": "CST Example Code", "path": str(PROMPT_DIR / "construct_cst.txt")},
    {"name": "CST Example Explanation", "path": str(PROMPT_DIR / "example_call_CST_api_V1.txt")},
    {"name": "CST VBA Syntax", "path": str(PROMPT_DIR / "CST_VBA_CommonCode.txt")},
]
