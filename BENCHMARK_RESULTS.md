# Benchmark 结果汇总

## 1. 当前保留的 benchmark 资产

### Manifest
- `benchmarks/cpp_repo_benchmark_manifest.json`
- `benchmarks/cpp_repo_benchmark_manifest_round3.json`

### 执行与评分脚本
- `scripts/run_cpp_repo_benchmark.py`
- `scripts/score_cpp_benchmark.py`

### 保留的结果资产
- `reports/cpp_repo_benchmark_scores_detailed.csv`
- `benchmarks/cpp_benchmark_rubric.md`
- `benchmarks/cpp_benchmark_score_template.json`

## 2. 结果结论（摘要）

### Round 1：公开已知仓库
- 仓库：`fmt_public`、`protobuf_public`
- 结论：主方案 `B_self_mcp_clangd_mainline` 得分最高

### Round 2：低污染公开仓库
- 仓库：`hiredis_low_leakage`、`pugixml_low_leakage`
- 结论：全部完成，主方案仍为最高分

### Round 3：弱锚点任务
- 仓库：`hiredis_low_leakage`、`pugixml_low_leakage`
- 结论：弱锚点任务仍全部完成，但成本显著上升，主方案优势更明确

## 3. 如何看详细结果

详表请看：
- `reports/cpp_repo_benchmark_scores_detailed.csv`

评分维度：
- `correctness`
- `grounding`
- `scope_awareness`
- `structure_quality`
- `actionability`
- `efficiency`

## 4. 说明

原始 benchmark 运行日志、旧版中间报告、开发过程中产生的临时分析材料，已迁出仓库外备份。
