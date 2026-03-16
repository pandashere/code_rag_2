# 用户指南

> 本仓库当前只保留必要文档、基准配置与核心实现。

## 1. 仓库定位

`code_rag_2` 当前定位为：

- 通用代码检索与分析后端
- MCP 工具服务
- 多语言仓库分析框架
- C/C++ 主线语义后端已经收敛到 `clangd`

对 C/C++ 来说，当前主线路径是：

- 语义主线：`clangd`
- 结构化派生层：`clangd-derived graph`
- legacy extractor：`fallback/debug/benchmark only`

## 2. 常用入口


### HTTP MCP
- 启动脚本：`scripts/mcp_http_server.py`
- 默认 host/port：`127.0.0.1:8765`
- 默认 MCP 路径：`/`
- 可通过 `CODE_RAG_MCP_HTTP_HOST` / `PORT` / `PATH` / `STREAM_PATH` 调整


### 健康检查
- `/health`
- 重点字段：`components.language_cpp`

### 仓库状态
- `/repos`
- `/repos/{id}`
- `/repos/{id}/coverage`

### 查询
- 搜索：`/repos/{id}/search`
- 定义：`/repos/{id}/graph/definition`
- 调用者/被调用者：`/repos/{id}/graph/callers` / `callees`
- 上下文：`/repos/{id}/graph/context`
- 架构：`/repos/{id}/architecture/*`

## 3. C/C++ 主线状态怎么看

统一看以下摘要：

- `cpp_mainline_summary.semantic_mainline`
- `cpp_mainline_summary.mainline_status`
- `cpp_mainline_summary.atomic_backend`
- `cpp_mainline_summary.derived_graph_status`
- `cpp_mainline_summary.limitations`

这些字段会在以下位置出现：

- repo 详情 / 列表
- coverage
- query 响应
- MCP 高层任务工具
- health

## 4. Benchmark 入口

C/C++ benchmark 相关文件：

- 仓库清单：`benchmarks/cpp_repo_benchmark_manifest.json`
- Round 3 弱锚点清单：`benchmarks/cpp_repo_benchmark_manifest_round3.json`
- 评分规则：`benchmarks/cpp_benchmark_rubric.md`
- 运行脚本：`scripts/run_cpp_repo_benchmark.py`

常用命令：

```bash
python scripts/run_cpp_repo_benchmark.py --list
python scripts/run_cpp_repo_benchmark.py --prepare-only
python scripts/run_cpp_repo_benchmark.py --repo fmt_public
python scripts/run_cpp_repo_benchmark.py --manifest benchmarks/cpp_repo_benchmark_manifest_round3.json
```

## 5. 保留文档

- `USER_GUIDE.md` / `USER_GUIDE.en.md`
- `DEV_DOC.md` / `DEV_DOC.en.md`
- `MCP_TOOLS.md` / `MCP_TOOLS.en.md`
- `BENCHMARK_CPP_REPOS.md` / `BENCHMARK_CPP_REPOS.en.md`
- `BENCHMARK_RESULTS.md` / `BENCHMARK_RESULTS.en.md`
- `plan_clangd_backend.md` / `plan_clangd_backend.en.md`
- `benchmarks/cpp_benchmark_rubric.md` / `benchmarks/cpp_benchmark_rubric.en.md`
