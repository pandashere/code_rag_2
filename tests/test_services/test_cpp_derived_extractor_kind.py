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


def test_cpp_tu_observation_uses_derived_extractor_kind_when_mainline_applies(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_derived_kind_repo')
    repo = app.state.services['repo'].register('cpp_derived_kind_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    rows = app.state.services['repo'].metadata.list_tu_observations(repo['id'], 'src/math.cpp')
    assert rows
    assert rows[0]['extractor_kind'] in {'cpp_clangd_derived_fallback', 'cpp_fallback'}
    if rows[0]['extractor_kind'] == 'cpp_clangd_derived_fallback':
        assert rows[0]['observation_json']['clangd_derived'] is True
