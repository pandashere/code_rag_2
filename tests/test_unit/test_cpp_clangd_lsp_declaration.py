from __future__ import annotations

from io import BytesIO

from extractors.cpp.clangd_lsp import ClangdLspClient


def test_clangd_lsp_declaration_parses_single_location(monkeypatch):
    messages = iter([
        {'jsonrpc': '2.0', 'id': 1, 'result': {'uri': 'file:///tmp/demo.hpp', 'range': {'start': {'line': 0, 'character': 0}, 'end': {'line': 0, 'character': 4}}}},
    ])

    class _Proc:
        def __init__(self):
            self.stdin = BytesIO()
            self.stdout = BytesIO()
            self.stderr = BytesIO()
        def terminate(self):
            return None
        def wait(self, timeout=1):
            return None

    client = ClangdLspClient('/tmp/clangd', '/tmp')
    client.process = _Proc()
    monkeypatch.setattr('extractors.cpp.clangd_lsp._read_message', lambda stream: next(messages))

    result = client.declaration('/tmp/demo.cpp', 1, 0)
    assert result[0]['uri'] == 'file:///tmp/demo.hpp'
