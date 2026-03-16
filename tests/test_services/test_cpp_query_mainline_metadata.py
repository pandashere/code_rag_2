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


def test_cpp_query_annotations_include_mainline_metadata(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_query_meta_repo')
    repo = app.state.services['repo'].register('cpp_query_meta_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    result = app.state.services['query'].search(repo['id'], 'multiply')

    assert result['language'] == 'cpp'
    assert result['semantic_mainline'] == 'clangd'
    assert result['mainline_status'] in {'ready', 'degraded'}
    assert result['atomic_backend'] in {'clangd_primary', 'graph', 'clangd'}
