"""
CST 代码执行器
使用 CST 自带 Python 3.6 运行生成的 CST 脚本，确保 cst.interface 可用
"""

import os
import subprocess

import config
from config import (
    CST_AMD64_DIR,
    CST_EXEC_TIMEOUT,
    CST_PYTHON_EXE,
    CST_PYTHON_PATHS,
)
from core.protocol import AgentMessage


def run_cst_code_handler(input_data: dict) -> AgentMessage:
    """
    使用 CST 自带 Python 执行 CST 脚本。

    input_data:
        script_path: str - 要执行的 Python 脚本路径

    执行策略:
        - 优先使用 CST 自带 Python 3.6（保证 cst.interface 可用）
        - 自动注入 CST_PYTHON_PATHS 到 PYTHONPATH
        - 自动注入 CST AMD64 目录到 PATH（DLL 依赖）

    安全限制:
        - 只允许执行 output_cache/ 目录下的脚本
        - 超时保护（默认 60 分钟）
    """
    script_path = input_data.get("script_path", "")

    if not script_path:
        return AgentMessage(
            agent_name="run_cst_code",
            content="",
            confidence=0.0,
            status="error",
            feedback="未提供脚本路径",
        )

    # 安全检查：只执行 output_cache 目录下的脚本
    abs_script = os.path.abspath(script_path)
    abs_output = os.path.abspath(str(config.OUTPUT_DIR))
    if not abs_script.startswith(abs_output):
        return AgentMessage(
            agent_name="run_cst_code",
            content="",
            confidence=0.0,
            status="error",
            feedback="安全限制：只允许执行 %s 目录下的脚本" % config.OUTPUT_DIR,
        )

    if not os.path.exists(script_path):
        return AgentMessage(
            agent_name="run_cst_code",
            content="",
            confidence=0.0,
            status="error",
            feedback="脚本文件不存在: %s" % script_path,
        )

    # 选择 Python 解释器：优先 CST 自带 Python
    python_exe = _find_cst_python()

    # 构建环境变量
    env = os.environ.copy()
    # 注入 CST Python 库路径
    cst_pypath = os.pathsep.join(p for p in CST_PYTHON_PATHS if os.path.exists(p))
    if cst_pypath:
        env["PYTHONPATH"] = cst_pypath + os.pathsep + env.get("PYTHONPATH", "")
    # 注入 CST AMD64 到 PATH（_cst_interface.pyd 依赖的 DLL）
    if os.path.isdir(CST_AMD64_DIR):
        env["PATH"] = CST_AMD64_DIR + os.pathsep + env.get("PATH", "")
    # 标记已由执行器启动（脚本内无需再做版本检查）
    env["CST_RELAUNCHED"] = "1"

    print("\n正在执行 CST 脚本: %s" % script_path)
    print("Python 解释器: %s" % python_exe)
    print("超时设置: %d 秒" % CST_EXEC_TIMEOUT)
    print("=" * 50)

    try:
        result = subprocess.run(
            [python_exe, abs_script],
            capture_output=True,
            text=True,
            timeout=CST_EXEC_TIMEOUT,
            env=env,
            cwd=str(config.OUTPUT_DIR),
        )

        stdout_text = result.stdout or ""
        stderr_text = result.stderr or ""

        if stdout_text:
            print("[stdout]\n%s" % stdout_text[:3000])
        if stderr_text:
            print("[stderr]\n%s" % stderr_text[:3000])

        if result.returncode == 0:
            print("脚本执行成功!")
            print("=" * 50)
            return AgentMessage(
                agent_name="run_cst_code",
                content={
                    "stdout": stdout_text,
                    "stderr": stderr_text,
                    "returncode": 0,
                    "script_path": script_path,
                    "python_exe": python_exe,
                },
                confidence=1.0,
                status="success",
            )
        else:
            print("脚本执行失败 (exit code: %d)" % result.returncode)
            print("=" * 50)
            error_summary = stderr_text[-2000:] if len(stderr_text) > 2000 else stderr_text
            return AgentMessage(
                agent_name="run_cst_code",
                content={
                    "stdout": stdout_text,
                    "stderr": stderr_text,
                    "returncode": result.returncode,
                    "script_path": script_path,
                    "python_exe": python_exe,
                },
                confidence=0.0,
                status="error",
                feedback="脚本退出码 %d:\n%s" % (result.returncode, error_summary),
            )

    except subprocess.TimeoutExpired:
        print("脚本执行超时 (%d 秒)" % CST_EXEC_TIMEOUT)
        print("=" * 50)
        return AgentMessage(
            agent_name="run_cst_code",
            content={"returncode": -1, "script_path": script_path},
            confidence=0.0,
            status="error",
            feedback="脚本执行超时（超过 %d 秒），可能是仿真计算耗时较长" % CST_EXEC_TIMEOUT,
        )

    except Exception as exc:
        print("脚本执行异常: %s" % exc)
        print("=" * 50)
        return AgentMessage(
            agent_name="run_cst_code",
            content="",
            confidence=0.0,
            status="error",
            feedback="执行异常: %s" % str(exc),
        )


def _find_cst_python() -> str:
    """
    查找可用的 Python 解释器，优先使用 CST 自带 Python。
    CST 2022 自带 Python 3.6，cst.interface 只能在此版本下加载。
    """
    if os.path.isfile(CST_PYTHON_EXE):
        return CST_PYTHON_EXE

    # 备用搜索：扫描 CST 安装目录
    for base in [r"D:\Program Files (x86)", r"C:\Program Files (x86)",
                 r"D:\Program Files", r"C:\Program Files"]:
        if not os.path.isdir(base):
            continue
        try:
            for name in os.listdir(base):
                if name.lower().startswith("cst studio suite"):
                    candidate = os.path.join(base, name, "AMD64", "python", "python.exe")
                    if os.path.isfile(candidate):
                        return candidate
        except OSError:
            pass

    # 找不到 CST Python，回退到系统 Python（COM 模式兜底）
    print("[WARNING] CST Python not found, falling back to system python")
    return "python"
