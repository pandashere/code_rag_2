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


def test_query_service_hierarchy_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_h_repo')
    repo = app.state.services['repo'].register('cpp_clangd_h_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(app.state.services['query'].graph_store, 'get_class_hierarchy', lambda *args, **kwargs: [])
    monkeypatch.setattr(app.state.services['query'].graph_store, 'get_symbol', lambda *args, **kwargs: {'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'line_start': 1})
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'hierarchy_candidates', lambda *args, **kwargs: [{'qualified_name': 'demo.Base', 'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'relation': 'ancestor', 'source': 'clangd_type_hierarchy'}])

    result = app.state.services['query'].hierarchy(repo['id'], 'sym', depth=1, limit=10)

    assert result['items']
    assert result['items'][0]['source'] == 'clangd_type_hierarchy'


def test_query_service_callers_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_caller_repo')
    repo = app.state.services['repo'].register('cpp_clangd_caller_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(app.state.services['query'].graph_store, 'find_callers', lambda *args, **kwargs: [])
    monkeypatch.setattr(app.state.services['query'].graph_store, 'get_symbol', lambda *args, **kwargs: {'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'line_start': 1})
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'call_hierarchy_candidates', lambda *args, **kwargs: [{'qualified_name': 'demo.Caller', 'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'source': 'clangd_call_hierarchy'}])

    result = app.state.services['query'].callers(repo['id'], 'sym', depth=1, include_candidates=False, limit=10)

    assert result['items']
    assert result['items'][0]['source'] == 'clangd_call_hierarchy'


def test_query_service_callees_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_callee_repo')
    repo = app.state.services['repo'].register('cpp_clangd_callee_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(app.state.services['query'].graph_store, 'find_callees', lambda *args, **kwargs: [])
    monkeypatch.setattr(app.state.services['query'].graph_store, 'get_symbol', lambda *args, **kwargs: {'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'line_start': 1})
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'call_hierarchy_candidates', lambda *args, **kwargs: [{'qualified_name': 'demo.Callee', 'file_path': str(Path(repo_root) / 'src' / 'math.cpp'), 'source': 'clangd_call_hierarchy'}])

    result = app.state.services['query'].callees(repo['id'], 'sym', depth=1, include_candidates=False, limit=10)

    assert result['items']
    assert result['items'][0]['source'] == 'clangd_call_hierarchy'
