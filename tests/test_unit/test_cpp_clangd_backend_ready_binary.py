from __future__ import annotations

from pathlib import Path

from extractors.cpp.clangd_backend import ClangdBackend


class _DummyClient:
    def __init__(self, *args, **kwargs):
        pass
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return None
    def initialize(self, root_path):
        return {'result': {}}
    def initialized(self):
        return None
    def workspace_symbol(self, query):
        return []
    def shutdown(self):
        return None


def test_clangd_backend_uses_locate_when_probe_has_no_binary(monkeypatch, tmp_path):
    backend = ClangdBackend(tmp_path.as_posix(), cpp_config=type('Cfg', (), {'clangd_binary_candidates': [], 'tooling_runtime_library_candidates': []})())
    monkeypatch.setattr(backend, 'probe', lambda: {'status': 'clangd_ready'})
    monkeypatch.setattr(backend, 'locate', lambda: Path('/tmp/clangd'))
    monkeypatch.setattr('extractors.cpp.clangd_backend.ClangdLspClient', _DummyClient)

    items = backend.workspace_symbol_candidates(tmp_path.as_posix(), 'multiply', limit=5)
    assert items == []
