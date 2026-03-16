from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('int multiply(int a, int b) { return a * b; }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_query_service_search_prefers_clangd_for_cpp_by_default(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_primary_search_repo')
    repo = app.state.services['repo'].register('cpp_clangd_primary_search_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setattr(app.state.services['query'].search_engine, 'search', lambda *args, **kwargs: {
        'items': [{'qualified_name': 'graph.multiply', 'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'source': 'graph_search'}],
        'search_mode': 'hybrid',
    })
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'workspace_symbol_candidates', lambda root_path, query, limit=20: [
        {'qualified_name': 'demo.multiply', 'file_path': str(Path(root_path) / 'src' / 'math.cpp'), 'source': 'clangd_workspace_symbol'}
    ])

    result = app.state.services['query'].search(repo['id'], 'multiply')

    assert result['items']
    assert result['items'][0]['source'] == 'clangd_workspace_symbol'
    assert any(item['source'] == 'graph_search' for item in result['items'])


def test_query_service_definition_prefers_clangd_for_cpp_by_default(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_primary_definition_repo')
    repo = app.state.services['repo'].register('cpp_clangd_primary_definition_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setattr(app.state.services['query'].planner, 'find_definition', lambda *args, **kwargs: {
        'items': [{'qualified_name': 'graph.multiply', 'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'source': 'graph_definition'}],
        'resolved_by': 'internal',
    })
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'definition_candidates', lambda root_path, qualified_name, limit=10: [
        {'qualified_name': qualified_name, 'file_path': str(Path(root_path) / 'src' / 'math.cpp'), 'source': 'clangd_definition'}
    ])

    result = app.state.services['query'].definition(repo['id'], qualified_name='demo.multiply')

    assert result['items']
    assert result['resolved_by'] == 'clangd'
    assert result['items'][0]['source'] == 'clangd_definition'
    assert any(item['source'] == 'graph_definition' for item in result['items'])
