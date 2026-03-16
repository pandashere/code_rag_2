from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'a.cpp').write_text('int a() { return 1; }\n', encoding='utf-8')
    (root / 'src' / 'b.cpp').write_text('int b() { return 2; }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/a.cpp", "command": "clang++ -DA=1 -c src/a.cpp -o a.o"},'
        '{"directory": "%s", "file": "src/b.cpp", "command": "clang++ -DB=1 -c src/b.cpp -o b.o"}]' % (root.as_posix(), root.as_posix()),
        encoding='utf-8',
    )
    return root.as_posix()


def test_single_file_compile_command_drift_stays_incremental(app, tmp_path):
    repo_root = Path(build_cpp_repo(tmp_path / 'cpp_cmd_diff_repo'))
    repo = app.state.services['repo'].register('cpp_cmd_diff_repo', repo_root.as_posix())
    first = app.state.services['indexing'].start(repo['id'], mode='incremental')

    (repo_root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/a.cpp", "command": "clang++ -DA=2 -c src/a.cpp -o a.o"},'
        '{"directory": "%s", "file": "src/b.cpp", "command": "clang++ -DB=1 -c src/b.cpp -o b.o"}]' % (repo_root.as_posix(), repo_root.as_posix()),
        encoding='utf-8',
    )

    second = app.state.services['indexing'].start(repo['id'], mode='incremental')

    assert first['status'] == 'succeeded'
    assert second['status'] == 'succeeded'
    assert second['mode'] == 'incremental'
    assert second['stats_json']['files_processed'] >= 1
