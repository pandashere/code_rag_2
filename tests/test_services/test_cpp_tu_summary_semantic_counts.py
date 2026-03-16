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


def test_cpp_tu_summary_includes_semantic_counts(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_tu_semantic_repo')
    repo = app.state.services['repo'].register('cpp_tu_semantic_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    summary = app.state.services['repo'].coverage(repo['id'])['tu_observation_summary']

    assert 'semantic_counts' in summary
    assert any(key in summary['semantic_counts'] for key in {'legacy_graph', 'clangd_mainline'})
