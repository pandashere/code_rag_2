from __future__ import annotations

from scripts.mcp_http_server import build_http_server


def test_http_mcp_server_builds(monkeypatch, tmp_path):
    (tmp_path / 'pkg').mkdir(parents=True, exist_ok=True)
    (tmp_path / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    monkeypatch.setenv('CODE_RAG_MCP_REPO_ROOT', tmp_path.as_posix())
    monkeypatch.setenv('CODE_RAG_MCP_STATE_DIR', (tmp_path / 'state').as_posix())
    monkeypatch.setenv('CODE_RAG_MCP_PROFILE', 'core_source')
    monkeypatch.setenv('CODE_RAG_MCP_HTTP_HOST', '127.0.0.1')
    monkeypatch.setenv('CODE_RAG_MCP_HTTP_PORT', '8765')
    monkeypatch.setenv('CODE_RAG_MCP_HTTP_PATH', '/')
    monkeypatch.setenv('CODE_RAG_MCP_HTTP_STREAM_PATH', '/')

    server = build_http_server()

    assert server is not None
    assert server.settings.host == '127.0.0.1'
    assert server.settings.port == 8765
    assert server.settings.streamable_http_path == '/'
