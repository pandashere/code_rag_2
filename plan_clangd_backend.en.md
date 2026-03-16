# C/C++ `clangd` Mainline Design

## 1. Final Positioning

The repository has now converged on the following C/C++ design:

- atomic semantic mainline: `clangd`
- structured derived layer: `clangd-derived graph`
- legacy extractor: `fallback_only`

## 2. Why the whole system is not simply replaced by `clangd`

The repository still needs to retain its own platform-level responsibilities:

- repo lifecycle
- scope / coverage / readiness
- async tasks / progress / cancel
- MCP high-level task tools
- benchmark / scoring / health / repo management

So the split is:

- `clangd` provides C/C++ atomic semantics
- our system provides platform-level capabilities

## 3. Unified public semantics

The public C/C++ state is expressed through:

- `semantic_mainline = clangd`
- `mainline_status = ready|degraded`
- `atomic_backend = clangd_primary|graph|clangd`
- `derived_graph_status = clangd_derived|legacy_graph|not_built`
- `cpp_mainline_summary`

## 4. Current implementation status

This is already reflected in:

- validation
- repo metadata
- coverage
- query responses
- MCP task tools
- health
- benchmark and scoring

## 5. Non-mainline paths

The following routes still exist, but are no longer primary:

- fallback extractor
- clang AST experiment
- tooling binary experiment

They are retained mainly for:
- fallback
- debugging
- benchmark contrasts
- experimental validation
