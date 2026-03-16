#!/usr/bin/env python3
from __future__ import annotations

import os
import site
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_REMOVE = {"", os.getcwd(), ROOT.as_posix()}
sys.path = [item for item in sys.path if item not in _REMOVE]
for _site in [site.getusersitepackages(), *site.getsitepackages()]:
    if _site not in sys.path:
        sys.path.insert(0, _site)

from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent.parent
if ROOT.as_posix() not in sys.path:
    sys.path.insert(0, ROOT.as_posix())

from third_party_index_baselines import BaselineConfig, SemanticIndexBaseline

REPO_ROOT = Path(os.environ.get('CODE_RAG_MCP_REPO_ROOT', Path.cwd())).resolve()
STATE_DIR = Path(os.environ.get('CODE_RAG_SEM_INDEX_STATE_DIR', '/tmp/code_rag_sem_index_state')).resolve()
PROFILE = os.environ.get('CODE_RAG_MCP_PROFILE', 'core_source')

baseline = SemanticIndexBaseline(BaselineConfig(repo_root=REPO_ROOT.as_posix(), state_dir=STATE_DIR.as_posix(), profile=PROFILE))
server = FastMCP(name='code-semantic-index', instructions='Semantic index baseline for code retrieval. Prefer these tools before broad grep when comparing third-party semantic indexing.')


@server.tool(description='Show the scope and scale of the semantic index baseline.')
def semantic_index_info() -> dict:
    return baseline.info()


@server.tool(description='Semantic search over local hash embeddings and a FAISS index.')
def semantic_index_search(query: str, max_results: int = 5) -> dict:
    return baseline.search(query, max_results)


if __name__ == '__main__':
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    baseline.ensure_index()
    server.run('stdio')
