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


def test_query_service_search_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_search_repo')
    repo = app.state.services['repo'].register('cpp_clangd_search_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(app.state.services['query'].search_engine, 'search', lambda *args, **kwargs: {'items': [], 'search_mode': 'hybrid'})
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'workspace_symbol_candidates', lambda root_path, query, limit=20: [{'qualified_name': 'demo.multiply', 'file_path': str(Path(root_path) / 'src' / 'math.cpp'), 'source': 'clangd_workspace_symbol'}])

    result = app.state.services['query'].search(repo['id'], 'multiply')

    assert result['items']
    assert result['items'][0]['source'] == 'clangd_workspace_symbol'


def test_query_service_context_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_context_repo')
    repo = app.state.services['repo'].register('cpp_clangd_context_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(app.state.services['query'].planner, 'get_code_context', lambda *args, **kwargs: {'items': [], 'callers': [], 'callees': [], 'token_usage': 0, 'search_mode': 'symbol_lookup'})
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'workspace_symbol_candidates', lambda root_path, query, limit=8: [{'qualified_name': 'demo.multiply', 'file_path': str(Path(root_path) / 'src' / 'math.cpp'), 'source': 'clangd_workspace_symbol'}])

    result = app.state.services['query'].context(repo['id'], 'multiply')

    assert result['items']
    assert result['search_mode'] == 'clangd_workspace_symbol'


def test_query_service_architecture_overview_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_arch_overview_repo')
    repo = app.state.services['repo'].register('cpp_clangd_arch_overview_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(app.state.services['query'].planner, 'architecture_overview', lambda *args, **kwargs: {'entrypoints': [], 'routers': [], 'services': [], 'pipelines': [], 'stores': [], 'clients': [], 'backends': [], 'managers': [], 'hot_modules': [], 'hot_symbols': []})
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'workspace_symbol_candidates', lambda root_path, query, limit=50: [{'qualified_name': 'main', 'name': 'main', 'file_path': str(Path(root_path) / 'src' / 'math.cpp'), 'kind': 'symbol', 'score': 1.0, 'source': 'clangd_workspace_symbol'}])

    result = app.state.services['query'].architecture_overview(repo['id'], max_items=5)

    assert result['entrypoints']


def test_query_service_architecture_paths_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_arch_paths_repo')
    repo = app.state.services['repo'].register('cpp_clangd_arch_paths_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(app.state.services['query'].planner, 'architecture_paths', lambda *args, **kwargs: {'paths': []})
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'definition_candidates', lambda root_path, qualified_name, limit=1: [{'qualified_name': 'demo.multiply', 'file_path': str(Path(root_path) / 'src' / 'math.cpp'), 'line_start': 1, 'source': 'clangd_definition'}])
    monkeypatch.setattr(app.state.services['query'].clangd_backend, 'call_hierarchy_candidates', lambda root_path, file_path, line, character, direction: [{'qualified_name': 'demo.helper', 'file_path': file_path, 'source': 'clangd_call_hierarchy'}])

    result = app.state.services['query'].architecture_paths(repo['id'], 'multiply', max_paths=3)

    assert result['paths']
    assert result['paths'][0]['reason'] == 'clangd_call_hierarchy'
