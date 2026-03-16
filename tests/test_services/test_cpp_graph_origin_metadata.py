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


def test_cpp_graph_nodes_include_origin_metadata(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_origin_repo')
    repo = app.state.services['repo'].register('cpp_origin_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    result = app.state.services['query'].definition(repo['id'], qualified_name='src.math.multiply')
    assert result['items']
    metadata = result['items'][0].get('metadata') or {}
    assert metadata['graph_origin'].startswith('cpp_')
    assert metadata['graph_derivation'] == 'legacy_graph'
