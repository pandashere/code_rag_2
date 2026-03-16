# C/C++ Benchmark Scoring Rubric

This is the English companion to `benchmarks/cpp_benchmark_rubric.md`.

## Core dimensions

Each task/scheme pair is scored on:

- `Correctness`
- `Grounding`
- `ScopeAwareness`
- `StructureQuality`
- `Actionability`
- `Efficiency`

## Default weights

- `Correctness`: 30%
- `Grounding`: 20%
- `ScopeAwareness`: 15%
- `StructureQuality`: 15%
- `Actionability`: 10%
- `Efficiency`: 10%

## Intended use

This rubric is designed specifically for the current repository state where:

- C/C++ atomic semantics are centered on `clangd`
- higher-level explanations depend on `clangd-derived graph`
- completion alone is not a sufficient benchmark discriminator

The most important outcome is not simply whether a task finishes, but whether the answer is:

- correct
- grounded in real repository artifacts
- aware of scope/mainline/degradation semantics
- structurally useful for engineering work
- actionable
- reasonably efficient

For the detailed Chinese version, see `benchmarks/cpp_benchmark_rubric.md`.
