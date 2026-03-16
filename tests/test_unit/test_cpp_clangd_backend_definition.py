from __future__ import annotations

from extractors.cpp.clangd_backend import ClangdBackend


class DummyClient:
    def __init__(self, binary: str, cwd: str, timeout_seconds: int = 10) -> None:
        self.binary = binary
        self.cwd = cwd
        self.timeout_seconds = timeout_seconds
        self.opened = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None

    def initialize(self, root_path: str):
        return {'result': {'capabilities': {}}}

    def initialized(self) -> None:
        return None

    def workspace_symbol(self, query: str):
        return [
            {
                'name': 'multiply',
                'containerName': 'src.math.demo',
                'location': {
                    'uri': 'file:///tmp/repo/src/math.cpp',
                    'range': {'start': {'line': 1, 'character': 4}, 'end': {'line': 1, 'character': 12}},
                },
            }
        ]

    def did_open(self, file_path: str, language_id: str = 'cpp') -> None:
        self.opened.append(file_path)

    def definition(self, file_path: str, line: int, character: int):
        return [
            {
                'uri': 'file:///tmp/repo/src/math.cpp',
                'range': {'start': {'line': 1, 'character': 4}, 'end': {'line': 1, 'character': 12}},
            }
        ]

    def shutdown(self):
        return {'result': None}


def test_clangd_backend_definition_candidates_prefers_definition_locations(monkeypatch, tmp_path):
    backend = ClangdBackend(tmp_path.as_posix(), cpp_config=type('Cfg', (), {'clangd_binary_candidates': [], 'tooling_runtime_library_candidates': []})())
    monkeypatch.setattr(backend, 'probe', lambda: {'status': 'clangd_ready', 'binary': '/tmp/clangd'})
    monkeypatch.setattr('extractors.cpp.clangd_backend.ClangdLspClient', DummyClient)

    items = backend.definition_candidates('/tmp/repo', 'src.math.demo.multiply')

    assert items
    assert items[0]['source'] == 'clangd_definition'
    assert items[0]['qualified_name'] == 'src.math.demo.multiply'
    assert items[0]['file_path'] == '/tmp/repo/src/math.cpp' or items[0]['file_path'] == '/tmp/repo/src/math.cpp'.replace('/tmp/repo', '/tmp/repo')
