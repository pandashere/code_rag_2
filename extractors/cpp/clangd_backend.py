from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from config import CppConfig
from extractors.cpp.clangd_lsp import ClangdLspClient
from extractors.cpp.compile_db import CompileCommand


def _workspace_item_to_payload(item: dict[str, Any], repo_root: str, expected_query: str | None = None) -> dict[str, Any]:
    name = item.get('name') or ''
    container = item.get('containerName') or ''
    location = item.get('location') or {}
    uri = location.get('uri') or ''
    file_path = uri.replace('file://', '') if uri.startswith('file://') else uri
    combined = _normalized_cpp_qn(repo_root, file_path, container, name) if file_path else (f"{container}.{name}" if container else name)
    rng = location.get('range') or {}
    start = rng.get('start') or {}
    score = 1.0 if expected_query and combined == expected_query else 0.5
    return {
        'qualified_name': combined,
        'name': name,
        'file_path': file_path,
        'kind': 'symbol',
        'line_start': int(start.get('line', 0)) + 1,
        'score': score,
        'source': 'clangd_workspace_symbol',
    }


def _type_item_to_payload(item: dict[str, Any], repo_root: str = "", relation: str = "ancestor") -> dict[str, Any]:
    if repo_root in {'ancestor', 'descendant'} and relation == 'ancestor':
        relation = repo_root
        repo_root = ''
    uri = item.get('uri') or ''
    file_path = uri.replace('file://', '') if uri.startswith('file://') else uri
    detail = item.get('detail') or ''
    if repo_root and file_path:
        qualified = _normalized_cpp_qn(repo_root, file_path, detail, item.get('name') or '')
    else:
        qualified = f"{detail}.{item.get('name')}" if detail else item.get('name')
    return {'qualified_name': qualified, 'file_path': file_path, 'kind': 'symbol', 'relation': relation, 'source': 'clangd_type_hierarchy'}


def _call_item_to_payload(item: dict[str, Any], repo_root: str = "") -> dict[str, Any]:
    uri = item.get('uri') or ''
    file_path = uri.replace('file://', '') if uri.startswith('file://') else uri
    detail = item.get('detail') or ''
    if repo_root and file_path:
        qualified = _normalized_cpp_qn(repo_root, file_path, detail, item.get('name') or '')
    else:
        qualified = f"{detail}.{item.get('name')}" if detail else item.get('name')
    return {'qualified_name': qualified, 'file_path': file_path, 'kind': 'symbol', 'source': 'clangd_call_hierarchy'}




def _resolve_repo_path(repo_root: str, file_path: str) -> str:
    path = Path(file_path)
    if path.is_absolute():
        return path.as_posix()
    return (Path(repo_root).resolve() / path).resolve().as_posix()

def _normalized_cpp_qn(repo_root: str, file_path: str, detail: str, name: str) -> str:
    rel = file_path
    root = Path(repo_root).resolve()
    try:
        rel = Path(file_path).resolve().relative_to(root).as_posix()
    except Exception:
        rel = file_path.replace('\\', '/').lstrip('/')
    path = Path(rel)
    module_name = rel[:-len(path.suffix)] if path.suffix else rel
    module_name = module_name.replace('/', '.').replace('\\', '.')
    if detail == module_name or (detail and detail.startswith(module_name + '.')):
        return f"{detail}.{name}"
    if detail:
        return f"{module_name}.{detail}.{name}"
    return f"{module_name}.{name}"



