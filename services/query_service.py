from __future__ import annotations

from time import perf_counter
import os
from typing import Any

from api.errors import DomainError
from config import AppConfig
from extractors.cpp.clangd_backend import ClangdBackend
from observability.metrics import GLOBAL_METRICS
from query.planner import QueryPlanner
from query.search import SearchEngine
from query.trace import TraceEngine
from query.xrepo import CrossRepoResolver
from services.coverage_logic import build_base_warnings, build_coverage_scope, build_empty_result_warning, collect_run_state, compute_readiness_level
from services.cpp_backend_logic import build_cpp_backend_snapshot, build_cpp_mainline_summary, resolve_cpp_atomic_backend
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB
from storage.repositories import RepositoryStore


class QueryService:
    def __init__(self, repositories: RepositoryStore, metadata: MetadataDB, graph_store: LocalGraphStore, search_engine: SearchEngine, config: AppConfig | None = None) -> None:
        self.repositories = repositories
        self.metadata = metadata
        self.graph_store = graph_store
        self.search_engine = search_engine
        self.config = config or AppConfig()
        self.clangd_backend = ClangdBackend(".", self.config.cpp)
        self.trace_engine = TraceEngine(metadata, graph_store)
        self.xrepo = CrossRepoResolver(metadata, graph_store)
        self.planner = QueryPlanner(metadata, graph_store, search_engine, self.trace_engine, self.xrepo)

    def _query_state(self, repo_id: str) -> dict[str, Any]:
        repo = self.repositories.get(repo_id)
        if not repo:
            raise DomainError('REPO_NOT_FOUND', f"Repository '{repo_id}' not found")
        if repo.get('lifecycle_status') == 'deleting':
            raise DomainError('REPO_DELETING', f"Repository '{repo_id}' is deleting")
        if repo.get('is_ephemeral') and repo.get('expires_at') and repo['expires_at'] <= self.metadata.now():
            raise DomainError('FORK_EXPIRED', f"Repository '{repo_id}' has expired")

        run_state = collect_run_state(self.metadata, repo_id)
        readiness_level = compute_readiness_level(repo, run_state, self.metadata.now())
        if readiness_level == 'indexing' and run_state['active_run']:
            raise DomainError('REPO_NOT_READY', f"Repository '{repo_id}' is still indexing", {'run_id': run_state['active_run']['id'], 'readiness_level': 'indexing'})
        if readiness_level not in {'partial_ready', 'scoped_ready', 'full_ready'}:
            raise DomainError('REPO_NOT_READY', f"Repository '{repo_id}' is not ready")

        run = run_state['full_run'] or run_state['scoped_run'] or run_state['active_run'] or run_state['partial_run']
        progress = self.metadata.get_index_progress(repo_id, run['id']) if run else None
        scope = self.metadata.get_index_scope(repo_id, run['id']) if run else None
        coverage_scope = build_coverage_scope(scope, progress, readiness_level, run['id'] if run else None)
        cpp_support = dict((((repo.get('config_json') or {}).get('_system') or {}).get('language_support', {}) or {}).get('cpp') or {})
        cpp_snapshot = None
        if cpp_support.get('detected'):
            tu_summary = self.metadata.summarize_tu_observations(repo_id)
            cpp_snapshot = build_cpp_backend_snapshot(cpp_support, tu_summary, self.config.cpp.backend_preference)
        return {
            'repo': repo,
            'run': run,
            'partial': readiness_level != 'full_ready',
            'readiness_level': readiness_level,
            'coverage_scope': coverage_scope,
            'cpp_backend': cpp_snapshot,
        }

    def _use_clangd(self, state: dict[str, Any]) -> bool:
        return os.getenv('CODE_RAG_CPP_USE_CLANGD', '').lower() in {'1', 'true', 'yes', 'on'} and bool(((state['repo'].get('config_json') or {}).get('_system') or {}).get('language_support', {}).get('cpp', {}).get('detected'))


    def _cpp_backend_mode(self, state: dict[str, Any]) -> str:
        cpp = state.get('cpp_backend') or {}
        return resolve_cpp_atomic_backend(cpp, self.config.cpp.backend_preference)

    def _merge_items(self, primary: list[dict[str, Any]], secondary: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()
        for item in [*primary, *secondary]:
            key = (str(item.get('qualified_name') or ''), str(item.get('file_path') or ''), str(item.get('relation') or item.get('source') or ''))
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
            if len(merged) >= limit:
                break
        return merged

    def _annotate(self, state: dict[str, Any], payload: dict[str, Any], *, empty_result: bool = False) -> dict[str, Any]:
        warnings = [*payload.get('warnings', []), *build_base_warnings(state['readiness_level'], state['coverage_scope'])]
        extra = build_empty_result_warning(state['readiness_level'], state['coverage_scope']) if empty_result else None
        if extra:
            warnings.append(extra)
        annotated = {
            **payload,
            'warnings': warnings,
            'partial': state['partial'],
            'readiness_level': state['readiness_level'],
            'coverage_scope': state['coverage_scope'],
        }
        cpp_backend = state.get('cpp_backend')
        if cpp_backend:
            cpp_mainline_summary = build_cpp_mainline_summary(cpp_backend)
            annotated['cpp_mainline_summary'] = cpp_mainline_summary
            annotated['semantic_mainline'] = cpp_mainline_summary['semantic_mainline']
            annotated['mainline_status'] = cpp_mainline_summary['mainline_status']
            annotated['atomic_backend'] = cpp_mainline_summary['atomic_backend']
            annotated['derived_graph_status'] = cpp_mainline_summary['derived_graph_status']
            annotated['language'] = 'cpp'
            annotated['limitations'] = cpp_mainline_summary['limitations']
        return annotated

    def search(self, repo_id: str, query: str, max_results: int = 10) -> dict:
        state = self._query_state(repo_id)
        started = perf_counter()
        result = self.search_engine.search(repo_id, query, top_k=max_results)
        mode = self._cpp_backend_mode(state)
        should_try_clangd = self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'}
        clangd_items = self.clangd_backend.workspace_symbol_candidates(state['repo']['root_path'], query, limit=max_results) if should_try_clangd else []
        if mode in {'clangd', 'clangd_primary'} and clangd_items:
            result = {'items': self._merge_items(clangd_items, result.get('items', []), max_results), 'search_mode': 'clangd_workspace_symbol'}
        elif mode == 'hybrid' and clangd_items:
            result = {'items': self._merge_items(result.get('items', []), clangd_items, max_results), 'search_mode': result.get('search_mode', 'hybrid')}
        elif self._use_clangd(state) and not result.get('items') and clangd_items:
            result = {'items': clangd_items, 'search_mode': 'clangd_workspace_symbol'}
        GLOBAL_METRICS.record('search_qps', 1)
        GLOBAL_METRICS.observe_latency(perf_counter() - started)
        return self._annotate(state, result, empty_result=not result.get('items'))

    def definition(self, repo_id: str, symbol_id: str | None = None, qualified_name: str | None = None, follow_cross_repo: bool = False) -> dict:
        state = self._query_state(repo_id)
        graph_result = self.planner.find_definition(repo_id, symbol_id=symbol_id, qualified_name=qualified_name, follow_cross_repo=follow_cross_repo)
        mode = self._cpp_backend_mode(state)
        should_try_clangd = qualified_name and (self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'})
        clangd_items = self.clangd_backend.definition_candidates(state['repo']['root_path'], qualified_name) if should_try_clangd else []
        if mode in {'clangd', 'clangd_primary'} and clangd_items:
            items = self._merge_items(clangd_items, graph_result.get('items', []), 10)
            result = {'items': items, 'resolved_by': 'clangd'}
        elif mode == 'hybrid' and clangd_items:
            items = self._merge_items(graph_result.get('items', []), clangd_items, 10)
            result = {'items': items, 'resolved_by': graph_result.get('resolved_by', 'internal')}
        elif self._use_clangd(state) and not graph_result.get('items') and clangd_items:
            result = {'items': clangd_items, 'resolved_by': 'clangd'}
        else:
            result = graph_result
        return self._annotate(state, result, empty_result=not result.get('items'))

    def callers(self, repo_id: str, symbol_id: str, depth: int = 2, include_candidates: bool = False, limit: int = 20) -> dict:
        state = self._query_state(repo_id)
        graph_items = self.graph_store.find_callers(repo_id, symbol_id, depth=depth, include_candidates=include_candidates, limit=limit)
        mode = self._cpp_backend_mode(state)
        clangd_items = []
        symbol = self.graph_store.get_symbol(repo_id, symbol_id)
        if symbol and (self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'}):
            clangd_items = self.clangd_backend.call_hierarchy_candidates(state['repo']['root_path'], symbol['file_path'], int(symbol.get('line_start') or 1), 0, 'incoming')
        if mode in {'clangd', 'clangd_primary'} and clangd_items:
            payload = {'items': self._merge_items(clangd_items, graph_items, limit)}
        elif mode == 'hybrid' and clangd_items:
            payload = {'items': self._merge_items(graph_items, clangd_items, limit)}
        elif self._use_clangd(state) and not graph_items and clangd_items:
            payload = {'items': clangd_items}
        else:
            payload = {'items': graph_items}
        return self._annotate(state, payload, empty_result=not payload['items'])

    def callees(self, repo_id: str, symbol_id: str, depth: int = 2, include_candidates: bool = False, limit: int = 20) -> dict:
        state = self._query_state(repo_id)
        graph_items = self.graph_store.find_callees(repo_id, symbol_id, depth=depth, include_candidates=include_candidates, limit=limit)
        mode = self._cpp_backend_mode(state)
        clangd_items = []
        symbol = self.graph_store.get_symbol(repo_id, symbol_id)
        if symbol and (self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'}):
            clangd_items = self.clangd_backend.call_hierarchy_candidates(state['repo']['root_path'], symbol['file_path'], int(symbol.get('line_start') or 1), 0, 'outgoing')
        if mode in {'clangd', 'clangd_primary'} and clangd_items:
            payload = {'items': self._merge_items(clangd_items, graph_items, limit)}
        elif mode == 'hybrid' and clangd_items:
            payload = {'items': self._merge_items(graph_items, clangd_items, limit)}
        elif self._use_clangd(state) and not graph_items and clangd_items:
            payload = {'items': clangd_items}
        else:
            payload = {'items': graph_items}
        return self._annotate(state, payload, empty_result=not payload['items'])

    def hierarchy(self, repo_id: str, class_symbol_id: str, depth: int = 2, limit: int = 20) -> dict:
        state = self._query_state(repo_id)
        graph_items = self.graph_store.get_class_hierarchy(repo_id, class_symbol_id, depth=depth, limit=limit)
        mode = self._cpp_backend_mode(state)
        clangd_items = []
        symbol = self.graph_store.get_symbol(repo_id, class_symbol_id)
        if symbol and (self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'}):
            clangd_items = self.clangd_backend.hierarchy_candidates(state['repo']['root_path'], symbol['file_path'], int(symbol.get('line_start') or 1), 0)
        if mode in {'clangd', 'clangd_primary'} and clangd_items:
            payload = {'items': self._merge_items(clangd_items, graph_items, limit)}
        elif mode == 'hybrid' and clangd_items:
            payload = {'items': self._merge_items(graph_items, clangd_items, limit)}
        elif self._use_clangd(state) and not graph_items and clangd_items:
            payload = {'items': clangd_items}
        else:
            payload = {'items': graph_items}
        return self._annotate(state, payload, empty_result=not payload['items'])

    def overrides(self, repo_id: str, symbol_id: str, depth: int = 2, limit: int = 20) -> dict:
        state = self._query_state(repo_id)
        payload = {'items': self.graph_store.find_overrides(repo_id, symbol_id, depth=depth, limit=limit)}
        return self._annotate(state, payload, empty_result=not payload['items'])

    def context(self, repo_id: str, symbol_or_query: str, token_budget: int = 1200, follow_cross_repo: bool = False) -> dict:
        state = self._query_state(repo_id)
        payload = self.planner.get_code_context(repo_id, symbol_or_query, token_budget=token_budget, follow_cross_repo=follow_cross_repo)
        mode = self._cpp_backend_mode(state)
        should_try_clangd = self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'}
        clangd_items = self.clangd_backend.workspace_symbol_candidates(state['repo']['root_path'], symbol_or_query, limit=8) if should_try_clangd else []
        if mode in {'clangd', 'clangd_primary'} and clangd_items:
            payload = {**payload, 'items': self._merge_items(clangd_items, payload.get('items', []), 8), 'search_mode': 'clangd_workspace_symbol'}
        elif mode == 'hybrid' and clangd_items:
            payload = {**payload, 'items': self._merge_items(payload.get('items', []), clangd_items, 8)}
        elif self._use_clangd(state) and not payload.get('items') and clangd_items:
            payload = {'items': clangd_items, 'callers': [], 'callees': [], 'related_symbols': [], 'token_usage': 0, 'search_mode': 'clangd_workspace_symbol'}
        return self._annotate(state, payload, empty_result=not payload.get('items'))

    def trace_local(self, repo_id: str, symbol: str, var_name: str) -> dict:
        state = self._query_state(repo_id)
        payload = self.trace_engine.trace_local_variable(repo_id, symbol, var_name)
        return self._annotate(state, payload, empty_result=not payload.get('events'))

    def trace_effect(self, repo_id: str, target: str, direction: str = 'forward', depth: int = 2) -> dict:
        state = self._query_state(repo_id)
        payload = self.trace_engine.trace_effect(repo_id, target, direction=direction, depth=depth)
        return self._annotate(state, payload, empty_result=not payload.get('events'))

    def resolve_cross_repo(self, repo_id: str, symbol_or_callsite: str) -> dict:
        state = self._query_state(repo_id)
        payload = self.xrepo.resolve(repo_id, symbol_or_callsite)
        return self._annotate(state, payload, empty_result=not payload.get('target'))

    def native_binding(self, repo_id: str, symbol: str) -> dict:
        state = self._query_state(repo_id)
        payload = {'items': self.graph_store.get_native_bindings(repo_id, symbol)}
        return self._annotate(state, payload, empty_result=not payload['items'])

    def architecture_overview(self, repo_id: str, max_items: int = 10) -> dict:
        state = self._query_state(repo_id)
        payload = self.planner.architecture_overview(repo_id, limit=max_items)
        mode = self._cpp_backend_mode(state)
        should_try_clangd = self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'}
        if should_try_clangd:
            from query.architecture import classify_symbol_role
            items = self.clangd_backend.workspace_symbol_candidates(state['repo']['root_path'], '', limit=50)
            if items:
                buckets = {'entrypoints': [], 'routers': [], 'services': [], 'pipelines': [], 'stores': [], 'clients': [], 'backends': [], 'managers': [], 'hot_modules': [], 'hot_symbols': []}
                mapping = {'entry': 'entrypoints', 'router': 'routers', 'service': 'services', 'pipeline': 'pipelines', 'store': 'stores', 'client': 'clients', 'backend': 'backends', 'manager': 'managers'}
                for item in items:
                    role_info = classify_symbol_role(item)
                    role = role_info['role']
                    bucket = mapping.get(role)
                    if bucket:
                        buckets[bucket].append({**item, 'role': role, 'confidence': role_info['confidence'], 'why_matched': role_info['why_matched']})
                for key in list(mapping.values()):
                    buckets[key] = buckets[key][:max_items]
                if mode in {'clangd', 'clangd_primary'}:
                    payload = {**payload, **buckets}
                elif mode == 'hybrid':
                    merged = dict(payload)
                    for key, values in buckets.items():
                        if isinstance(values, list):
                            merged[key] = self._merge_items(payload.get(key, []), values, max_items)
                    payload = merged
                elif not any(payload.get(bucket) for bucket in ('entrypoints', 'routers', 'services', 'pipelines', 'stores', 'clients', 'backends', 'managers')):
                    payload = {**payload, **buckets}
        return self._annotate(state, payload)

    def architecture_paths(self, repo_id: str, symbol_or_query: str, max_paths: int = 5) -> dict:
        state = self._query_state(repo_id)
        payload = self.planner.architecture_paths(repo_id, symbol_or_query, max_paths=max_paths)
        mode = self._cpp_backend_mode(state)
        should_try_clangd = self._use_clangd(state) or mode in {'clangd_primary', 'hybrid', 'clangd'}
        clangd_paths = []
        if should_try_clangd:
            defs = self.clangd_backend.definition_candidates(state['repo']['root_path'], symbol_or_query, limit=1)
            if defs:
                start = defs[0]
                outgoing = self.clangd_backend.call_hierarchy_candidates(state['repo']['root_path'], start['file_path'], int(start.get('line_start') or 1), 0, 'outgoing')
                nodes = [{'qualified_name': start['qualified_name'], 'file_path': start['file_path'], 'role': 'symbol'}] + [{'qualified_name': item['qualified_name'], 'file_path': item['file_path'], 'role': 'symbol'} for item in outgoing[:max_paths]]
                edges = []
                for idx in range(len(nodes) - 1):
                    edges.append({'type': 'CALLS', 'source': nodes[idx]['qualified_name'], 'target': nodes[idx + 1]['qualified_name']})
                clangd_paths = [{'reason': 'clangd_call_hierarchy', 'confidence': 0.55 if outgoing else 0.3, 'nodes': nodes, 'edges': edges, 'path_kind': 'symbol_context', 'is_complete_pipeline': False, 'missing_hops': [] if outgoing else ['service']}]
        if mode in {'clangd', 'clangd_primary'} and clangd_paths:
            payload = {'paths': clangd_paths}
        elif mode == 'hybrid' and clangd_paths:
            payload = {'paths': [*payload.get('paths', []), *clangd_paths][:max_paths]}
        elif self._use_clangd(state) and not payload.get('paths') and clangd_paths:
            payload = {'paths': clangd_paths}
        return self._annotate(state, payload, empty_result=not payload.get('paths'))
