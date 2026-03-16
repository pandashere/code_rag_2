# Developer Documentation

## 1. Current Architecture

Core layers:

- API / routing
- service layer
- metadata / graph / vector storage
- MCP high-level task tools
- benchmark / scoring framework

## 2. C/C++ Mainline

C/C++ is no longer treated as a future adaptation path. It is now an explicit mainline:

- `clangd`: atomic semantic mainline
- `clangd-derived graph`: structured explanation layer
- legacy extractor: `fallback_only`

### 2.1 Unified public semantics

This is exposed consistently through:

- `semantic_mainline`
- `mainline_status`
- `atomic_backend`
- `derived_graph_status`
- `limitations`
- `cpp_mainline_summary`

## 3. Retained Benchmark Assets

### 3.1 Manifest files
- `benchmarks/cpp_repo_benchmark_manifest.json`
- `benchmarks/cpp_repo_benchmark_manifest_round3.json`

### 3.2 Scoring assets
- `benchmarks/cpp_benchmark_rubric.md`
- `benchmarks/cpp_benchmark_score_template.json`
- `scripts/score_cpp_benchmark.py`

### 3.3 Execution scripts
- `scripts/run_cpp_repo_benchmark.py`

## 4. Repository cleanup policy

- only necessary documentation remains in-repo
- raw benchmark execution outputs are not retained in-repo long term
- temporary plans / requirements / reviews / raw run outputs have been moved to an external backup

## 5. Remaining implementation routes

### Mainline
- `clangd` mainline
- `clangd-derived graph`

### Non-mainline
- fallback extractor
- experimental clang AST
- experimental tooling binary

These non-mainline paths still exist, but are intended for:
- fallback
- debugging
- benchmark contrasts
- experimental validation
