# MetaGenAgent

MetaGenAgent 是一个从**领域型多 Agent 研究原型**逐步演进为**更成熟的 Agent Runtime** 的项目。

它最早聚焦于一个真实且不太好做的任务：从超表面论文中自动提取结构参数，分析几何拓扑，并生成 CST 建模脚本。随着项目复杂度增加，当前重点已经不再只是“把论文转成代码”，而是把这套系统逐步收敛成一个具备 **CLI、配置、provider routing、registry、可观测性、mock/dry_run 验收能力** 的 Agent Runtime。

## TL;DR

- 这不是一个单纯的 prompt demo，而是一个 **Orchestrator + Specialist Agents + Runtime** 的多 Agent 系统
- 当前最推荐的验收入口是：
  - `python -m metagen run -c examples/metasurface_cst/config.dry_run.mock.yaml`
- 当前最稳定的能力重点不是“真实 CST 执行”，而是：
  - `CLI + YAML`
  - `mock / dry_run / real`
  - role-specific provider routing
  - registry
  - `events / trace / state / artifacts / errors`
- 当前项目已经适合用来展示：
  - 如何把一个研究型 Agent 原型，渐进重构为更成熟的 Agent Runtime

## English Summary

MetaGenAgent started as a domain-specific multi-agent system for extracting metasurface design parameters from research papers and generating CST modeling scripts. It is now evolving into a more mature Agent Runtime with a unified CLI, YAML-based configuration, role-specific provider routing, structured observability, and mock/dry-run validation flows.

If you only want one command to understand the current state of the project, run:

```bash
python -m metagen run -c examples/metasurface_cst/config.dry_run.mock.yaml
```

This executes the real `metasurface_cst` workflow nodes under a runtime-native `dry_run` path, while skipping real CST execution and using mock providers for reproducible validation.

如果你是第一次进入这个仓库，可以先把它理解成两层：

- 一层是**真实领域 workflow**：`metasurface_cst`
- 一层是**runtime 外壳**：`metagen/`

当前最稳定、最推荐的 GitHub 验收方式是运行：

```bash
python -m metagen run -c examples/metasurface_cst/config.dry_run.mock.yaml
```

这条命令会走真实 `metasurface_cst` workflow 节点，但不依赖真实 LLM，也不会执行真实 CST。

## 这个项目在做什么

最初的问题定义是：

> 输入一篇超表面研究论文，自动提取其中的结构参数和仿真设置，生成可用于 CST Studio Suite 的建模脚本。

这个问题并不适合简单的一次性 prompt 调用，原因包括：

- 参数分散在正文、表格、图像和标注中
- 论文往往只给部分尺寸，不完整描述构造逻辑
- 结构图展示的是最终形状，但不说明如何拆成可建模 primitive
- 代码生成后还可能遇到执行失败和修复问题

因此项目最初采用了一个 `Orchestrator + 多专家 Agent + Tools` 的方式，把问题拆成：

- 文档加载
- 多模态参数提取
- 参数验证与拓扑分析
- 代码生成
- 外部执行与修复

而现在，这套系统正在进一步工程化，目标是让它不仅“能跑”，还要：

- 能通过统一 CLI 运行
- 能通过 YAML 显式配置依赖
- 能为不同 role 独立路由 provider
- 能产出结构化 trace / events / state / artifacts / errors
- 能在没有真实外部依赖的情况下做 mock/dry_run 验收

## 当前定位

这个仓库现在不是一个“已经完全平台化”的 Agent Framework，也不是一个简单的 prompt demo。更准确的定位是：

- 一个有真实业务背景的多 Agent 系统样本
- 一个正在持续工程化的 Agent Runtime 雏形
- 一个展示“如何把研究原型渐进重构为可配置、可观测、可验收系统”的项目

如果你是面试官、协作者或仓库访客，当前最值得关注的不是模型效果本身，而是这些工程化能力：

- `CLI + YAML` 统一入口
- `mock / dry_run / real` 三种运行模式
- role-specific provider routing
- workflow / agent / tool / provider registry
- 结构化 `events / trace / state / artifacts / errors`
- 真实 workflow 的 runtime-native `dry_run` 验收链路

## 架构概览

### 1. 真实 workflow 层

当前最核心的真实 workflow 是 `metasurface_cst`。

它在 `dry_run` 模式下已经可以通过 runtime-native 方式走到这些节点：

