from __future__ import annotations

from pathlib import Path

from indexing.scope_planner import ScopePlanner
from mcp_task_adapter import MCPTaskAdapter, MCPTaskAdapterConfig


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('int helper() { return 1; }\nint multiply() { return helper(); }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def make_adapter(app, repo_root: str) -> MCPTaskAdapter:
    return MCPTaskAdapter(
        app.state.services,
        ScopePlanner(app.state.config),
        MCPTaskAdapterConfig(repo_root=repo_root, repo_name='cpp-summary-repo', profile='core_source'),
    )


def test_cpp_task_tools_expose_cpp_mainline_summary(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_summary_repo')
    adapter = make_adapter(app, repo_root)
    repo = adapter.ensure_repo()

    miss = adapter.explain_scope_miss(qualified_name='missing.cpp.symbol', repo_id=repo['id'])
    landing = adapter.suggest_feature_landing_zone('add multiply validation', repo_id=repo['id'])
    impact = adapter.refactor_impact_summary(qualified_name='src.math.multiply', repo_id=repo['id'])
    change = adapter.explain_code_change_scope('src/math.cpp', repo_id=repo['id'])

    assert miss['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
    assert landing['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
    assert impact['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
    assert change['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
