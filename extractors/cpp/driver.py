from __future__ import annotations

import json
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

from extractors.cpp.compile_db import CompileCommand

_AST_DUMP_FLAGS = ['-fsyntax-only', '-Xclang', '-ast-dump=json', '-w']
_DROP_FLAGS_WITH_VALUE = {
    '-o',
    '-MF',
    '-MT',
    '-MQ',
    '-serialize-diagnostics',
    '-dependency-file',
    '--serialize-diagnostics',
}
_DROP_PREFIXES = ('-o',)


class ClangDriver:
    def __init__(self, timeout_seconds: int = 20) -> None:
        self.timeout_seconds = timeout_seconds

    def probe(self, command: CompileCommand) -> dict[str, Any]:
        compiler = command.compiler
        if not compiler:
            return {'status': 'structural_only', 'reason': 'missing_compiler'}
        compiler_name = Path(compiler).name
        resolved = shutil.which(compiler_name) or shutil.which(compiler)
        if not resolved:
            return {'status': 'structural_only', 'reason': 'compiler_unavailable', 'compiler': compiler_name}
        try:
            version = subprocess.run([resolved, '--version'], capture_output=True, text=True, check=False, timeout=5)
        except Exception as exc:
            return {'status': 'structural_only', 'reason': f'compiler_probe_failed:{exc}', 'compiler': compiler_name}
        first_line = (version.stdout or version.stderr or '').splitlines()[0] if (version.stdout or version.stderr) else ''
        return {'status': 'tooling_ready', 'compiler': compiler_name, 'version': first_line, 'resolved_compiler': resolved}

    def build_ast_dump_command(self, command: CompileCommand) -> list[str]:
        compiler = command.compiler
        if not compiler:
            raise ValueError('compile command missing compiler')
        resolved = shutil.which(Path(compiler).name) or shutil.which(compiler) or compiler
        args = self._normalized_arguments(command)
        return [resolved, *args, *_AST_DUMP_FLAGS]

    def ast_dump_json(self, command: CompileCommand) -> dict[str, Any]:
        probe = self.probe(command)
        if probe['status'] != 'tooling_ready':
            return probe
        run_cmd = self.build_ast_dump_command(command)
        try:
            result = subprocess.run(
                run_cmd,
                cwd=command.directory,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except Exception as exc:
            return {'status': 'failed', 'reason': f'ast_dump_failed:{exc}', 'command': run_cmd}
        if result.returncode != 0:
            return {
                'status': 'failed',
                'reason': 'compiler_nonzero',
                'returncode': result.returncode,
                'stderr': (result.stderr or '')[:1000],
                'command': run_cmd,
            }
        try:
            payload = json.loads(result.stdout)
        except Exception as exc:
            return {
                'status': 'failed',
                'reason': f'invalid_ast_json:{exc}',
                'command': run_cmd,
                'stdout_prefix': (result.stdout or '')[:500],
            }
        return {
            'status': 'ok',
            'command': run_cmd,
            'ast_kind': payload.get('kind'),
            'inner_count': len(payload.get('inner', [])) if isinstance(payload.get('inner'), list) else 0,
            'payload': payload,
        }

    def _normalized_arguments(self, command: CompileCommand) -> list[str]:
        args = list(command.arguments)
        if Path(args[0]).name in {'ccache', 'sccache', 'distcc'} and len(args) > 1:
            args = args[1:]
        if args:
            args = args[1:]
        normalized: list[str] = []
        skip_next = False
        for arg in args:
            if skip_next:
                skip_next = False
                continue
            if arg in _DROP_FLAGS_WITH_VALUE:
                skip_next = True
                continue
            if arg.startswith(_DROP_PREFIXES):
                continue
            normalized.append(arg)
        if command.file not in normalized:
            normalized.append(command.file)
        return normalized
