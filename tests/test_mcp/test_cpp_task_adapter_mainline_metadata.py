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
        MCPTaskAdapterConfig(repo_root=repo_root, repo_name='cpp-mainline-repo', profile='core_source'),
    )


def test_cpp_task_tools_expose_mainline_metadata(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_task_meta_repo')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    miss = adapter.explain_scope_miss(qualified_name='missing.cpp.symbol')
    landing = adapter.suggest_feature_landing_zone('add multiply validation')

    assert miss['semantic_mainline'] == 'clangd'
    assert miss['mainline_status'] in {'ready', 'degraded'}
    assert landing['backend_context']['semantic_mainline'] == 'clangd'
    assert landing['backend_context']['mainline_status'] in {'ready', 'degraded'}
    assert any(note.startswith('cpp_mainline_status=') for note in landing['risk_notes'])
