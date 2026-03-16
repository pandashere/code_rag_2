# MCP Tools Guide


## 1.1 Transport modes

The repository now provides two formal MCP entrypoints:

- `scripts/mcp_stdio_server.py`: stdio MCP
- `scripts/mcp_http_server.py`: streamable HTTP MCP


## 1. Role

The MCP tools in this repository are part of the main product surface and are not tied to any single client.

They currently focus on:

- readiness / coverage / scope explanation
- code search / definition / callers / callees
- context / architecture / impact
- C/C++ mainline awareness

## 2. Common tools

### Repository state
- `list_repositories`
- `repo_coverage`
- `explain_repo_readiness`
- `explain_state_derivation`

### Query tools
- `code_search`
- `find_definition`
- `get_code_context`
- `find_callers`
- `find_callees`
- `get_class_hierarchy`
- `find_overrides`

### High-level task tools
- `find_entry_to_backend_path`
- `suggest_feature_landing_zone`
- `refactor_impact_summary`
- `explain_scope_miss`
- `explain_code_change_scope`

## 3. C/C++ note

When a repository contains C/C++, these tools include:

- `cpp_mainline_summary`
- `semantic_mainline`
- `mainline_status`
- `atomic_backend`
- `derived_graph_status`
- `limitations`

This lets the caller understand directly:
- whether the repository is already on the `clangd` mainline
- whether the graph layer is already `clangd-derived`
- whether the current result is degraded
