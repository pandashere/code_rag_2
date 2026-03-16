from __future__ import annotations

from pathlib import Path

from indexing.scope_planner import ScopePlanner
from mcp_task_adapter import MCPTaskAdapter, MCPTaskAdapterConfig


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'api.hpp').write_text('class Api { public: int ping(); };\n', encoding='utf-8')
    (root / 'src' / 'impl.cpp').write_text('#include "api.hpp"\nint Api::ping() { return 1; }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/impl.cpp", "command": "clang++ -Iinclude -c src/impl.cpp -o impl.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def make_adapter(app, repo_root: str) -> MCPTaskAdapter:
    return MCPTaskAdapter(
        app.state.services,
        ScopePlanner(app.state.config),
        MCPTaskAdapterConfig(repo_root=repo_root, repo_name='cpp-task-adapter-repo', profile='core_source'),
    )


def test_cpp_explain_scope_miss_reports_backend_context(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_scope_repo')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    result = adapter.explain_scope_miss(qualified_name='include.api.Api.ping')

    assert result['atomic_backend'] in {'clangd_primary', 'graph', 'clangd'}
    assert 'derived_graph_status' in result
    assert 'limitations' in result
    assert result['candidate_locations']


def test_cpp_feature_landing_zone_reports_backend_context(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_landing_repo')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    result = adapter.suggest_feature_landing_zone('add api ping validation')

    assert result['backend_context'] is not None
    assert result['backend_context']['atomic_backend'] in {'clangd_primary', 'graph', 'clangd'}
    assert any(note.startswith('cpp_atomic_backend=') for note in result['risk_notes'])
