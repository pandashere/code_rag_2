from __future__ import annotations

from extractors.cpp.clangd_backend import ClangdBackend
from extractors.cpp.compile_db import compile_command_file_hashes, compile_commands_hash, find_compile_commands, load_compile_commands
from extractors.cpp.driver import ClangDriver
from extractors.cpp.tooling_binary import CppToolingBinary
from pathlib import Path
from typing import Any

from config import AppConfig
from indexing.change_detector import ChangeDetector
from storage.metadata_db import MetadataDB


class RepositoryValidator:
    def __init__(self, metadata: MetadataDB, config: AppConfig) -> None:
        self.metadata = metadata
        self.config = config
        self.detector = ChangeDetector(config)

    def validate(self, root_path: str, config_json: dict | None = None) -> tuple[str, str | None]:
        result = self.inspect(root_path, config_json)
        return result['status'], result['message']

    def inspect(self, root_path: str, config_json: dict | None = None) -> dict[str, Any]:
        path = Path(root_path)
        if not path.exists() or not path.is_dir():
            return {'status': 'error', 'message': 'root_path 不存在或不可读', 'language_support': {}}
        try:
            path.resolve(strict=True)
        except Exception as exc:
            return {'status': 'error', 'message': str(exc), 'language_support': {}}
        files = self.detector.discover_files(root_path)
        if not files:
            return {'status': 'error', 'message': '排除规则导致可索引文件数为 0', 'language_support': {}}

        python_files = [item for item in files if item.endswith(('.py', '.pyi'))]
        cpp_support = self._discover_cpp_support(root_path, files)
        language_support: dict[str, Any] = {}
        if cpp_support['detected']:
            language_support['cpp'] = cpp_support

        if python_files and not cpp_support['detected']:
            return {'status': 'ok', 'message': None, 'language_support': language_support}
        if python_files and cpp_support['detected']:
            if cpp_support['mainline_status'] == 'ready':
                return {'status': 'ok', 'message': None, 'language_support': language_support}
            if cpp_support['compile_db_status'] != 'found':
                message = '检测到 C/C++ 文件，但 compile_commands.json 缺失或不完整；当前将以 Python 主链为主，C/C++ 走降级 fallback 路径'
            else:
                message = '检测到 C/C++ 文件和 compile_commands.json，但 clangd 不可用；当前将以 Python 主链为主，C/C++ 走 graph/fallback 路径'
            return {'status': 'warning', 'message': message, 'language_support': language_support}
        if cpp_support['detected']:
            if cpp_support['mainline_status'] == 'ready':
                return {
                    'status': 'ok',
                    'message': None,
                    'language_support': language_support,
                }
            if cpp_support['compile_db_status'] == 'found':
                return {
                    'status': 'warning',
                    'message': '仓库检测到 C/C++ 文件和 compile_commands.json，但 clangd 不可用；当前将走 graph/fallback 降级路径',
                    'language_support': language_support,
                }
            return {
                'status': 'warning',
                'message': '仓库检测到 C/C++ 文件但缺少 compile_commands.json；当前将走 graph/fallback 降级路径',
                'language_support': language_support,
            }
        return {'status': 'warning', 'message': '仓库未发现 Python 文件，将主要走通用 chunk 路径', 'language_support': language_support}

    def _discover_cpp_support(self, root_path: str, files: list[str]) -> dict[str, Any]:
        source_exts = {item.lower() for item in self.config.cpp.source_extensions}
        header_exts = {item.lower() for item in self.config.cpp.header_extensions}
        source_files = [item for item in files if Path(item).suffix.lower() in source_exts]
        header_files = [item for item in files if Path(item).suffix.lower() in header_exts]
        detected = bool(source_files or header_files)
        compile_db_path = find_compile_commands(root_path, self.config.cpp)
        compile_db_status = 'missing'
        compile_db_entries = 0
        smoke = {'status': 'not_applicable'}
        tooling_probe = CppToolingBinary(root_path, self.config.cpp).probe() if detected else {'status': 'not_applicable'}
        clangd_probe = ClangdBackend(root_path, self.config.cpp).probe() if detected else {'status': 'not_applicable'}
        if compile_db_path:
            compile_db_status = 'found'
            compile_db_entries, smoke = self._inspect_compile_commands(root_path, compile_db_path)
            if smoke['status'] == 'invalid':
                compile_db_status = 'invalid'
        mainline_status = 'unavailable'
        maturity = None
        if detected:
            if compile_db_status == 'found' and clangd_probe.get('status') == 'clangd_ready':
                mainline_status = 'ready'
                maturity = 'L2'
            elif compile_db_status == 'found':
                mainline_status = 'degraded'
                maturity = 'L1'
            else:
                mainline_status = 'degraded'
                maturity = 'L0'
        return {
            'detected': detected,
            'maturity': maturity,
            'semantic_mainline': 'clangd' if detected else None,
            'mainline_status': mainline_status,
            'legacy_extractor_mode': self.config.cpp.legacy_extractor_mode,
            'experimental_extractors_enabled': bool(self.config.cpp.experimental_extractors_enabled),
            'source_file_count': len(source_files),
            'header_file_count': len(header_files),
            'compile_db_status': compile_db_status,
            'compile_db_path': compile_db_path,
            'compile_db_entries': compile_db_entries,
            'compile_db_hash': compile_commands_hash(root_path, compile_db_path) if compile_db_path and compile_db_status == 'found' else None,
            'compile_command_file_hashes': compile_command_file_hashes(root_path, compile_db_path) if compile_db_path and compile_db_status == 'found' else {},
            'tooling_binary': tooling_probe,
            'clangd': clangd_probe,
            'sample_tu_parse': smoke,
        }

    def _inspect_compile_commands(self, root_path: str, relative_path: str) -> tuple[int, dict[str, Any]]:
        try:
            commands = load_compile_commands(root_path, relative_path)
        except Exception as exc:
            return 0, {'status': 'invalid', 'reason': f'invalid_compile_db:{exc}'}
        if not commands:
            return 0, {'status': 'invalid', 'reason': 'empty_compile_db'}
        command = commands[0]
        entry_file = Path(command.file)
        if not entry_file.is_absolute():
            entry_file = (Path(command.directory) / entry_file).resolve()
        if not entry_file.exists():
            return len(commands), {'status': 'invalid', 'reason': 'entry_file_missing'}
        if not self.config.cpp.validation_smoke_enabled:
            return len(commands), {'status': 'skipped', 'reason': 'smoke_disabled'}
        probe = ClangDriver(timeout_seconds=5).probe(command)
        return len(commands), probe
