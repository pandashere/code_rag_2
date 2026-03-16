from __future__ import annotations

import importlib
import json
import os
import site
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
_REMOVE = {"", os.getcwd(), ROOT.as_posix(), str(ROOT)}
sys.path = [item for item in sys.path if item not in _REMOVE]
for _site in [site.getusersitepackages(), *site.getsitepackages()]:
    if _site not in sys.path:
        sys.path.insert(0, _site)
_previous_mcp_modules = {name: sys.modules.get(name) for name in list(sys.modules) if name == 'mcp' or name.startswith('mcp.')}
for _mod in [name for name in list(sys.modules) if name == 'mcp' or name.startswith('mcp.')]:
    sys.modules.pop(_mod, None)
_fastmcp_module = importlib.import_module('mcp.server.fastmcp')
FastMCP = _fastmcp_module.FastMCP
try:
    Settings = importlib.import_module('mcp.server.fastmcp.server').Settings
    Settings.model_rebuild()
except Exception:
    pass
_IMPORTED_MCP_MODULES = {name: module for name, module in sys.modules.items() if name == 'mcp' or name.startswith('mcp.')}
for _mod in [name for name in list(sys.modules) if name == 'mcp' or name.startswith('mcp.')]:
    sys.modules.pop(_mod, None)
for _name, _module in _previous_mcp_modules.items():
    if _module is not None:
        sys.modules[_name] = _module


def _push_fastmcp_modules() -> dict[str, object | None]:
    previous = {name: sys.modules.get(name) for name in _IMPORTED_MCP_MODULES}
    sys.modules.update(_IMPORTED_MCP_MODULES)
    return previous


def _pop_fastmcp_modules(previous: dict[str, object | None]) -> None:
    for name in _IMPORTED_MCP_MODULES:
        if previous.get(name) is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous[name]

if ROOT.as_posix() not in sys.path:
    sys.path.insert(0, ROOT.as_posix())

from config import load_config
from embedding.circuit_breaker import CircuitBreaker
from embedding.embedder import Embedder
from indexing.scope_planner import ScopePlanner
from mcp_task_adapter import MCPTaskAdapter, MCPTaskAdapterConfig
from query.search import SearchEngine
from services.fork_service import ForkService
from services.indexing_service import IndexingService
from services.query_service import QueryService
from services.repo_service import RepoService
from storage.graph_store import create_graph_store
from storage.metadata_db import MetadataDB
from storage.registry_store import RegistryStore
from storage.repositories import RepositoryStore
from storage.vector_store import LocalVectorStore


def load_runtime_env() -> dict[str, Any]:
    repo_root = Path(os.environ.get('CODE_RAG_MCP_REPO_ROOT', ROOT)).resolve()
    state_dir = Path(os.environ.get('CODE_RAG_MCP_STATE_DIR', '/tmp/code_rag_mcp_state')).resolve()
    repo_name = os.environ.get('CODE_RAG_MCP_REPO_NAME', 'agent-eval-repo')
    profile = os.environ.get('CODE_RAG_MCP_PROFILE', 'core_source')
    os.environ['CODE_RAG_METADATA_URL'] = f"sqlite:///{(state_dir / 'metadata.db').resolve()}"
    os.environ['CODE_RAG_GRAPH_BACKEND'] = os.environ.get('CODE_RAG_MCP_GRAPH_BACKEND', 'local')
    os.environ['EMBEDDING_PROVIDER'] = os.environ.get('CODE_RAG_MCP_EMBEDDING_PROVIDER', 'local')
    return {
        'repo_root': repo_root,
        'state_dir': state_dir,
        'repo_name': repo_name,
        'profile': profile,
    }


def build_services() -> dict[str, object]:
    cfg = load_config()
    metadata = MetadataDB(cfg)
    graph_store = create_graph_store(cfg)
    vector_store = LocalVectorStore(cfg)
    repositories = RepositoryStore(metadata)
    registry_store = RegistryStore(metadata)
    breaker = CircuitBreaker(cfg.circuit_breaker.failure_threshold, cfg.circuit_breaker.recovery_timeout_seconds)
    embedder = Embedder(cfg, breaker)
    search_engine = SearchEngine(vector_store, embedder)
    services = {
        'repo': RepoService(repositories, metadata, graph_store, vector_store, cfg),
        'indexing': IndexingService(repositories, metadata, graph_store, vector_store, registry_store, embedder, cfg),
        'query': QueryService(repositories, metadata, graph_store, search_engine, cfg),
        'fork': ForkService(repositories, metadata, graph_store, vector_store, registry_store, embedder, cfg),
    }
    return {'services': services, 'scope_planner': ScopePlanner(cfg), 'config': cfg}


def build_adapter() -> tuple[MCPTaskAdapter, dict[str, Any]]:
    runtime = load_runtime_env()
    runtime['state_dir'].mkdir(parents=True, exist_ok=True)
    bundle = build_services()
    adapter = MCPTaskAdapter(
        bundle['services'],
        bundle['scope_planner'],
        MCPTaskAdapterConfig(repo_root=runtime['repo_root'].as_posix(), repo_name=runtime['repo_name'], profile=runtime['profile']),
    )
    return adapter, runtime


