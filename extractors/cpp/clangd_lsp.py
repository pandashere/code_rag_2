from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, BinaryIO


def _encode_message(payload: dict[str, Any]) -> bytes:
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    return f'Content-Length: {len(body)}\r\n\r\n'.encode('ascii') + body


def _read_message(stream: BinaryIO) -> dict[str, Any]:
    headers: dict[str, str] = {}
    while True:
        line = stream.readline()
        if not line:
            raise EOFError('clangd closed the stream')
        if line in {b'\r\n', b'\n'}:
            break
        key, value = line.decode('ascii').split(':', 1)
        headers[key.strip().lower()] = value.strip()
    length = int(headers['content-length'])
    payload = stream.read(length)
    if len(payload) != length:
        raise EOFError('short read from clangd')
    return json.loads(payload.decode('utf-8'))


def _path_to_uri(path: str) -> str:
    return Path(path).resolve().as_uri()


def _uri_to_path(uri: str) -> str:
    return uri.replace('file://', '') if uri.startswith('file://') else uri


class ClangdLspClient:
    def __init__(self, binary: str, cwd: str, timeout_seconds: int = 10) -> None:
        self.binary = binary
        self.cwd = cwd
        self.timeout_seconds = timeout_seconds
        self.process: subprocess.Popen[bytes] | None = None
        self._next_id = 1

    def __enter__(self) -> ClangdLspClient:
        self.process = subprocess.Popen(
            [self.binary, '--background-index=false'],
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self.process and self.process.stdin:
                self.notify('exit', None)
        except Exception:
            pass
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except Exception:
                self.process.kill()

    def initialize(self, root_path: str) -> dict[str, Any]:
        root_uri = _path_to_uri(root_path)
        return self.request(
            'initialize',
            {
                'processId': None,
                'rootUri': root_uri,
                'capabilities': {},
                'clientInfo': {'name': 'code-rag-cpp', 'version': '0.1'},
                'workspaceFolders': [{'uri': root_uri, 'name': Path(root_path).name}],
            },
        )

    def request(self, method: str, params: Any) -> dict[str, Any]:
        if not self.process or not self.process.stdin or not self.process.stdout:
            raise RuntimeError('clangd client not started')
        request_id = self._next_id
        self._next_id += 1
        self.process.stdin.write(_encode_message({'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params}))
        self.process.stdin.flush()
        while True:
            message = _read_message(self.process.stdout)
            if message.get('id') == request_id:
                return message

    def notify(self, method: str, params: Any) -> None:
        if not self.process or not self.process.stdin:
            raise RuntimeError('clangd client not started')
        self.process.stdin.write(_encode_message({'jsonrpc': '2.0', 'method': method, 'params': params}))
        self.process.stdin.flush()


    def initialized(self) -> None:
        self.notify('initialized', {})

    def shutdown(self) -> dict[str, Any]:
        return self.request('shutdown', None)

    def workspace_symbol(self, query: str) -> list[dict[str, Any]]:
        result = self.request('workspace/symbol', {'query': query})
        return list(result.get('result') or [])

    def did_open(self, file_path: str, language_id: str = 'cpp') -> None:
        text = Path(file_path).read_text(encoding='utf-8', errors='ignore')
        self.notify('textDocument/didOpen', {
            'textDocument': {
                'uri': _path_to_uri(file_path),
                'languageId': language_id,
                'version': 1,
                'text': text,
            }
        })

    def definition(self, file_path: str, line: int, character: int) -> list[dict[str, Any]]:
        result = self.request('textDocument/definition', {
            'textDocument': {'uri': _path_to_uri(file_path)},
            'position': {'line': max(line - 1, 0), 'character': max(character, 0)},
        })
        payload = result.get('result') or []
        if isinstance(payload, dict):
            return [payload]
        return list(payload)


    def declaration(self, file_path: str, line: int, character: int) -> list[dict[str, Any]]:
        result = self.request('textDocument/declaration', {
            'textDocument': {'uri': _path_to_uri(file_path)},
            'position': {'line': max(line - 1, 0), 'character': max(character, 0)},
        })
        payload = result.get('result') or []
        if isinstance(payload, dict):
            return [payload]
        return list(payload)


    def prepare_type_hierarchy(self, file_path: str, line: int, character: int) -> list[dict[str, Any]]:
        result = self.request('textDocument/prepareTypeHierarchy', {
            'textDocument': {'uri': _path_to_uri(file_path)},
            'position': {'line': max(line - 1, 0), 'character': max(character, 0)},
        })
        payload = result.get('result') or []
        return list(payload) if isinstance(payload, list) else ([payload] if payload else [])

    def type_hierarchy_supertypes(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        result = self.request('typeHierarchy/supertypes', {'item': item})
        payload = result.get('result') or []
        return list(payload) if isinstance(payload, list) else []

    def type_hierarchy_subtypes(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        result = self.request('typeHierarchy/subtypes', {'item': item})
        payload = result.get('result') or []
        return list(payload) if isinstance(payload, list) else []

    def prepare_call_hierarchy(self, file_path: str, line: int, character: int) -> list[dict[str, Any]]:
        result = self.request('textDocument/prepareCallHierarchy', {
            'textDocument': {'uri': _path_to_uri(file_path)},
            'position': {'line': max(line - 1, 0), 'character': max(character, 0)},
        })
        payload = result.get('result') or []
        return list(payload) if isinstance(payload, list) else ([payload] if payload else [])

    def incoming_calls(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        result = self.request('callHierarchy/incomingCalls', {'item': item})
        payload = result.get('result') or []
        return list(payload) if isinstance(payload, list) else []

    def outgoing_calls(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        result = self.request('callHierarchy/outgoingCalls', {'item': item})
        payload = result.get('result') or []
        return list(payload) if isinstance(payload, list) else []
