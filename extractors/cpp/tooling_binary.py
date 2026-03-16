from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from config import CppConfig
from extractors.cpp.compile_db import CompileCommand
from extractors.cpp.tooling_protocol import normalize_tooling_response


class CppToolingBinary:

    def _runtime_env(self) -> dict[str, str]:
        env = dict(os.environ)
        extra = os.getenv('CODE_RAG_CPP_TOOLING_LD_LIBRARY_PATH')
        paths: list[str] = []
        if extra:
            paths.extend([item for item in extra.split(':') if item])
        for candidate in self.cpp_config.tooling_runtime_library_candidates:
            path = Path(candidate).expanduser().resolve()
            if path.exists() and path.is_dir():
                paths.append(path.as_posix())
        if paths:
            current = env.get('LD_LIBRARY_PATH', '')
            merged = ':'.join([*paths, *(item for item in current.split(':') if item)])
            env['LD_LIBRARY_PATH'] = merged
        return env

    def __init__(self, repo_root: str, cpp_config: CppConfig, timeout_seconds: int = 20) -> None:
        self.repo_root = repo_root
        self.cpp_config = cpp_config
        self.timeout_seconds = timeout_seconds

    def locate(self) -> Path | None:
        root = Path(self.repo_root).resolve()
        env_path = os.getenv('CODE_RAG_CPP_TOOLING_BIN')
        if env_path:
            candidate = Path(env_path).resolve()
            if candidate.exists() and candidate.is_file():
                return candidate
        autodetect = os.getenv('CODE_RAG_CPP_TOOLING_AUTODETECT', '').lower() in {'1', 'true', 'yes', 'on'}
        if not autodetect:
            return None
        for candidate in self.cpp_config.tooling_binary_candidates:
            path = (root / candidate).resolve()
            if path.exists() and path.is_file():
                return path
        return None

    def probe(self) -> dict[str, Any]:
        binary = self.locate()
        if not binary:
            return {'status': 'tooling_binary_missing'}
        try:
            result = subprocess.run([binary.as_posix(), '--version'], capture_output=True, text=True, timeout=5, check=False, env=self._runtime_env())
        except Exception as exc:
            return {'status': 'tooling_binary_unavailable', 'reason': str(exc), 'binary': binary.as_posix()}
        line = (result.stdout or result.stderr or '').splitlines()[0] if (result.stdout or result.stderr) else ''
        if result.returncode == 0:
            return {'status': 'tooling_binary_ready', 'binary': binary.as_posix(), 'version': line, 'libtooling_enabled': 'libtooling-enabled' in line}
        return {'status': 'tooling_binary_unavailable', 'binary': binary.as_posix(), 'reason': line or f'returncode={result.returncode}'}

    def observe(self, command: CompileCommand) -> dict[str, Any]:
        binary = self.locate()
        if not binary:
            return {'status': 'tooling_binary_missing'}
        payload = {
            'directory': command.directory,
            'file': command.file,
            'arguments': command.arguments,
            'output': command.output,
        }
        try:
            result = subprocess.run(
                [binary.as_posix(), '--stdin-command'],
                input=json.dumps(payload, ensure_ascii=False),
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
                env=self._runtime_env(),
            )
        except Exception as exc:
            return {'status': 'tooling_binary_failed', 'reason': str(exc), 'binary': binary.as_posix()}
        if result.returncode != 0:
            return {'status': 'tooling_binary_failed', 'binary': binary.as_posix(), 'stderr': (result.stderr or '')[:1000], 'returncode': result.returncode}
        try:
            payload = json.loads(result.stdout)
            return normalize_tooling_response(payload)
        except Exception as exc:
            return {'status': 'tooling_binary_failed', 'binary': binary.as_posix(), 'reason': f'invalid_json:{exc}', 'stdout_prefix': (result.stdout or '')[:500]}