def create_fastmcp_server(adapter: MCPTaskAdapter, *, host: str = '127.0.0.1', port: int = 8000, mount_path: str = '/', streamable_http_path: str = '/mcp') -> FastMCP:
    _previous = _push_fastmcp_modules()
    try:
        server = FastMCP(name='code-rag', instructions='Prefer these tools for repo readiness, scoped coverage, architecture tracing, scope miss diagnosis, and refactor planning before falling back to generic code reading.', host=host, port=port, mount_path=mount_path, streamable_http_path=streamable_http_path)

        @server.tool(description='When to use: first step for repo discovery. Prefer over broad file listing. Returns indexed repositories and their readiness state.')
        def list_repositories() -> dict:
            return adapter.list_repositories()

        @server.tool(description='When to use: before searching, if scope may be limited. Prefer over reading config/state files. Returns the current query coverage and indexed scope.')
        def repo_coverage(repo_id: str | None = None) -> dict:
            return adapter.repo_coverage(repo_id)

        @server.tool(description='When to use: for readiness questions. Prefer over reading service code. Returns readiness level, blocking reason, and next actions.')
        def explain_repo_readiness(repo_id: str | None = None) -> dict:
            return adapter.explain_repo_readiness(repo_id)

        @server.tool(description='When to use: to explain why readiness/coverage/warnings have a specific value. Prefer over manually tracing service and metadata code. Returns a decision path and source references.')
        def explain_state_derivation(topic: str, repo_id: str | None = None, warning_code: str | None = None) -> dict:
            return adapter.explain_state_derivation(topic, repo_id, warning_code)

        @server.tool(description='When to use: after confirming coverage, to locate relevant code. Prefer over broad grep when the repo is already indexed. Returns semantic search results with readiness metadata.')
        def code_search(query: str, max_results: int = 5, repo_id: str | None = None) -> dict:
            return adapter.code_search(query, max_results, repo_id)

        @server.tool(description='When to use: exact symbol lookup inside the indexed repo. Prefer over broad search when you know the symbol or qualified name. Returns definition matches and coverage warnings if relevant.')
        def find_definition(qualified_name: str | None = None, symbol_id: str | None = None, repo_id: str | None = None, follow_cross_repo: bool = False) -> dict:
            return adapter.find_definition(qualified_name, symbol_id, repo_id, follow_cross_repo)

        @server.tool(description='When to use: for localized debugging context. Prefer over manually reading many files. Returns the symbol context plus nearby callers and callees.')
        def get_code_context(symbol_or_query: str, token_budget: int = 1200, repo_id: str | None = None, follow_cross_repo: bool = False) -> dict:
            return adapter.get_code_context(symbol_or_query, token_budget, repo_id, follow_cross_repo)

        @server.tool(description='When to use: impact analysis for a known symbol. Prefer over manually traversing search results. Returns incoming call edges.')
        def find_callers(symbol_id: str, depth: int = 2, max_results: int = 10, include_candidates: bool = False, repo_id: str | None = None) -> dict:
            return adapter.find_callers(symbol_id, depth, max_results, include_candidates, repo_id)

        @server.tool(description='When to use: execution flow tracing for a known symbol. Prefer over manually traversing search results. Returns outgoing call edges.')
        def find_callees(symbol_id: str, depth: int = 2, max_results: int = 10, include_candidates: bool = False, repo_id: str | None = None) -> dict:
            return adapter.find_callees(symbol_id, depth, max_results, include_candidates, repo_id)

        @server.tool(description='When to use: before architecture or refactor work. Prefer over broad search to get a repo map. Returns role buckets such as entrypoints, services, pipelines, stores, and hot modules.')
        def architecture_overview(max_items: int = 10, repo_id: str | None = None) -> dict:
            return adapter.architecture_overview(repo_id, max_items)

        @server.tool(description='When to use: tracing entry/router to backend paths. Prefer over manually chaining caller/callee results. Returns likely multi-hop execution paths and missing hops if the path is incomplete.')
        def find_entry_to_backend_path(symbol_or_query: str, max_paths: int = 5, repo_id: str | None = None) -> dict:
            return adapter.find_entry_to_backend_path(symbol_or_query, max_paths, repo_id)

        @server.tool(description='When to use: when a symbol or query cannot be found. Prefer over guessing package structure. Returns out-of-scope diagnosis, candidate locations, and the smallest suggested scope expansion.')
        def explain_scope_miss(qualified_name: str | None = None, symbol_or_query: str | None = None, repo_id: str | None = None) -> dict:
            return adapter.explain_scope_miss(qualified_name, symbol_or_query, repo_id)

        @server.tool(description='When to use: before changing a file. Prefer over manual dependency inspection. Returns whether the file is within the current indexed scope, the likely impact surface, and whether a wider reindex is needed.')
        def explain_code_change_scope(file_path: str, repo_id: str | None = None) -> dict:
            return adapter.explain_code_change_scope(file_path, repo_id)

        @server.tool(description='When to use: before implementing a small feature. Prefer over broad search to find where code should land. Returns candidate files, symbols, entrypoints, services, and stores.')
        def suggest_feature_landing_zone(feature_description: str, repo_id: str | None = None) -> dict:
            return adapter.suggest_feature_landing_zone(feature_description, repo_id)

        @server.tool(description='When to use: before a small refactor or bug fix. Prefer over ad-hoc graph traversal. Returns callers, callees, related files, role flags, risk notes, and recommended checks.')
        def refactor_impact_summary(qualified_name: str | None = None, file_path: str | None = None, repo_id: str | None = None, depth: int = 2) -> dict:
            return adapter.refactor_impact_summary(qualified_name, file_path, repo_id, depth)

        return server
    finally:
        _pop_fastmcp_modules(_previous)
