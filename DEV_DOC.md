# 开发文档

## 1. 当前架构

核心层次：

- API / 路由层
- Service 层
- Metadata / Graph / Vector 存储层
- MCP 高层任务工具层
- Benchmark / 评分框架

## 2. C/C++ 主线

当前 C/C++ 已经不是“待适配”状态，而是明确主线：

- `clangd`：原子语义主线
- `clangd-derived graph`：结构化解释层
- legacy extractor：`fallback_only`

### 2.1 当前对外统一语义

统一通过以下字段表达：

- `semantic_mainline`
- `mainline_status`
- `atomic_backend`
- `derived_graph_status`
- `limitations`
- `cpp_mainline_summary`

## 3. 保留的 benchmark 资产

### 3.1 Manifest
- `benchmarks/cpp_repo_benchmark_manifest.json`
- `benchmarks/cpp_repo_benchmark_manifest_round3.json`

### 3.2 评分
- `benchmarks/cpp_benchmark_rubric.md`
- `benchmarks/cpp_benchmark_score_template.json`
- `scripts/score_cpp_benchmark.py`

### 3.3 执行脚本
- `scripts/run_cpp_repo_benchmark.py`

## 4. 当前仓库清理原则

- 仓库内只保留必要文档
- benchmark 原始运行产物不长期保留在仓库内
- 开发过程中的临时 plan / req / review / raw run outputs 已迁出到仓库外备份

## 5. 仍保留的实现路径

### 主路径
- `clangd` mainline
- `clangd-derived graph`

### 非主路径
- fallback extractor
- experimental clang AST
- experimental tooling binary

这些非主路径仍然存在，但用于：
- fallback
- debug
- benchmark 对照
- 实验验证
