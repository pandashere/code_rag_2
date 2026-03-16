# MCP 工具手册

## 1. 定位

本仓库的 MCP 工具是当前主产品能力之一，不绑定任何单一客户端。

当前重点是：

- readiness / coverage / scope 解释
- code search / definition / callers / callees
- context / architecture / impact
- C/C++ 主线状态感知

## 2. 常用工具

### 仓库状态
- `list_repositories`
- `repo_coverage`
- `explain_repo_readiness`
- `explain_state_derivation`

### 查询
- `code_search`
- `find_definition`
- `get_code_context`
- `find_callers`
- `find_callees`
- `get_class_hierarchy`
- `find_overrides`

### 高层任务
- `find_entry_to_backend_path`
- `suggest_feature_landing_zone`
- `refactor_impact_summary`
- `explain_scope_miss`
- `explain_code_change_scope`

## 3. C/C++ 相关说明

当仓库包含 C/C++ 时，工具会附带：

- `cpp_mainline_summary`
- `semantic_mainline`
- `mainline_status`
- `atomic_backend`
- `derived_graph_status`
- `limitations`

这意味着调用方可以直接知道：
- 当前是否已经进入 `clangd` 主线
- 当前图层是否已经是 `clangd-derived`
- 当前是否处于降级状态
