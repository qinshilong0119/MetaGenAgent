# Mock Demo

这个示例用于验证第一阶段 runtime 壳层，不依赖真实 LLM、CST 或 PDF 解析。
示例配置默认使用 `run.mode: mock`。

## 运行成功示例

```bash
export MOCK_API_BASE=https://mock.local/v1
export MOCK_API_KEY=mock-key
python -m metagen run -c examples/mock_demo/config.success.yaml
```

## 运行失败示例

```bash
export MOCK_API_BASE=https://mock.local/v1
export MOCK_API_KEY=mock-key
python -m metagen run -c examples/mock_demo/config.failure.yaml
```
