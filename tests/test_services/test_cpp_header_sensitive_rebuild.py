from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'math.hpp').write_text('int multiply(int a, int b);\n', encoding='utf-8')
    (root / 'src' / 'math.cpp').write_text('#include "math.hpp"\nint multiply(int a, int b) { return a * b; }\n', encoding='utf-8')
    (root / 'src' / 'other.cpp').write_text('int other() { return 7; }\n', encoding='utf-8')
    return root.as_posix()


def test_header_change_without_compile_db_forces_full_processing(app, tmp_path):
    repo_root = Path(build_cpp_repo(tmp_path / 'cpp_header_full_repo'))
    repo = app.state.services['repo'].register('cpp_header_full_repo', repo_root.as_posix())
    first = app.state.services['indexing'].start(repo['id'], mode='full')

    header = repo_root / 'include' / 'math.hpp'
    header.write_text(header.read_text(encoding='utf-8') + '\n// changed\n', encoding='utf-8')

    rerun = app.state.services['indexing'].start(repo['id'], mode='incremental')

    assert first['status'] == 'succeeded'
    assert rerun['status'] == 'succeeded'
    assert rerun['stats_json']['files_processed'] == 3
