from __future__ import annotations

import json
from pathlib import Path

from scripts.run_cpp_repo_benchmark import ROOT, materialize_config


def test_materialize_config_rewrites_local_mcp_command_to_repo_absolute(tmp_path):
    repo_root = tmp_path / 'repo'
    repo_root.mkdir(parents=True, exist_ok=True)
    config_path = materialize_config(ROOT / 'examples' / 'benchmarks' / 'opencode' / 'with_mcp_clangd_mainline.example.json', repo_root, 'B_self_mcp_clangd_mainline')
    try:
        data = json.loads(config_path.read_text(encoding='utf-8'))
        command = data['mcp']['code-rag']['command']
        assert command[1] == (ROOT / 'scripts' / 'mcp_stdio_server.py').as_posix()
        assert data['mcp']['code-rag']['environment']['CODE_RAG_MCP_REPO_ROOT'] == repo_root.as_posix()
    finally:
        config_path.unlink(missing_ok=True)
