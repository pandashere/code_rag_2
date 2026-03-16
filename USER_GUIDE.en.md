# User Guide

> This repository now keeps only the necessary docs, benchmark assets, and core implementation.

## 1. Repository Role

`code_rag_2` currently serves as:

- a general code analysis backend
- an MCP tool service
- a multi-language repository analysis framework
- with a C/C++ semantic mainline centered on `clangd`

For C/C++, the current mainline is:

- semantic mainline: `clangd`
- structured derived layer: `clangd-derived graph`
- legacy extractor: `fallback/debug/benchmark only`

## 2. Main Entry Points


### HTTP MCP
- startup script: `scripts/mcp_http_server.py`
- default host/port: `127.0.0.1:8765`
- default MCP path: `/`
- configurable via `CODE_RAG_MCP_HTTP_HOST` / `PORT` / `PATH` / `STREAM_PATH`


### Health
- `/health`
- key field: `components.language_cpp`

### Repository state
- `/repos`
- `/repos/{id}`
- `/repos/{id}/coverage`

### Query APIs
- search: `/repos/{id}/search`
- definition: `/repos/{id}/graph/definition`
- callers/callees: `/repos/{id}/graph/callers` / `callees`
- context: `/repos/{id}/graph/context`
- architecture: `/repos/{id}/architecture/*`

## 3. How to inspect the C/C++ mainline

Use the shared summary fields:

- `cpp_mainline_summary.semantic_mainline`
- `cpp_mainline_summary.mainline_status`
- `cpp_mainline_summary.atomic_backend`
- `cpp_mainline_summary.derived_graph_status`
- `cpp_mainline_summary.limitations`

These appear in:

- repo detail / repo list
- coverage
- query responses
- MCP high-level task tools
- health

## 4. Benchmark Entry Points

Key benchmark assets:

- repository manifest: `benchmarks/cpp_repo_benchmark_manifest.json`
- Round 3 weak-anchor manifest: `benchmarks/cpp_repo_benchmark_manifest_round3.json`
- scoring rubric: `benchmarks/cpp_benchmark_rubric.md`
- runner: `scripts/run_cpp_repo_benchmark.py`

Useful commands:

```bash
python scripts/run_cpp_repo_benchmark.py --list
python scripts/run_cpp_repo_benchmark.py --prepare-only
python scripts/run_cpp_repo_benchmark.py --repo fmt_public
python scripts/run_cpp_repo_benchmark.py --manifest benchmarks/cpp_repo_benchmark_manifest_round3.json
```

## 5. Retained Documents

- `USER_GUIDE.md` / `USER_GUIDE.en.md`
- `DEV_DOC.md` / `DEV_DOC.en.md`
- `MCP_TOOLS.md` / `MCP_TOOLS.en.md`
- `BENCHMARK_CPP_REPOS.md` / `BENCHMARK_CPP_REPOS.en.md`
- `BENCHMARK_RESULTS.md` / `BENCHMARK_RESULTS.en.md`
- `plan_clangd_backend.md` / `plan_clangd_backend.en.md`
- `benchmarks/cpp_benchmark_rubric.md` / `benchmarks/cpp_benchmark_rubric.en.md`
