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


def test_header_change_reindexes_including_source(app, tmp_path):
    repo_root = Path(build_cpp_repo(tmp_path / 'cpp_header_repo'))
    repo = app.state.services['repo'].register('cpp_header_repo', repo_root.as_posix())
    app.state.services['indexing'].start(repo['id'], mode='full')

    header = repo_root / 'include' / 'math.hpp'
    header.write_text(header.read_text(encoding='utf-8') + '\n// changed\n', encoding='utf-8')

    rerun = app.state.services['indexing'].start(repo['id'], mode='incremental')
    observations = app.state.services['repo'].metadata.list_tu_observations(repo['id'])
    observed_files = {row['file_path'] for row in observations if row['run_id'] == rerun['id']}

    assert rerun['status'] == 'succeeded'
    assert rerun['stats_json']['files_processed'] >= 2
    assert 'include/math.hpp' in observed_files or 'src/math.cpp' in observed_files
