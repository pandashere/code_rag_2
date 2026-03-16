from __future__ import annotations

from io import BytesIO

from extractors.cpp.clangd_lsp import _encode_message, _read_message


def test_clangd_lsp_message_roundtrip():
    encoded = _encode_message({'jsonrpc': '2.0', 'id': 1, 'method': 'workspace/symbol', 'params': {'query': 'foo'}})
    decoded = _read_message(BytesIO(encoded))
    assert decoded['method'] == 'workspace/symbol'
    assert decoded['params']['query'] == 'foo'