1. `load_documents`
2. `multimodal_extraction`
3. `validation_and_topology`
4. `encoding(generate_only)`

说明：

- `dry_run` 会走真实 workflow 节点
- 会记录标准化 agent/tool/provider 事件
- 会生成完整 run 目录
- 会跳过 `CST executor` 这类外部副作用步骤

### 2. Runtime 层

`metagen/` 目录是当前新增的 runtime 外壳，负责统一运行入口和观测体系，而不是承载领域逻辑。

核心组件包括：

- `RuntimeRunner`
- `ExecutionContext`
- `RuntimeState`
- `ArtifactManager`
- `TraceLogger`
- `EventWriter`

这些组件负责：

- 读取配置
- 解析 provider
- 创建标准 run 目录
- 统一调用 workflow / agent / tool
- 记录事件树、trace、状态快照、错误上下文和 artifacts

### 3. Provider 路由

不同 role 可以通过 `provider_refs` 独立绑定 provider，而不是共享一个固定全局模型槽位。

例如：

- `orchestrator`
- `text_extraction`
- `vision`
- `validation`
- `topology`
- `code_generation`
- `code_fix`

当前支持的 provider 类型：

- `openai_compatible`
- `mock`

### 4. 运行模式

当前支持三种运行模式：

- `mock`
  - 用于纯 runtime 验收
  - 不依赖真实模型或外部执行环境
- `dry_run`
  - 走真实 workflow / agent / tool 节点
  - 跳过外部副作用执行，例如 CST executor
- `real`
  - 保留完整真实链路
  - 当前仍部分依赖 legacy orchestrator 路径

## 架构图

```mermaid
flowchart TD
    A["CLI / YAML Config"] --> B["RuntimeRunner"]
    B --> C["ExecutionContext"]
    B --> D["WorkflowRegistry"]
    B --> E["ProviderRegistry"]

    D --> F["Workflow: metasurface_cst"]
    D --> G["Workflow: mock_demo"]

    F --> H["Tool: load_documents"]
    F --> I["Agent: multimodal_extraction"]
    F --> J["Agent: validation_and_topology"]
    F --> K["Agent: encoding (generate_only in dry_run)"]

    I --> E
    J --> E
    K --> E

    C --> L["events.jsonl"]
    C --> M["trace.json"]
    C --> N["state snapshots"]
    C --> O["artifacts/"]
    C --> P["errors/"]

    Q["Legacy Orchestrator"] -. "partially retained in real mode" .-> F
```

这张图对应当前仓库的真实状态：

- `mock_demo` 用于纯 runtime 验收
- `metasurface_cst` 是真实领域 workflow
- `dry_run` 已开始走 runtime-native 路径
- `real` 模式下仍保留部分 legacy orchestrator 兼容层

## 项目目录

```text
metagen/
  cli/              # CLI entrypoints
  config/           # YAML config loading and schema
  observability/    # events, trace, logs, artifacts, errors
  providers/        # provider resolution
  runtime/          # runner, context, registry, specs, state

examples/
  mock_demo/        # 纯 runtime 验收示例
  metasurface_cst/  # 真实领域 workflow + dry_run mock 验收配置
  input_assets/     # 示例输入

agents/             # 领域 agent（保留 legacy 实现并渐进接入 runtime）
core/               # legacy orchestrator / protocol
tools/              # 领域工具
utils/              # 共享工具函数
tests/              # unit + integration tests
docs/               # 实施 TODO / 阶段性说明
```

## 安装

### 方式 1

```bash
python -m pip install -r requirements.txt
```

### 方式 2

```bash
python -m pip install -e .
```

当前主要依赖：

- `openai>=1.0.0`
- `httpx>=0.27.0`
- `PyMuPDF>=1.23.0`
- `Pillow>=10.0.0`
- `PyYAML>=6.0.0`

说明：

- `PyMuPDF` 提供 `fitz` 模块，用于 PDF 文本与图像处理
- `Pillow` 用于图片处理
- `openai + httpx` 用于 OpenAI-compatible provider 调用

安装后可直接查看 CLI：

```bash
python -m metagen --help
python -m metagen run --help
```

如果你使用可编辑安装，也可以直接运行：

```bash
metagen --help
metagen run --help
```

## 快速开始

### 1. 纯 runtime mock 验收

这条链路不依赖真实 LLM / CST，适合先确认 runtime 外壳是否工作正常。

