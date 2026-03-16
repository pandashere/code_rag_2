from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from config import AppConfig
from indexing.validation import RepositoryValidator
from storage.metadata_db import MetadataDB


def make_validator(tmp_path) -> RepositoryValidator:
    config = AppConfig()
    config.metadata_db.url = f"sqlite:///{tmp_path / 'metadata.db'}"
    return RepositoryValidator(MetadataDB(config), config)


def test_cpp_validator_detects_compile_commands_and_tooling_ready(tmp_path, monkeypatch):
    repo = tmp_path / 'cpp_repo'
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'main.cpp').write_text('int main() { return 0; }\n', encoding='utf-8')
    (repo / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/main.cpp", "command": "clang++ -I. -c src/main.cpp -o main.o"}]' % repo.as_posix(),
        encoding='utf-8',
    )

    monkeypatch.setattr('extractors.cpp.driver.shutil.which', lambda _cmd: '/usr/bin/clang++')
    monkeypatch.setattr('extractors.cpp.driver.subprocess.run', lambda *args, **kwargs: SimpleNamespace(stdout='clang version 18.0.0\n', stderr=''))

    result = make_validator(tmp_path).inspect(repo.as_posix())

    assert result['status'] in {'ok', 'warning'}
    cpp = result['language_support']['cpp']
    assert cpp['detected'] is True
    assert cpp['compile_db_status'] == 'found'
    assert cpp['semantic_mainline'] == 'clangd'
    assert cpp['mainline_status'] in {'ready', 'degraded'}
    assert cpp['maturity'] in {'L1', 'L2'}
    assert cpp['compile_db_path'] == 'compile_commands.json'
    assert cpp['sample_tu_parse']['status'] == 'tooling_ready'
    assert cpp['tooling_binary']['status'] in {'tooling_binary_missing', 'tooling_binary_ready', 'not_applicable'}
    assert cpp['clangd']['status'] in {'clangd_missing', 'clangd_ready', 'not_applicable', 'clangd_unavailable'}


def test_cpp_validator_reports_missing_compile_db(tmp_path):
    repo = tmp_path / 'cpp_repo_missing_db'
    (repo / 'include').mkdir(parents=True, exist_ok=True)
    (repo / 'include' / 'api.hpp').write_text('int api();\n', encoding='utf-8')

    result = make_validator(tmp_path).inspect(repo.as_posix())

    assert result['status'] == 'warning'
    assert 'compile_commands.json' in (result['message'] or '')
    assert result['language_support']['cpp']['mainline_status'] == 'degraded'
    cpp = result['language_support']['cpp']
    assert cpp['detected'] is True
    assert cpp['compile_db_status'] == 'missing'


def test_cpp_validator_marks_mixed_repo_warning_when_cpp_has_no_compile_db(tmp_path):
    repo = tmp_path / 'mixed_repo'
    (repo / 'pkg').mkdir(parents=True, exist_ok=True)
    (repo / 'native').mkdir(parents=True, exist_ok=True)
    (repo / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (repo / 'pkg' / 'app.py').write_text('def run():\n    return 1\n', encoding='utf-8')
    (repo / 'native' / 'module.cpp').write_text('int answer() { return 42; }\n', encoding='utf-8')

    result = make_validator(tmp_path).inspect(repo.as_posix())

    assert result['status'] == 'warning'
    assert result['language_support']['cpp']['detected'] is True
    assert result['language_support']['cpp']['semantic_mainline'] == 'clangd'
