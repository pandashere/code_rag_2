from __future__ import annotations

from typing import Any

from query.architecture import build_architecture_overview, build_architecture_paths
from query.search import SearchEngine
from query.trace import TraceEngine
from query.xrepo import CrossRepoResolver
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB


class QueryPlanner:
    def __init__(
        self,
        metadata: MetadataDB,
        graph_store: LocalGraphStore,
        search_engine: SearchEngine,
        trace_engine: TraceEngine,
        xrepo: CrossRepoResolver,
    ) -> None:
        self.metadata = metadata
        self.graph_store = graph_store
        self.search_engine = search_engine
        self.trace_engine = trace_engine
        self.xrepo = xrepo

    def find_definition(self, repo_id: str, symbol_id: str | None = None, qualified_name: str | None = None, follow_cross_repo: bool = False) -> dict:
        items = self.graph_store.find_symbol(repo_id, symbol_id=symbol_id, qualified_name=qualified_name)
        if qualified_name and items:
            items = sorted(items, key=lambda item: self._definition_rank(item, qualified_name), reverse=True)
        resolved_by = "internal"
        if not items and follow_cross_repo and qualified_name:
            trace = self.xrepo.resolve(repo_id, qualified_name)
            if trace.get("target"):
                items = [trace["target"]]
                resolved_by = "cross_repo"
        return {"items": items, "resolved_by": resolved_by}

    def _definition_rank(self, item: dict[str, Any], qualified_name: str) -> tuple[int, int, int, int, int]:
        metadata = item.get('metadata') or {}
        exact = 1 if item.get('qualified_name') == qualified_name else 0
        source_kind = metadata.get('source_kind')
        implementation = 1 if source_kind == 'definition' else 0
        declaration = 1 if source_kind == 'declaration' else 0
        alias = 1 if qualified_name in (metadata.get('alias_qualified_names') or []) else 0
        file_path = str(item.get('file_path') or '')
        in_src = 1 if file_path.startswith('src/') else 0
        return (implementation, exact, in_src, declaration, alias)

    def get_code_context(self, repo_id: str, symbol_or_query: str, token_budget: int = 1200, follow_cross_repo: bool = False) -> dict:
        definition = self.find_definition(repo_id, qualified_name=symbol_or_query, follow_cross_repo=follow_cross_repo)
        if definition["items"]:
            items = definition["items"]
            search_mode = "symbol_lookup"
        else:
            search = self.search_engine.search(repo_id, symbol_or_query, top_k=8)
            items = search["items"]
            search_mode = search["search_mode"]
        callers = []
        callees = []
        related_symbols = []
        selected = []
        used = 0
        seen_related: set[tuple[str, str]] = set()
        for item in items:
            body = item.get("content") or item.get("signature") or item.get("qualified_name") or ""
            size = len(body.split())
            if used + size > token_budget:
                break
            selected.append(item)
            used += size
            symbol_id = item.get("symbol_id")
            if symbol_id:
                callers.extend(self.graph_store.find_callers(repo_id, symbol_id, depth=1, include_candidates=False, limit=5))
                callees.extend(self.graph_store.find_callees(repo_id, symbol_id, depth=1, include_candidates=False, limit=5))
                kind = item.get('kind') or ''
                if kind in {'class', 'struct'}:
                    for related in self.graph_store.get_class_hierarchy(repo_id, symbol_id, depth=1, limit=6):
                        key = (str(related.get('symbol_id') or ''), str(related.get('relation') or ''))
                        if key in seen_related:
                            continue
                        seen_related.add(key)
                        related_symbols.append({**related, 'relation_family': 'hierarchy'})
                if kind == 'method':
                    for related in self.graph_store.find_overrides(repo_id, symbol_id, depth=1, limit=6):
                        key = (str(related.get('symbol_id') or ''), str(related.get('relation') or ''))
                        if key in seen_related:
                            continue
                        seen_related.add(key)
                        related_symbols.append({**related, 'relation_family': 'override'})
        return {
            "items": selected,
            "callers": callers[:5],
            "callees": callees[:5],
            "related_symbols": related_symbols[:8],
            "token_usage": used,
            "search_mode": search_mode,
        }

    def architecture_overview(self, repo_id: str, limit: int = 10) -> dict[str, Any]:
        graph = self.graph_store._load_graph(repo_id)
        return build_architecture_overview(graph, repo_id, limit=limit)

    def architecture_paths(self, repo_id: str, symbol_or_query: str, max_paths: int = 5) -> dict[str, Any]:
        graph = self.graph_store._load_graph(repo_id)
        definition = self.find_definition(repo_id, qualified_name=symbol_or_query)
        anchors = definition['items'] if definition.get('items') else self.search_engine.search(repo_id, symbol_or_query, top_k=max_paths).get('items', [])
        return {'paths': build_architecture_paths(graph, repo_id, anchors, max_paths=max_paths)}
