from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('namespace demo { int multiply(int a, int b) { return a * b; } }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


AST_PAYLOAD = {
    'kind': 'TranslationUnitDecl',
    'inner': [
        {
            'kind': 'NamespaceDecl',
            'name': 'demo',
            'loc': {'file': 'src/math.cpp', 'line': 1},
            'range': {'begin': {'file': 'src/math.cpp', 'line': 1}, 'end': {'file': 'src/math.cpp', 'line': 1}},
            'inner': [
                {
                    'kind': 'FunctionDecl',
                    'name': 'multiply',
                    'type': {'qualType': 'int (int, int)'},
                    'loc': {'file': 'src/math.cpp', 'line': 1},
                    'range': {'begin': {'file': 'src/math.cpp', 'line': 1}, 'end': {'file': 'src/math.cpp', 'line': 1}},
                    'inner': [],
                }
            ],
        }
    ],
}


def test_cpp_clang_path_persists_tu_observation(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_tu_obs_repo')
    repo = app.state.services['repo'].register('cpp_tu_obs_repo', repo_root)

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANG_AST', '1')
    monkeypatch.setattr(
        'extractors.cpp.driver.ClangDriver.ast_dump_json',
        lambda self, _command: {'status': 'ok', 'ast_kind': 'TranslationUnitDecl', 'inner_count': 1, 'payload': AST_PAYLOAD},
    )

    run = app.state.services['indexing'].start(repo['id'], mode='full')
    rows = app.state.services['repo'].metadata.list_tu_observations(repo['id'], 'src/math.cpp')

    assert run['status'] == 'succeeded'
    assert rows
    assert rows[0]['extractor_kind'] == 'cpp_clang_ast'
    assert rows[0]['observation_json']['ast_kind'] == 'TranslationUnitDecl'
    assert rows[0]['compile_db_path'] == 'compile_commands.json'
    assert rows[0]['compile_command_hash']
