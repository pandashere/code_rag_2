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


def test_query_service_definition_can_fallback_to_clangd(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clangd_repo')
    repo = app.state.services['repo'].register('cpp_clangd_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANGD', '1')
    monkeypatch.setattr(
        app.state.services['query'].clangd_backend,
        'definition_candidates',
        lambda root_path, qualified_name, limit=10: [
            {
                'qualified_name': qualified_name,
                'name': 'multiply',
                'file_path': str(Path(root_path) / 'src' / 'math.cpp'),
                'kind': 'symbol',
                'score': 1.0,
                'source': 'clangd_workspace_symbol',
            }
        ],
    )

    result = app.state.services['query'].definition(repo['id'], qualified_name='missing.cpp.symbol')

    assert result['items']
    assert result['resolved_by'] == 'clangd'
    assert result['items'][0]['source'] == 'clangd_workspace_symbol'
