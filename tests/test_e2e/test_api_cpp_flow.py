from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'math.hpp').write_text(
        '#pragma once\n'
        'namespace demo {\n'
        'class Calculator {\n'
        'public:\n'
        '    int add(int a, int b);\n'
        '};\n'
        'int multiply(int a, int b);\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'src' / 'math.cpp').write_text(
        '#include "math.hpp"\n'
        'namespace demo {\n'
        'int Calculator::add(int a, int b) {\n'
        '    return a + b;\n'
        '}\n'
        'int multiply(int a, int b) {\n'
        '    return a * b;\n'
        '}\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -Iinclude -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_api_cpp_register_index_and_definition(client, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_repo_api')
    registered = client.post('/repos', json={'name': 'cpp_api_repo', 'root_path': repo_root}).json()

    assert registered['validation_status'] in {'ok', 'warning'}

    run = client.post(f"/repos/{registered['id']}/index", json={'mode': 'full'}).json()
    repo = client.get(f"/repos/{registered['id']}").json()
    coverage = client.get(f"/repos/{registered['id']}/coverage").json()
    definition = client.post(
        f"/repos/{registered['id']}/graph/definition",
        json={'qualified_name': 'src.math.demo.multiply'},
    ).json()

    assert run['status'] == 'succeeded'
    assert repo['readiness_level'] == 'full_ready'
    assert repo['language_support']['cpp']['detected'] is True
    assert coverage['language_support']['cpp']['detected'] is True
    assert definition['items']
    assert definition['items'][0]['qualified_name'] == 'src.math.demo.multiply'
