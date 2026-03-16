#!/usr/bin/env python3
from __future__ import annotations

try:
    from scripts.mcp_server_common import build_adapter, create_fastmcp_server
except ModuleNotFoundError:
    from mcp_server_common import build_adapter, create_fastmcp_server


def main() -> None:
    adapter, _runtime = build_adapter()
    adapter.ensure_repo()
    server = create_fastmcp_server(adapter)
    server.run('stdio')


if __name__ == '__main__':
    main()