```bash
export MOCK_API_BASE=https://mock.local/v1
export MOCK_API_KEY=mock-key
python -m metagen run -c examples/mock_demo/config.success.yaml
```

失败场景：

```bash
export MOCK_API_BASE=https://mock.local/v1
export MOCK_API_KEY=mock-key
python -m metagen run -c examples/mock_demo/config.failure.yaml
```

### 2. 真实 workflow 的 dry_run mock-provider 验收

这是当前最推荐的 GitHub 验收入口。

它会走真实 `metasurface_cst` workflow 节点：

- `load_documents`
- `multimodal_extraction`
- `validation_and_topology`
- `encoding(generate_only)`

但不会依赖真实 LLM，也不会触发真实 CST 执行。

```bash
python -m metagen run -c examples/metasurface_cst/config.dry_run.mock.yaml
```

这条链路能验证：

- 真实 workflow 是否打通
- runtime registry 是否可用
- provider routing 是否正常
- dry_run 模式是否生效
- events / trace / snapshots / artifacts 是否完整落盘

### 3. 使用真实 provider 的 dry_run

如果你已经具备真实模型服务配置，可以运行：

```bash
export GPT_API_BASE=...
export GPT_API_KEY=...
export GEMINI_API_BASE=...
export GEMINI_API_KEY=...
export CLAUDE_API_BASE=...
export CLAUDE_API_KEY=...
python -m metagen run -c examples/metasurface_cst/config.example.yaml
```

当前 `examples/metasurface_cst/config.example.yaml` 默认使用：

- `workflow: metasurface_cst`
- `mode: dry_run`

也就是说它会走真实 Agent/LLM 链路，但仍会跳过外部执行副作用。

### 4. 兼容旧入口

仓库目前仍保留旧入口，便于兼容 legacy 路径：

```bash
python main_agent_system.py ./examples/input_assets/shizi.pdf
```

不过如果你只是想快速理解当前 runtime 能力，优先建议使用：

```bash
python -m metagen run -c examples/metasurface_cst/config.dry_run.mock.yaml
```

## 配置说明

当前 runtime 采用最小 YAML schema。一个典型配置大致包含：

```yaml
run:
  workflow: metasurface_cst
  mode: dry_run
  log_level: INFO
  output_dir: ./runs
  retry:
    max_attempts: 2
    backoff_seconds: 2
  artifacts:
    save_intermediate: true
    save_final_only: false

task:
  input:
    path: ./examples/metasurface_cst/mock_input.txt
  output:
    name: metasurface-dry-run-mock

provider_refs:
  text_extraction: mock_text_extraction
  validation: mock_validation
  code_generation: mock_codegen

providers:
  mock_text_extraction:
    type: mock
    model: mock-text
    mock_responses:
      text_extraction: |
        {...}
```

关键字段说明：

- `run.workflow`
  - workflow 名称
- `run.mode`
  - `mock | dry_run | real`
- `run.output_dir`
  - 所有 run 目录的根路径
- `task.input.path`
  - 输入文件或目录
- `task.output.name`
  - 本次运行的人类可读名称
- `provider_refs`
  - 把 workflow role 绑定到 provider 名称
- `providers`
  - 定义 provider 类型、模型和认证来源

敏感信息不要直接写进 YAML，建议通过环境变量传入。项目已经提供：

- [.env.example](/Users/qinshilong/MetaGenAgent/.env.example:1)

## 运行产物与可观测性

每次运行都会生成一个标准 run 目录，典型结构如下：

```text
runs/<run_id>/
  run.json
  events.jsonl
  trace.json
  logs/
    console.log
    runtime.log
  state/
    snapshot_001_*.json
    snapshot_002_*.json
  artifacts/
    ...
  errors/
    error.json
    stacktrace.txt
```

各部分职责边界如下：

- `run.json`
  - 运行元信息、配置摘要、最终状态
- `events.jsonl`
  - 机器可读事件流
  - 用于还原 workflow / agent / tool / provider 调用树
- `trace.json`
  - workflow 决策轨迹
  - 更偏“为什么这样执行”
- `logs/`
  - 人类可读日志
- `state/`
  - 关键阶段状态快照
- `artifacts/`
  - 中间产物和最终产物
- `errors/`
  - 错误摘要、异常栈和失败上下文

当前事件模型已经包含这些核心字段：

- `run_id`
- `step_id`
- `parent_step_id`
- `event_type`
- `status`
- `duration_ms`
- `metadata`

