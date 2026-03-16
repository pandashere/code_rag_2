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


def test_cpp_compile_db_drift_keeps_incremental_for_single_file_change(app, tmp_path):
    repo_root = Path(build_cpp_repo(tmp_path / 'cpp_drift_repo'))
    repo = app.state.services['repo'].register('cpp_drift_repo', repo_root.as_posix())
    first = app.state.services['indexing'].start(repo['id'], mode='incremental')

    compile_db = repo_root / 'compile_commands.json'
    compile_db.write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -DNDEBUG -c src/math.cpp -o math.o"}]' % repo_root.as_posix(),
        encoding='utf-8',
    )

    second = app.state.services['indexing'].start(repo['id'], mode='incremental')
    refreshed = app.state.services['repo'].get(repo['id'])

    assert first['status'] == 'succeeded'
    assert second['status'] == 'succeeded'
    assert second['mode'] == 'incremental'
    assert refreshed['config_json']['_system']['language_support']['cpp']['compile_db_hash']
