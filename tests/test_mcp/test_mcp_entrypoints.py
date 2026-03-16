from __future__ import annotations

import importlib.util
from pathlib import Path


def test_generic_stdio_entrypoint_exists():
    path = Path('scripts/mcp_stdio_server.py')
    assert path.exists()
    spec = importlib.util.spec_from_file_location('mcp_stdio_server', path)
    assert spec is not None


def test_legacy_opencode_entrypoint_still_exists():
    path = Path('scripts/opencode_mcp_server.py')
    assert path.exists()
    content = path.read_text(encoding='utf-8')
    assert 'mcp_stdio_server' in content


def test_http_mcp_entrypoint_exists():
    path = Path('scripts/mcp_http_server.py')
    assert path.exists()
    content = path.read_text(encoding='utf-8')
    assert 'build_http_server' in content
