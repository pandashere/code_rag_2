from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('int helper() { return 1; }\nint multiply() { return helper(); }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_coverage_and_query_expose_mainline_summary(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_summary_repo')
    repo = app.state.services['repo'].register('cpp_summary_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    coverage = app.state.services['repo'].coverage(repo['id'])
    query = app.state.services['query'].search(repo['id'], 'multiply')

    assert coverage['cpp_mainline_summary'] is not None
    assert coverage['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
    assert query['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
    assert query['cpp_mainline_summary']['atomic_backend'] in {'clangd_primary', 'graph', 'clangd'}