class ClangdBackend:
    def __init__(self, repo_root: str, cpp_config: CppConfig, timeout_seconds: int = 20) -> None:
        self.repo_root = repo_root
        self.cpp_config = cpp_config
        self.timeout_seconds = timeout_seconds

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
            env['LD_LIBRARY_PATH'] = ':'.join([*paths, *(item for item in current.split(':') if item)])
        return env

    def locate(self) -> Path | None:
        env_path = os.getenv('CODE_RAG_CPP_CLANGD_BIN')
        if env_path:
            candidate = Path(env_path).expanduser().resolve()
            if candidate.exists() and candidate.is_file():
                return candidate
        for candidate in self.cpp_config.clangd_binary_candidates:
            path = Path(candidate).expanduser().resolve()
            if path.exists() and path.is_file():
                return path
        return None

    def probe(self) -> dict[str, Any]:
        binary = self.locate()
        if not binary:
            return {'status': 'clangd_missing'}
        try:
            result = subprocess.run([binary.as_posix(), '--version'], capture_output=True, text=True, timeout=5, check=False, env=self._runtime_env())
        except Exception as exc:
            return {'status': 'clangd_unavailable', 'reason': str(exc), 'binary': binary.as_posix()}
        line = (getattr(result, 'stdout', '') or getattr(result, 'stderr', '') or '').splitlines()[0] if (getattr(result, 'stdout', '') or getattr(result, 'stderr', '')) else ''
        if getattr(result, 'returncode', 0) == 0:
            return {'status': 'clangd_ready', 'binary': binary.as_posix(), 'version': line}
        return {'status': 'clangd_unavailable', 'binary': binary.as_posix(), 'reason': line or f'returncode={getattr(result, "returncode", 1)}'}

    def check(self, command: CompileCommand, compile_commands_dir: str | None = None) -> dict[str, Any]:
        binary = self.locate()
        if not binary:
            return {'status': 'clangd_missing'}
        target = Path(command.file)
        if not target.is_absolute():
            target = (Path(command.directory) / target).resolve()
        cc_dir = compile_commands_dir or command.directory
        args = [binary.as_posix(), f'--compile-commands-dir={cc_dir}', f'--check={target.as_posix()}']
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=self.timeout_seconds, check=False, env=self._runtime_env())
        except Exception as exc:
            return {'status': 'clangd_failed', 'reason': str(exc), 'binary': binary.as_posix()}
        return {
            'status': 'ok' if result.returncode == 0 else 'clangd_failed',
            'binary': binary.as_posix(),
            'returncode': result.returncode,
            'stdout': (getattr(result, 'stdout', '') or '')[:2000],
            'stderr': (getattr(result, 'stderr', '') or '')[:2000],
            'command': args,
        }



    def _ready_binary(self) -> str | None:
        probe = self.probe()
        if probe.get('status') != 'clangd_ready':
            return None
        binary = probe.get('binary')
        if binary:
            return str(binary)
        located = self.locate()
        return located.as_posix() if located else None

    def workspace_symbol_candidates(self, repo_root: str, query: str, limit: int = 20) -> list[dict[str, Any]]:
        binary = self._ready_binary()
        if not binary:
            return []
        with ClangdLspClient(binary, repo_root, timeout_seconds=self.timeout_seconds) as client:
            init = client.initialize(repo_root)
            if init.get('error'):
                return []
            client.initialized()
            items = [_workspace_item_to_payload(item, repo_root, query) for item in client.workspace_symbol(query)]
            client.shutdown()
            items.sort(key=lambda item: item['score'], reverse=True)
            return items[:limit]

    def definition_candidates(self, repo_root: str, qualified_name: str, limit: int = 10) -> list[dict[str, Any]]:
        binary = self._ready_binary()
        if not binary:
            return []
        with ClangdLspClient(binary, repo_root, timeout_seconds=self.timeout_seconds) as client:
            init = client.initialize(repo_root)
            if init.get('error'):
                return []
            client.initialized()
            symbols = client.workspace_symbol(qualified_name)
            items = []
            seen: set[tuple[str, int, int]] = set()
            for item in symbols:
                payload = _workspace_item_to_payload(item, repo_root, qualified_name)
                file_path = payload['file_path']
                line = payload['line_start']
                character = 0
                if file_path:
                    try:
                        client.did_open(_resolve_repo_path(repo_root, file_path))
                        definitions = client.definition(file_path, line, character)
                    except Exception:
                        definitions = []
                else:
                    definitions = []
                if definitions:
                    for candidate in definitions:
                        target_uri = candidate.get('uri') or ''
                        target_path = target_uri.replace('file://', '') if target_uri.startswith('file://') else target_uri
                        target_range = candidate.get('range') or {}
                        target_start = target_range.get('start') or {}
                        key = (target_path, int(target_start.get('line', 0)), int(target_start.get('character', 0)))
                        if key in seen:
                            continue
                        seen.add(key)
                        items.append({**payload, 'file_path': target_path, 'line_start': int(target_start.get('line', 0)) + 1, 'score': max(float(payload['score']), 0.9), 'source': 'clangd_definition'})
                else:
                    key = (file_path, line, character)
                    if key in seen:
                        continue
                    seen.add(key)
                    items.append(payload)
            client.shutdown()
            return sorted(items, key=lambda item: item['score'], reverse=True)[:limit]

    def hierarchy_candidates(self, repo_root: str, file_path: str, line: int, character: int) -> list[dict[str, Any]]:
        binary = self._ready_binary()
        if not binary:
            return []
        with ClangdLspClient(binary, repo_root, timeout_seconds=self.timeout_seconds) as client:
            init = client.initialize(repo_root)
            if init.get('error'):
                return []
            client.initialized()
            client.did_open(_resolve_repo_path(repo_root, file_path))
            items = client.prepare_type_hierarchy(file_path, line, character)
            if not items:
                client.shutdown()
                return []
            root = items[0]
            supers = client.type_hierarchy_supertypes(root)
            subs = client.type_hierarchy_subtypes(root)
            client.shutdown()
            payload = []
            for item in supers:
                payload.append(_type_item_to_payload(item, repo_root, 'ancestor'))
            for item in subs:
                payload.append(_type_item_to_payload(item, repo_root, 'descendant'))
            return payload

    def call_hierarchy_candidates(self, repo_root: str, file_path: str, line: int, character: int, direction: str) -> list[dict[str, Any]]:
        binary = self._ready_binary()
        if not binary:
            return []
        with ClangdLspClient(binary, repo_root, timeout_seconds=self.timeout_seconds) as client:
            init = client.initialize(repo_root)
            if init.get('error'):
                return []
            client.initialized()
            client.did_open(_resolve_repo_path(repo_root, file_path))
            items = client.prepare_call_hierarchy(file_path, line, character)
            if not items:
                client.shutdown()
                return []
            root = items[0]
            calls = client.incoming_calls(root) if direction == 'incoming' else client.outgoing_calls(root)
            client.shutdown()
            payload = []
            for item in calls:
                target = item.get('from') if direction == 'incoming' else item.get('to')
                if not isinstance(target, dict):
                    continue
                payload.append(_call_item_to_payload(target, repo_root))
            return payload
