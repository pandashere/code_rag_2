#!/usr/bin/env python3
from __future__ import annotations

import os

try:
    from scripts.mcp_server_common import build_adapter, create_fastmcp_server
except ModuleNotFoundError:
    from mcp_server_common import build_adapter, create_fastmcp_server


def build_http_server() :
    host = os.environ.get('CODE_RAG_MCP_HTTP_HOST', '127.0.0.1')
    port = int(os.environ.get('CODE_RAG_MCP_HTTP_PORT', '8765'))
    mount_path = os.environ.get('CODE_RAG_MCP_HTTP_PATH', '/')
    streamable_http_path = os.environ.get('CODE_RAG_MCP_HTTP_STREAM_PATH', '/')
    adapter, _runtime = build_adapter()
    adapter.ensure_repo()
    return create_fastmcp_server(adapter, host=host, port=port, mount_path=mount_path, streamable_http_path=streamable_http_path)


def main() -> None:
    server = build_http_server()
    server.run('streamable-http')


if __name__ == '__main__':
    main()
