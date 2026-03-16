# C/C++ `clangd` 主线设计

## 1. 最终定位

当前仓库对 C/C++ 的最终设计已经收敛为：

- 原子语义主线：`clangd`
- 结构化派生层：`clangd-derived graph`
- legacy extractor：`fallback_only`

## 2. 为什么不是直接把整套系统换成 `clangd`

因为仓库还需要自己保留：

- repo lifecycle
- scope / coverage / readiness
- async tasks / progress / cancel
- MCP 高层任务工具
- benchmark / scoring / health / repo management

因此：

- `clangd` 负责 C/C++ 原子语义
- 我们的系统负责平台级能力

## 3. 当前统一语义

对外统一通过以下字段表达：

- `semantic_mainline = clangd`
- `mainline_status = ready|degraded`
- `atomic_backend = clangd_primary|graph|clangd`
- `derived_graph_status = clangd_derived|legacy_graph|not_built`
- `cpp_mainline_summary`

## 4. 当前实现状态

已经落实到：

- validation
- repo metadata
- coverage
- query response
- MCP task tools
- health
- benchmark 与评分

## 5. 非主路径

仍保留但已降级为非主线：

- fallback extractor
- clang AST experiment
- tooling binary experiment

这些路径主要用于：
- fallback
- debug
- benchmark 对照
- 实验验证
