# Benchmark Results Summary

## 1. Retained benchmark assets

### Manifests
- `benchmarks/cpp_repo_benchmark_manifest.json`
- `benchmarks/cpp_repo_benchmark_manifest_round3.json`

### Execution and scoring scripts
- `scripts/run_cpp_repo_benchmark.py`
- `scripts/score_cpp_benchmark.py`

### Retained result assets
- `reports/cpp_repo_benchmark_scores_detailed.csv`
- `benchmarks/cpp_benchmark_rubric.md`
- `benchmarks/cpp_benchmark_score_template.json`

## 2. High-level results

### Round 1: public familiar repos
- repos: `fmt_public`, `protobuf_public`
- result: `B_self_mcp_clangd_mainline` achieved the highest score

### Round 2: lower-leakage public repos
- repos: `hiredis_low_leakage`, `pugixml_low_leakage`
- result: all tasks completed; the mainline scheme remained top-ranked

### Round 3: weak-anchor tasks
- repos: `hiredis_low_leakage`, `pugixml_low_leakage`
- result: all tasks completed; costs rose substantially, and the mainline advantage became clearer

## 3. Where to inspect detailed scores

Use:
- `reports/cpp_repo_benchmark_scores_detailed.csv`

Scoring dimensions:
- `correctness`
- `grounding`
- `scope_awareness`
- `structure_quality`
- `actionability`
- `efficiency`

## 4. Note

Raw benchmark run logs, legacy intermediate reports, and temporary analysis materials have been archived outside the repository.
