# C/C++ Benchmark 仓库与方案

## 1. 当前保留的 benchmark 范围

### 公共 manifest
- `benchmarks/cpp_repo_benchmark_manifest.json`
- `benchmarks/cpp_repo_benchmark_manifest_round3.json`

### 方案矩阵
- `A_no_index`
- `B_self_mcp_clangd_mainline`
- `B2_self_mcp_graph_legacy`
- `C_text_index`
- `D_semantic_index`

## 2. 仓库分层

### 第一层：公开已知仓库
- `fmt_public`
- `protobuf_public`

用途：
- sanity check
- 公开可比 benchmark

### 第二层：低污染公开仓库
- `hiredis_low_leakage`
- `pugixml_low_leakage`

用途：
- 降低预训练记忆污染
- 评估更真实的仓库分析能力

### 第三层：弱锚点任务
- 由 `benchmarks/cpp_repo_benchmark_manifest_round3.json` 定义
- 目标不是再换仓库，而是提高任务区分度

## 3. 运行方式

```bash
python scripts/run_cpp_repo_benchmark.py --list
python scripts/run_cpp_repo_benchmark.py --prepare-only
python scripts/run_cpp_repo_benchmark.py --repo fmt_public
python scripts/run_cpp_repo_benchmark.py --manifest benchmarks/cpp_repo_benchmark_manifest_round3.json
```

## 4. 评分

- 评分规则：`benchmarks/cpp_benchmark_rubric.md`
- 评分模板：`benchmarks/cpp_benchmark_score_template.json`
- 打分脚本：`scripts/score_cpp_benchmark.py`
