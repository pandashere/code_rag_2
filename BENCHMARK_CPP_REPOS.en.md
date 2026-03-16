# C/C++ Benchmark Repositories and Schemes

## 1. Retained benchmark scope

### Public manifests
- `benchmarks/cpp_repo_benchmark_manifest.json`
- `benchmarks/cpp_repo_benchmark_manifest_round3.json`

### Scheme matrix
- `A_no_index`
- `B_self_mcp_clangd_mainline`
- `B2_self_mcp_graph_legacy`
- `C_text_index`
- `D_semantic_index`

## 2. Repository tiers

### Tier 1: public familiar repos
- `fmt_public`
- `protobuf_public`

Use for:
- sanity checks
- publicly comparable benchmarks

### Tier 2: lower-leakage public repos
- `hiredis_low_leakage`
- `pugixml_low_leakage`

Use for:
- reducing pretraining memorization bias
- evaluating more realistic repository-analysis behavior

### Tier 3: weak-anchor tasks
- defined by `benchmarks/cpp_repo_benchmark_manifest_round3.json`
- meant to increase task discriminativeness rather than simply changing repos again

## 3. Running benchmarks

```bash
python scripts/run_cpp_repo_benchmark.py --list
python scripts/run_cpp_repo_benchmark.py --prepare-only
python scripts/run_cpp_repo_benchmark.py --repo fmt_public
python scripts/run_cpp_repo_benchmark.py --manifest benchmarks/cpp_repo_benchmark_manifest_round3.json
```

## 4. Scoring

- rubric: `benchmarks/cpp_benchmark_rubric.md`
- score template: `benchmarks/cpp_benchmark_score_template.json`
- scoring script: `scripts/score_cpp_benchmark.py`
