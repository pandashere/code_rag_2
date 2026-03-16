from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'math.hpp').write_text(
        '#pragma once\n'
        'namespace demo {\n'
        'int multiply(int a, int b);\n'
        'int run();\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'src' / 'math.cpp').write_text(
        '#include "math.hpp"\n'
        'namespace demo {\n'
        'int multiply(int a, int b) {\n'
        '    return a * b;\n'
        '}\n'
        'int run() {\n'
        '    return multiply(2, 3);\n'
        '}\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -Iinclude -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_repo_callers_and_callees_are_available(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_calls_repo')
    repo = app.state.services['repo'].register('cpp_calls_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    run_def = app.state.services['query'].definition(repo['id'], qualified_name='src.math.demo.run')
    multiply_def = app.state.services['query'].definition(repo['id'], qualified_name='src.math.demo.multiply')
    run_symbol_id = run_def['items'][0]['symbol_id']
    multiply_symbol_id = multiply_def['items'][0]['symbol_id']

    callees = app.state.services['query'].callees(repo['id'], run_symbol_id, depth=1, include_candidates=True, limit=10)
    callers = app.state.services['query'].callers(repo['id'], multiply_symbol_id, depth=1, include_candidates=True, limit=10)

    assert any(item['qualified_name'] == 'src.math.demo.multiply' for item in callees['items'])
    assert any(item['qualified_name'] == 'src.math.demo.run' for item in callers['items'])
