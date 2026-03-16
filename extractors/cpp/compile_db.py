from __future__ import annotations

import json
import shlex
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from config import CppConfig

_WRAPPER_COMPILERS = {'ccache', 'sccache', 'distcc'}


@dataclass
class CompileCommand:
    directory: str
    file: str
    arguments: list[str]
    output: str | None = None

    @property
    def compiler(self) -> str | None:
        if not self.arguments:
            return None
        first = Path(self.arguments[0]).name
        if first in _WRAPPER_COMPILERS and len(self.arguments) > 1:
            return self.arguments[1]
        return self.arguments[0]

    @property
    def command_hash(self) -> str:
        payload = json.dumps(
            {
                'directory': self.directory,
                'file': self.file,
                'arguments': self.arguments,
                'output': self.output,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode('utf-8')
        return sha256(payload).hexdigest()


def find_compile_commands(root_path: str, cpp_config: CppConfig) -> str | None:
    root = Path(root_path)
    for candidate in cpp_config.compile_commands_candidates:
        path = root / candidate
        if path.exists() and path.is_file():
            return path.relative_to(root).as_posix()
    for path in root.glob('cmake-build-*/compile_commands.json'):
        if path.is_file():
            return path.relative_to(root).as_posix()
    return None


def load_compile_commands(root_path: str, relative_path: str) -> list[CompileCommand]:
    path = Path(root_path) / relative_path
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, list):
        raise ValueError('compile_commands.json must be a list')
    commands: list[CompileCommand] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        directory = str(item.get('directory') or root_path)
        file_path = item.get('file')
        if not file_path:
            continue
        arguments = item.get('arguments')
        if not isinstance(arguments, list):
            command = item.get('command')
            arguments = shlex.split(command) if isinstance(command, str) else []
        if not arguments:
            continue
        commands.append(
            CompileCommand(
                directory=directory,
                file=str(file_path),
                arguments=[str(part) for part in arguments],
                output=str(item.get('output')) if item.get('output') is not None else None,
            )
        )
    return commands


def summarize_compile_commands(root_path: str, relative_path: str) -> dict[str, Any]:
    commands = load_compile_commands(root_path, relative_path)
    return {
        'entry_count': len(commands),
        'files': sorted({Path(command.file).name for command in commands})[:10],
        'compilers': sorted({Path(command.compiler or '').name for command in commands if command.compiler}),
    }



def find_compile_commands_for_file(root_path: str, relative_path: str, target_file: str) -> list[CompileCommand]:
    root = Path(root_path).resolve()
    target = (root / target_file).resolve()
    matches: list[CompileCommand] = []
    for command in load_compile_commands(root_path, relative_path):
        candidate = Path(command.file)
        if not candidate.is_absolute():
            candidate = (Path(command.directory) / candidate).resolve()
        if candidate == target:
            matches.append(command)
    return matches



def find_compile_command_for_file(root_path: str, relative_path: str, target_file: str) -> CompileCommand | None:
    root = Path(root_path).resolve()
    target = (root / target_file).resolve()
    matches = find_compile_commands_for_file(root_path, relative_path, target_file)
    return matches[0] if matches else None



def compile_commands_hash(root_path: str, relative_path: str) -> str:
    path = Path(root_path) / relative_path
    payload = path.read_bytes()
    return sha256(payload).hexdigest()



def compile_command_file_hashes(root_path: str, relative_path: str) -> dict[str, str]:
    grouped: dict[str, list[str]] = {}
    root = Path(root_path).resolve()
    for command in load_compile_commands(root_path, relative_path):
        candidate = Path(command.file)
        if not candidate.is_absolute():
            candidate = (Path(command.directory) / candidate).resolve()
        try:
            rel = candidate.relative_to(root).as_posix()
        except ValueError:
            rel = command.file
        grouped.setdefault(rel, []).append(command.command_hash)
    result: dict[str, str] = {}
    for file_path, hashes in grouped.items():
        payload = json.dumps(sorted(hashes), ensure_ascii=False, sort_keys=True).encode('utf-8')
        result[file_path] = sha256(payload).hexdigest()
    return result
