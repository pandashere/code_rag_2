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


def test_cpp_alias_edges_materialize_after_index(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_alias_edge_repo')
    repo = app.state.services['repo'].register('cpp_alias_edge_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    graph = app.state.services['repo'].graph_store._load_graph(repo['id'])
    alias_edges = [edge for edge in graph['edges'] if edge['type'] == 'ALIAS_OF']

    assert alias_edges
    assert any(edge['source'] != edge['target'] for edge in alias_edges)
