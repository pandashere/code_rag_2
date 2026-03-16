from __future__ import annotations

from pathlib import Path

from mcp_task_adapter import MCPTaskAdapter


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('int helper() { return 1; }\nint multiply() { return helper(); }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_refactor_impact_summary_includes_cpp_backend_metadata(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_impact_repo')
    repo = app.state.services['repo'].register('cpp_impact_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')
    adapter = MCPTaskAdapter(
        app.state.services,
        app.state.services['indexing'].scope_planner,
        type('Cfg', (), {'repo_root': repo_root, 'repo_name': 'cpp_impact_repo', 'profile': 'core_source'})(),
    )

    result = adapter.refactor_impact_summary(qualified_name='src.math.multiply', repo_id=repo['id'])

    assert result['coverage']['language_support']['cpp']['atomic_backend'] in {'clangd_primary', 'graph', 'clangd'}
    assert 'derived_graph_status' in result['coverage']['language_support']['cpp']