对于 `metasurface_cst` 的 runtime-native `dry_run`，当前已经会按阶段保存 snapshots 和 artifacts，例如：

- `documents`
- `extraction`
- `validation`
- `topology`
- `code_generation`

## 测试与验收

当前建议的基础回归命令：

```bash
python -m unittest discover -s tests -v
python -m metagen run -c examples/mock_demo/config.success.yaml
python -m metagen run -c examples/mock_demo/config.failure.yaml
python -m metagen run -c examples/metasurface_cst/config.dry_run.mock.yaml
```

如果你只是想先快速确认仓库“不是只停留在代码结构”，建议至少跑最后一条。

## Status

当前项目更适合被理解为：

- 一个已经具备明确 runtime 边界的 Agent 系统雏形
- 一个正在持续从真实领域 workflow 中抽象通用能力的工程项目
- 一个适合展示 Agent 工程化思路的 GitHub / 面试项目

当前成熟度判断：

- `mock` 路径：稳定
- `metasurface_cst dry_run mock-provider` 路径：稳定，可验收
- `metasurface_cst dry_run real-provider` 路径：可实验
- `real` 路径：可保留运行，但仍在渐进迁移中

## 当前边界与限制

为了避免误解，这里明确说明当前阶段的能力边界。

### 已经比较稳定的部分

- `CLI + YAML` 统一入口
- runtime 基础外壳
- role-specific provider routing
- registry 最小闭环
- 结构化 events / trace / state / artifacts / errors
- mock 验收链路
- `metasurface_cst` 的 runtime-native `dry_run` mock-provider 验收链路

### 仍在持续演进的部分

- `real` 路径目前仍部分依赖 legacy orchestrator
- 真实 CST execution 不是当前阶段重点
- workflow 通用性仍处于早期，目前最核心的真实 workflow 仍是 `metasurface_cst`
- 还没有做 Web UI、HTTP API、数据库持久化、分布式任务调度或完整插件系统

也就是说，当前仓库更适合被理解为：

> 一个已经具备明确 runtime 边界和工程化能力的 Agent 系统雏形，而不是一个已经完全产品化的平台。

## 为什么这个项目值得看

如果你关心的是 Agent 工程化，而不是单次 prompt 调优，这个项目比较有意思的点在于：

- 它有真实领域 workflow，不是纯玩具 demo
- 它不是停留在“能跑就行”，而是在持续做 runtime 化
- 它重视 mock / dry_run / real 分层验收
- 它把可观测性作为一等能力，而不是补充功能
- 它采用的是渐进式重构，而不是推翻重写

## 相关文档

- 更偏研究背景、业务问题和原始多 Agent 设计的长文档见：
  - [readme_cn.md](/Users/qinshilong/MetaGenAgent/readme_cn.md:1)
- 示例和命令清单见：
  - [examples/README.md](/Users/qinshilong/MetaGenAgent/examples/README.md:1)
- 当前阶段 TODO / 边界说明见：
  - [docs/runtime_phase1_todos.md](/Users/qinshilong/MetaGenAgent/docs/runtime_phase1_todos.md:1)

## 近期路线

接下来的重点不是继续堆新平台能力，而是继续让真实 `metasurface_cst` workflow 更深地接入 runtime，包括：

- 进一步外移对 legacy global config 的依赖
- 让更多真实节点统一走 `invoke_agent()` / `invoke_tool()` / `record_provider_call()`
- 继续打磨 `dry_run` 验收链路
- 在保持旧路径可运行的前提下，逐步减少对 legacy orchestrator 的耦合

## Roadmap

短期内的重点不是继续扩平台能力，而是继续把真实 workflow 稳定纳入 runtime：

1. 继续减少 `metasurface_cst` 对 legacy global config 的依赖
2. 让更多真实节点统一走 `invoke_agent()` / `invoke_tool()` / `record_provider_call()`
3. 强化 `dry_run` 产物结构、事件树和错误上下文
4. 在保持旧入口可用的前提下，逐步缩小 legacy orchestrator 的责任范围

明确不在当前优先级内的方向：

- Web UI
- HTTP API server
- 数据库持久化
- 分布式任务队列
- 完整第三方插件系统
- 真实 CST execution 的深度优化

---

如果你想最快体验当前仓库的“真实 workflow + runtime”能力，推荐从这条命令开始：

```bash
python -m metagen run -c examples/metasurface_cst/config.dry_run.mock.yaml
```
