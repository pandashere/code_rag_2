from __future__ import annotations

from pathlib import Path


AST_PAYLOAD = {
    'kind': 'TranslationUnitDecl',
    'inner': [
        {
            'kind': 'NamespaceDecl',
            'name': 'demo',
            'loc': {'file': 'src/math.cpp', 'line': 1},
            'range': {'begin': {'file': 'src/math.cpp', 'line': 1}, 'end': {'file': 'src/math.cpp', 'line': 4}},
            'inner': [
                {
                    'kind': 'FunctionDecl',
                    'name': 'multiply',
                    'type': {'qualType': 'int (int, int)'},
                    'loc': {'file': 'src/math.cpp', 'line': 2},
                    'range': {'begin': {'file': 'src/math.cpp', 'line': 2}, 'end': {'file': 'src/math.cpp', 'line': 4}},
                    'inner': [],
                }
            ],
        }
    ],
}


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text(
        'namespace demo {\n'
        'int multiply(int a, int b) {\n'
        '    return a * b;\n'
        '}\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_api_cpp_clang_frontend_path(client, app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_clang_frontend_repo')

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANG_AST', '1')
    monkeypatch.setattr('extractors.cpp.tooling_binary.CppToolingBinary.probe', lambda self: {'status': 'tooling_binary_missing'})
    monkeypatch.setattr(
        'extractors.cpp.driver.ClangDriver.ast_dump_json',
        lambda self, _command: {'status': 'ok', 'ast_kind': 'TranslationUnitDecl', 'inner_count': 1, 'payload': AST_PAYLOAD},
    )

    registered = client.post('/repos', json={'name': 'cpp_clang_frontend_repo', 'root_path': repo_root}).json()
    run = client.post(f"/repos/{registered['id']}/index", json={'mode': 'full'}).json()
    definition = client.post(
        f"/repos/{registered['id']}/graph/definition",
        json={'qualified_name': 'src.math.demo.multiply'},
    ).json()

    rows = app.state.services['repo'].metadata.list_tu_observations(registered['id'], 'src/math.cpp')

    assert run['status'] == 'succeeded'
    assert definition['items']
    assert definition['items'][0]['qualified_name'] == 'src.math.demo.multiply'
    assert rows
    assert rows[0]['extractor_kind'] == 'cpp_clang_ast'
    assert rows[0]['observation_json']['ast_kind'] == 'TranslationUnitDecl'
