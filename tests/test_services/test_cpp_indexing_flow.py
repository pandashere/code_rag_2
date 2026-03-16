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


def test_cpp_repo_can_register_index_and_answer_definition(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_repo')
    repo = app.state.services['repo'].register('cpp_repo', repo_root)

    assert repo['validation_status'] in {'warning', 'ok'}

    run = app.state.services['indexing'].start(repo['id'], mode='full')
    fetched = app.state.services['repo'].get(repo['id'])
    definition = app.state.services['query'].definition(repo['id'], qualified_name='src.math.demo.multiply')

    assert run['status'] == 'succeeded'
    assert fetched['readiness_level'] == 'full_ready'
    assert fetched['language_support']['cpp']['detected'] is True
    assert definition['readiness_level'] == 'full_ready'
    assert definition['items']
    assert definition['items'][0]['qualified_name'] == 'src.math.demo.multiply'
