from __future__ import annotations

from mcp.server import MCPServer
from mcp.session_store import SessionStore


def create_mcp_server(services: dict, idle_timeout_minutes: int = 30) -> MCPServer:
    return MCPServer(services, SessionStore(idle_timeout_minutes=idle_timeout_minutes))
