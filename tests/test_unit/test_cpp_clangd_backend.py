from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from config import CppConfig
from extractors.cpp.clangd_backend import ClangdBackend
from extractors.cpp.compile_db import CompileCommand


def test_clangd_backend_probe(monkeypatch, tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    binary = tmp_path / 'clangd'
    binary.write_text('', encoding='utf-8')
    binary.chmod(0o755)
    monkeypatch.setenv('CODE_RAG_CPP_CLANGD_BIN', binary.as_posix())
    monkeypatch.setattr('extractors.cpp.clangd_backend.subprocess.run', lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout='Ubuntu clangd version 15.0.7\n', stderr=''))

    backend = ClangdBackend(repo.as_posix(), CppConfig())
    probe = backend.probe()

    assert probe['status'] == 'clangd_ready'
    assert 'clangd version' in probe['version']


def test_clangd_backend_check_builds_command(monkeypatch, tmp_path):
    repo = tmp_path / 'repo'
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'main.cpp').write_text('int main() { return 0; }\n', encoding='utf-8')
    binary = tmp_path / 'clangd'
    binary.write_text('', encoding='utf-8')
    binary.chmod(0o755)
    monkeypatch.setenv('CODE_RAG_CPP_CLANGD_BIN', binary.as_posix())
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout='ok', stderr='')

    monkeypatch.setattr('extractors.cpp.clangd_backend.subprocess.run', fake_run)
    backend = ClangdBackend(repo.as_posix(), CppConfig())
    result = backend.check(CompileCommand(directory=repo.as_posix(), file='src/main.cpp', arguments=['clang++', '-c', 'src/main.cpp']), compile_commands_dir=repo.as_posix())

    assert result['status'] == 'ok'
    assert '--check=' in ' '.join(calls[0])
    assert f'--compile-commands-dir={repo.as_posix()}' in calls[0]
