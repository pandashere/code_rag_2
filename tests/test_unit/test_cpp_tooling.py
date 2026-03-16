from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from config import CppConfig
from extractors.cpp.compile_db import CompileCommand, find_compile_command_for_file, find_compile_commands, find_compile_commands_for_file, load_compile_commands, summarize_compile_commands
from extractors.cpp.driver import ClangDriver


def test_find_and_load_compile_commands(tmp_path):
    repo = tmp_path / 'repo'
    (repo / 'build').mkdir(parents=True, exist_ok=True)
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'main.cpp').write_text('int main() { return 0; }\n', encoding='utf-8')
    (repo / 'build' / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/main.cpp", "arguments": ["clang++", "-I.", "-c", "src/main.cpp", "-o", "main.o"]}]' % repo.as_posix(),
        encoding='utf-8',
    )

    relative = find_compile_commands(repo.as_posix(), CppConfig())
    commands = load_compile_commands(repo.as_posix(), relative)
    summary = summarize_compile_commands(repo.as_posix(), relative)

    assert relative == 'build/compile_commands.json'
    assert len(commands) == 1
    assert commands[0].compiler == 'clang++'
    assert summary['entry_count'] == 1
    assert 'clang++' in summary['compilers']


def test_clang_driver_builds_ast_dump_command(monkeypatch, tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    entry_file = repo / 'main.cpp'
    entry_file.write_text('int main() { return 0; }\n', encoding='utf-8')
    command = CompileCommand(
        directory=repo.as_posix(),
        file='main.cpp',
        arguments=['ccache', 'clang++', '-Iinclude', '-c', 'main.cpp', '-o', 'main.o'],
    )
    monkeypatch.setattr('extractors.cpp.driver.shutil.which', lambda cmd: f'/usr/bin/{cmd}')

    built = ClangDriver().build_ast_dump_command(command)

    assert built[0] == '/usr/bin/clang++'
    assert '-Xclang' in built
    assert '-ast-dump=json' in built
    assert '-o' not in built
    assert 'main.o' not in built


def test_clang_driver_probe_reports_tooling_ready(monkeypatch, tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    command = CompileCommand(
        directory=repo.as_posix(),
        file='main.cpp',
        arguments=['clang++', '-c', 'main.cpp'],
    )
    monkeypatch.setattr('extractors.cpp.driver.shutil.which', lambda cmd: f'/usr/bin/{cmd}')
    monkeypatch.setattr('extractors.cpp.driver.subprocess.run', lambda *args, **kwargs: SimpleNamespace(stdout='clang version 18.1.0\n', stderr=''))

    probe = ClangDriver().probe(command)

    assert probe['status'] == 'tooling_ready'
    assert probe['compiler'] == 'clang++'


def test_clang_driver_ast_dump_json_success(monkeypatch, tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    command = CompileCommand(
        directory=repo.as_posix(),
        file='main.cpp',
        arguments=['clang++', '-Iinclude', '-c', 'main.cpp'],
    )
    driver = ClangDriver()
    monkeypatch.setattr(driver, 'probe', lambda _command: {'status': 'tooling_ready', 'compiler': 'clang++', 'resolved_compiler': '/usr/bin/clang++'})
    monkeypatch.setattr('extractors.cpp.driver.subprocess.run', lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout='{"kind":"TranslationUnitDecl","inner":[]}', stderr=''))

    result = driver.ast_dump_json(command)

    assert result['status'] == 'ok'
    assert result['ast_kind'] == 'TranslationUnitDecl'
    assert result['inner_count'] == 0



def test_find_compile_command_for_file_matches_relative_source(tmp_path):
    repo = tmp_path / 'repo'
    (repo / 'build').mkdir(parents=True, exist_ok=True)
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'main.cpp').write_text('int main() { return 0; }\n', encoding='utf-8')
    (repo / 'build' / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/main.cpp", "arguments": ["clang++", "-c", "src/main.cpp"]}]' % repo.as_posix(),
        encoding='utf-8',
    )

    command = find_compile_command_for_file(repo.as_posix(), 'build/compile_commands.json', 'src/main.cpp')

    assert command is not None
    assert command.file == 'src/main.cpp'



def test_find_compile_commands_for_file_returns_multiple_matches(tmp_path):
    repo = tmp_path / 'repo'
    (repo / 'build').mkdir(parents=True, exist_ok=True)
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'main.cpp').write_text('int main() { return 0; }\n', encoding='utf-8')
    (repo / 'build' / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/main.cpp", "arguments": ["clang++", "-DDEBUG", "-c", "src/main.cpp"]},'
        '{"directory": "%s", "file": "src/main.cpp", "arguments": ["clang++", "-DNDEBUG", "-c", "src/main.cpp"]}]' % (repo.as_posix(), repo.as_posix()),
        encoding='utf-8',
    )

    commands = find_compile_commands_for_file(repo.as_posix(), 'build/compile_commands.json', 'src/main.cpp')

    assert len(commands) == 2
