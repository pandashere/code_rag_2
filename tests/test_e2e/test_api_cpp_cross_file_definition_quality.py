from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'math.hpp').write_text(
        '#pragma once\n'
        'namespace demo {\n'
        'int multiply(int a, int b);\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'src' / 'math.cpp').write_text(
        '#include "math.hpp"\n'
        'namespace demo {\n'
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


def test_api_header_qualified_name_can_resolve_source_definition(client, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_def_quality_api_repo')
    registered = client.post('/repos', json={'name': 'cpp_def_quality_api', 'root_path': repo_root}).json()
    client.post(f"/repos/{registered['id']}/index", json={'mode': 'full'})

    result = client.post(
        f"/repos/{registered['id']}/graph/definition",
        json={'qualified_name': 'include.math.demo.multiply'},
    ).json()
    qualified_names = [item['qualified_name'] for item in result['items']]

    assert 'include.math.demo.multiply' in qualified_names
    assert 'src.math.demo.multiply' in qualified_names
