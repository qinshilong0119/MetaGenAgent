# MetaGen Examples

## 安装

```bash
python -m pip install -r requirements.txt
```

或者：

```bash
python -m pip install -e .
```

说明：
- `PyMuPDF` 提供 `fitz` 模块。
- `Pillow` 用于图片压缩与处理。
- `openai` + `httpx` 用于 OpenAI-compatible provider 调用。

## 查看 CLI

```bash
python -m metagen --help
python -m metagen run --help
```

## 运行 mock demo

```bash
export MOCK_API_BASE=https://mock.local/v1
export MOCK_API_KEY=mock-key
python -m metagen run -c examples/mock_demo/config.success.yaml
```

说明：`config.success.yaml` 默认使用 `run.mode: mock`。

## 运行 mock failure demo

```bash
export MOCK_API_BASE=https://mock.local/v1
export MOCK_API_KEY=mock-key
python -m metagen run -c examples/mock_demo/config.failure.yaml
```

## 运行 metasurface_cst 示例任务

```bash
export GPT_API_BASE=...
export GPT_API_KEY=...
export GEMINI_API_BASE=...
export GEMINI_API_KEY=...
export CLAUDE_API_BASE=...
export CLAUDE_API_KEY=...
python -m metagen run -c examples/metasurface_cst/config.example.yaml
```

说明：当前示例配置默认使用 `run.mode: dry_run`，会跑真实 Agent/LLM 链路，但跳过外部执行副作用。

## 兼容入口

```bash
python main_agent_system.py ./examples/input_assets/shizi.pdf
```

## TODO

- 已支持通过 `provider_refs` 为各 role 独立绑定 provider。
- 后续阶段继续把 legacy agent/orchestrator 对旧全局配置的剩余依赖逐步迁出。
