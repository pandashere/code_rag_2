from __future__ import annotations

from pathlib import Path


def test_repo_register_persists_cpp_validation_details(app, tmp_path):
    repo_root = tmp_path / 'cpp_repo'
    (repo_root / 'src').mkdir(parents=True, exist_ok=True)
    (repo_root / 'src' / 'main.cpp').write_text('int main() { return 0; }\n', encoding='utf-8')
    (repo_root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/main.cpp", "command": "clang++ -I. -c src/main.cpp -o main.o"}]' % repo_root.as_posix(),
        encoding='utf-8',
    )

    repo = app.state.services['repo'].register('cpp_repo', repo_root.as_posix())
    fetched = app.state.services['repo'].get(repo['id'])
    coverage = app.state.services['repo'].coverage(repo['id'])

    cpp = fetched['config_json']['_system']['language_support']['cpp']
    assert fetched['language_support']['cpp']['detected'] is True
    assert cpp['detected'] is True
    assert cpp['compile_db_path'] == 'compile_commands.json'
    assert cpp['source_file_count'] == 1
    assert cpp['semantic_mainline'] == 'clangd'
    assert cpp['mainline_status'] in {'ready', 'degraded'}
    assert coverage['language_support']['cpp']['detected'] is True
