from __future__ import annotations

import json
import os
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Protocol

from config import AppConfig
from extractors.id_utils import stable_symbol_id

try:
    from neo4j import GraphDatabase
except Exception:
    GraphDatabase = None


_NEO4J_JSON_FIELDS_KEY = "__code_rag_json_fields"


def _is_neo4j_primitive(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _is_neo4j_primitive_list(value: Any) -> bool:
    return isinstance(value, list) and all(_is_neo4j_primitive(item) for item in value)


def _encode_neo4j_properties(values: dict[str, Any]) -> dict[str, Any]:
    if _NEO4J_JSON_FIELDS_KEY in values:
        raise ValueError(f"Property map contains reserved field '{_NEO4J_JSON_FIELDS_KEY}'")
    encoded: dict[str, Any] = {}
    json_fields: list[str] = []
    for key, value in values.items():
        if _is_neo4j_primitive(value) or _is_neo4j_primitive_list(value):
            encoded[key] = value
            continue
        encoded[key] = json.dumps(value, ensure_ascii=False, sort_keys=True)
        json_fields.append(key)
    if json_fields:
        encoded[_NEO4J_JSON_FIELDS_KEY] = sorted(json_fields)
    return encoded


def _decode_neo4j_properties(values: dict[str, Any]) -> dict[str, Any]:
    decoded = dict(values)
    json_fields = decoded.pop(_NEO4J_JSON_FIELDS_KEY, [])
    if not isinstance(json_fields, list):
        return decoded
    for key in json_fields:
        raw = decoded.get(key)
        if not isinstance(raw, str):
            continue
        try:
            decoded[key] = json.loads(raw)
        except json.JSONDecodeError:
            continue
    return decoded


def _materialize_alias_edges(repo_id: str, graph: dict[str, Any], node_ids: set[str]) -> None:
    nodes = graph.get('nodes', {})
    by_qn = {node.get('qualified_name'): node for node in nodes.values() if node.get('repo_id') == repo_id and node.get('qualified_name')}
    existing = {(edge['type'], edge['source'], edge['target']) for edge in graph.get('edges', [])}
    for node_id in node_ids:
        node = nodes.get(node_id)
        if not node or node.get('repo_id') != repo_id:
            continue
        aliases = ((node.get('metadata') or {}).get('alias_qualified_names') or [])
        for alias in aliases:
            target = by_qn.get(alias)
            if not target:
                continue
            target_id = target.get('symbol_id') or target.get('id')
            source_id = node.get('symbol_id') or node.get('id')
            for left, right in ((source_id, target_id), (target_id, source_id)):
                key = ('ALIAS_OF', left, right)
                if left == right or key in existing:
                    continue
                existing.add(key)
                graph['edges'].append(
                    {
                        'type': 'ALIAS_OF',
                        'source': left,
                        'target': right,
                        'properties': {'confidence': 0.6, 'resolution_kind': 'source_header_alias'},
                    }
                )



def _ensure_declaration_alias_target(repo_id: str, graph: dict[str, Any], symbols: list[dict[str, Any]], node: dict[str, Any]) -> dict[str, Any] | None:
    metadata = node.get('metadata') or {}
    decl_file = metadata.get('clangd_declaration_file_path')
    if not decl_file or decl_file == node.get('file_path'):
        return None
    owner_name = metadata.get('clangd_owner_name')
    name = node.get('name')
    kind = node.get('kind')
    candidates = [item for item in symbols if item.get('file_path') == decl_file and item.get('kind') == kind and item.get('name') == name]
    if kind == 'method' and owner_name:
        filtered = []
        for item in candidates:
            qn = str(item.get('qualified_name') or '')
            parts = qn.split('.')
            if len(parts) >= 2 and parts[-2] == owner_name:
                filtered.append(item)
        if filtered:
            candidates = filtered
    if candidates:
        candidates.sort(key=lambda item: (1 if (item.get('metadata') or {}).get('source_kind') == 'definition' else 0, 1 if str(item.get('file_path') or '').startswith('src/') else 0), reverse=True)
        return candidates[0]
    if kind != 'method' or not owner_name:
        return None
    class_candidates = [item for item in symbols if item.get('file_path') == decl_file and item.get('kind') in {'class', 'struct'} and item.get('name') == owner_name]
    if not class_candidates:
        return None
    class_candidates.sort(key=lambda item: (1 if (item.get('metadata') or {}).get('source_kind') == 'definition' else 0, 1 if str(item.get('file_path') or '').startswith('src/') else 0), reverse=True)
    owner = class_candidates[0]
    decl_module = owner.get('module_name') or str(owner.get('qualified_name') or '').rsplit('.', 1)[0]
    qualpath = f"{owner_name}.{name}"
    symbol_id = stable_symbol_id(repo_id, str(decl_module), qualpath, 'method')
    placeholder = graph['nodes'].get(symbol_id)
    if placeholder:
        return placeholder
    placeholder = {
        'id': symbol_id,
        'labels': ['Symbol', 'Function'],
        'repo_id': repo_id,
        'file_path': decl_file,
        'module_name': decl_module,
        'symbol_id': symbol_id,
        'kind': 'method',
        'name': name,
        'qualpath': qualpath,
        'qualified_name': f"{decl_module}.{qualpath}",
        'line_start': int(owner.get('line_start') or 1),
        'line_end': int(owner.get('line_end') or owner.get('line_start') or 1),
        'signature': f"{name}()",
        'version_hash': f"decl:{symbol_id}",
        'metadata': {
            'language': (owner.get('metadata') or {}).get('language', 'cpp'),
            'source_kind': 'declaration',
            'generated_placeholder': True,
            'graph_origin': 'cpp_clangd_derived_placeholder',
            'graph_derivation': 'clangd_derived',
        },
    }
    graph['nodes'][symbol_id] = placeholder
    symbols.append(placeholder)
    graph['edges'].append({
        'type': 'CONTAINS',
        'source': owner.get('symbol_id') or owner.get('id'),
        'target': symbol_id,
        'properties': {'origin': 'clangd_derived', 'resolution_kind': 'clangd_declaration_placeholder'},
    })
    return placeholder


def _resolve_base_symbol_from_target(by_qn: dict[str, dict[str, Any]], declaration_target: dict[str, Any], module_name: str, base_name: str) -> dict[str, Any] | None:
    candidates = []
    bare = base_name.split('::')[-1]
    if module_name:
        candidates.append(f"{module_name}.{base_name}")
    target_module = declaration_target.get('module_name') or ''
    if target_module:
        candidates.append(f"{target_module}.{base_name.replace('::', '.')}")
    target_qn = str(declaration_target.get('qualified_name') or '')
    parts = target_qn.split('.')[:-1]
    for idx in range(len(parts), 0, -1):
        candidates.append(f"{'.'.join(parts[:idx])}.{bare}")
    for qn, candidate in by_qn.items():
        if qn in candidates or qn.endswith('.' + bare):
            return candidate
    return None


def _materialize_cross_file_cpp_edges(repo_id: str, graph: dict[str, Any], node_ids: set[str]) -> None:
    nodes = graph.get('nodes', {})
    symbols = [node for node in nodes.values() if node.get('repo_id') == repo_id and 'Symbol' in node.get('labels', [])]
    by_qn = {node.get('qualified_name'): node for node in symbols if node.get('qualified_name')}
    methods_by_class: dict[str, dict[str, dict[str, Any]]] = {}
    for node in symbols:
        if node.get('kind') == 'method':
            class_qn = '.'.join(str(node.get('qualified_name')).split('.')[:-1])
            methods_by_class.setdefault(class_qn, {})[node.get('name')] = node
    existing = {(edge['type'], edge['source'], edge['target']) for edge in graph.get('edges', [])}
    touched = [nodes.get(node_id) for node_id in node_ids if nodes.get(node_id)]
    touched_file_paths = {node.get('file_path') for node in touched if node and node.get('file_path')}

    def _add_alias_pair(node: dict[str, Any]) -> None:
        target = _ensure_declaration_alias_target(repo_id, graph, symbols, node)
        if not target:
            return
        source_id = node.get('symbol_id') or node.get('id')
        target_id = target.get('symbol_id') or target.get('id')
        for left, right in ((source_id, target_id), (target_id, source_id)):
            alias_key = ('ALIAS_OF', left, right)
            if left != right and alias_key not in existing:
                existing.add(alias_key)
                graph['edges'].append({
                    'type': 'ALIAS_OF',
                    'source': left,
                    'target': right,
                    'properties': {'confidence': 0.78, 'resolution_kind': 'clangd_declaration_alias', 'origin': 'clangd_derived'},
                })

    for node in symbols:
        metadata = node.get('metadata') or {}
        decl_file = metadata.get('clangd_declaration_file_path')
        if node.get('file_path') in touched_file_paths or decl_file in touched_file_paths:
            _add_alias_pair(node)

    for node in touched:
        if node.get('kind') not in {'class', 'struct'}:
            continue
        declaration_target = _ensure_declaration_alias_target(repo_id, graph, symbols, node)
        bases = list((node.get('metadata') or {}).get('bases') or [])
        if not bases and declaration_target is not None:
            bases = list((declaration_target.get('metadata') or {}).get('bases') or [])
        if not bases:
            continue
        class_qn = node.get('qualified_name') or ''
        module_name = node.get('module_name') or ''
        for base_name in bases:
            candidates = [
                f"{module_name}.{base_name}",
                *(((node.get('metadata') or {}).get('alias_qualified_names') or [])),
            ]
            base_symbol = None
            bare = base_name.split('::')[-1]
            for qn, candidate in by_qn.items():
                if qn in candidates or qn.endswith('.' + bare):
                    base_symbol = candidate
                    break
            if not base_symbol and declaration_target is not None:
                base_symbol = _resolve_base_symbol_from_target(by_qn, declaration_target, module_name, base_name)
            if not base_symbol:
                continue
            inherit_key = ('INHERITS', node['symbol_id'], base_symbol['symbol_id'])
            if inherit_key not in existing:
                existing.add(inherit_key)
                graph['edges'].append({
                    'type': 'INHERITS',
                    'source': node['symbol_id'],
                    'target': base_symbol['symbol_id'],
                    'properties': {'confidence': 0.65, 'resolution_kind': 'cross_file_alias_hierarchy'},
                })
            derived_methods = methods_by_class.get(class_qn, {})
            base_methods = methods_by_class.get(base_symbol.get('qualified_name') or '', {})
            for method_name, derived_method in derived_methods.items():
                base_method = base_methods.get(method_name)
                if not base_method:
                    continue
                override_key = ('OVERRIDES', derived_method['symbol_id'], base_method['symbol_id'])
                if override_key in existing:
                    continue
                existing.add(override_key)
                graph['edges'].append({
                    'type': 'OVERRIDES',
                    'source': derived_method['symbol_id'],
                    'target': base_method['symbol_id'],
                    'properties': {'confidence': 0.6, 'resolution_kind': 'cross_file_alias_override'},
                })



class GraphStore(Protocol):
    def drop_repo(self, repo_id: str) -> None: ...
    def ensure_indexes(self, repo_id: str) -> None: ...
    def clone_repo(self, src_repo_id: str, dst_repo_id: str) -> None: ...
    def health_check(self) -> dict[str, Any]: ...
    def replace_file_graph(self, repo_id: str, file_path: str, payload: dict[str, Any]) -> None: ...
    def remove_file_graph(self, repo_id: str, file_path: str) -> None: ...
    def find_symbol(self, repo_id: str, symbol_id: str | None = None, qualified_name: str | None = None) -> list[dict[str, Any]]: ...
    def get_symbol(self, repo_id: str, symbol_id: str) -> dict[str, Any] | None: ...
    def find_callers(self, repo_id: str, symbol_id: str, depth: int, include_candidates: bool, limit: int) -> list[dict[str, Any]]: ...
    def find_callees(self, repo_id: str, symbol_id: str, depth: int, include_candidates: bool, limit: int) -> list[dict[str, Any]]: ...
    def get_class_hierarchy(self, repo_id: str, class_symbol_id: str, depth: int, limit: int) -> list[dict[str, Any]]: ...
    def find_overrides(self, repo_id: str, method_symbol_id: str, depth: int, limit: int) -> list[dict[str, Any]]: ...
    def get_module_exports(self, repo_id: str, module_name: str) -> list[dict[str, Any]]: ...
    def get_native_bindings(self, repo_id: str, symbol_id: str) -> list[dict[str, Any]]: ...
    def repo_counts(self, repo_id: str) -> dict[str, int]: ...
    def _symbol_nodes(self, repo_id: str) -> list[dict[str, Any]]: ...
    def execute_cypher(self, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]: ...


class GraphQueryMixin:
    def _empty_graph(self) -> dict[str, Any]:
        return {"nodes": {}, "edges": []}

    def _load_graph(self, repo_id: str) -> dict[str, Any]:
        raise NotImplementedError

    def _nodes(self, repo_id: str) -> dict[str, dict[str, Any]]:
        return self._load_graph(repo_id)["nodes"]

    def _symbol_nodes(self, repo_id: str) -> list[dict[str, Any]]:
        graph = self._load_graph(repo_id)
        return [node for node in graph["nodes"].values() if node.get("repo_id") == repo_id and "Symbol" in node.get("labels", [])]

    def _symbol_rank(self, node: dict[str, Any]) -> tuple[int, int, int, int, int]:
        metadata = node.get('metadata') or {}
        source_kind = metadata.get('source_kind')
        is_definition = 1 if source_kind == 'definition' else 0
        is_declaration = 1 if source_kind == 'declaration' else 0
        is_placeholder = 1 if metadata.get('generated_placeholder') else 0
        is_include_placeholder = 1 if metadata.get('include_placeholder') else 0
        file_path = str(node.get('file_path') or '')
        in_src = 1 if file_path.startswith('src/') else 0
        return (is_definition, in_src, is_declaration, -is_placeholder, -is_include_placeholder)

    def _canonical_symbol(self, group: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not group:
            return None
        return sorted(group, key=self._symbol_rank, reverse=True)[0]

    def find_symbol(self, repo_id: str, symbol_id: str | None = None, qualified_name: str | None = None) -> list[dict[str, Any]]:
        nodes = self._symbol_nodes(repo_id)
        items = []
        seen: set[str] = set()
        for node in nodes:
            matched = False
            if symbol_id and node.get("symbol_id") == symbol_id:
                matched = True
            elif qualified_name and node.get("qualified_name") == qualified_name:
                matched = True
            elif qualified_name:
                aliases = ((node.get('metadata') or {}).get('alias_qualified_names') or [])
                matched = qualified_name in aliases
            if matched and node.get('symbol_id') not in seen:
                seen.add(node.get('symbol_id'))
                items.append(node)
        items.sort(key=self._symbol_rank, reverse=True)
        return items

    def get_symbol(self, repo_id: str, symbol_id: str) -> dict[str, Any] | None:
        items = self.find_symbol(repo_id, symbol_id=symbol_id)
        return items[0] if items else None

    def _equivalent_symbol_ids(self, repo_id: str, symbol_id: str) -> set[str]:
        graph = self._load_graph(repo_id)
        nodes = self._symbol_nodes(repo_id)
        by_symbol = {node.get('symbol_id'): node for node in nodes}
        node = by_symbol.get(symbol_id)
        if not node:
            return {symbol_id}
        qualified_name = node.get('qualified_name')
        aliases = set(((node.get('metadata') or {}).get('alias_qualified_names') or []))
        related = {symbol_id}
        if qualified_name:
            for other in nodes:
                if other.get('qualified_name') == qualified_name:
                    related.add(other.get('symbol_id'))
                elif qualified_name in (((other.get('metadata') or {}).get('alias_qualified_names') or [])):
                    related.add(other.get('symbol_id'))
        for alias in aliases:
            for other in nodes:
                if other.get('qualified_name') == alias:
                    related.add(other.get('symbol_id'))
                elif alias in (((other.get('metadata') or {}).get('alias_qualified_names') or [])):
                    related.add(other.get('symbol_id'))
        queue = [symbol_id]
        while queue:
            current = queue.pop()
            for edge in graph['edges']:
                if edge['type'] != 'ALIAS_OF':
                    continue
                if edge['source'] != current:
                    continue
                target = edge['target']
                if target not in related:
                    related.add(target)
                    queue.append(target)
        return {item for item in related if item}

    def _traverse_many(
        self,
        repo_id: str,
        start_symbol_ids: set[str],
        relation_types: set[str],
        depth: int,
        reverse: bool = False,
        include_candidates: bool = False,
        min_confidence: float = 0.8,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for start_symbol_id in start_symbol_ids:
            for item in self.traverse(
                repo_id,
                start_symbol_id,
                relation_types,
                depth,
                reverse=reverse,
                include_candidates=include_candidates,
                min_confidence=min_confidence,
                limit=limit,
            ):
                if item['symbol_id'] in seen_ids:
                    continue
                seen_ids.add(item['symbol_id'])
                merged.append(item)
                if len(merged) >= limit:
                    return merged
        return merged

    def _adjacency(self, repo_id: str, relation_types: set[str], reverse: bool = False) -> dict[str, list[dict[str, Any]]]:
        graph = self._load_graph(repo_id)
        adj: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for edge in graph["edges"]:
            if edge["type"] not in relation_types:
                continue
            source = edge["target"] if reverse else edge["source"]
            target = edge["source"] if reverse else edge["target"]
            adj[source].append({"node_id": target, "edge": edge})
        return adj

    def traverse(
        self,
        repo_id: str,
        start_symbol_id: str,
        relation_types: set[str],
        depth: int,
        reverse: bool = False,
        include_candidates: bool = False,
        min_confidence: float = 0.8,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        adj = self._adjacency(repo_id, relation_types, reverse=reverse)
        nodes = self._nodes(repo_id)
        queue = deque([(start_symbol_id, 0, [start_symbol_id])])
        seen = {start_symbol_id}
        items: list[dict[str, Any]] = []
        while queue and len(items) < limit:
            current, hop, path = queue.popleft()
            if hop >= depth:
                continue
            for entry in adj.get(current, []):
                node_id = entry["node_id"]
                edge = entry["edge"]
                confidence = float(edge.get("properties", {}).get("confidence", 1.0))
                if edge["type"] == "MAY_CALL" and not include_candidates:
                    continue
                if edge["type"] == "MAY_CALL" and confidence < min_confidence:
                    continue
                if node_id in seen:
                    continue
                seen.add(node_id)
                new_path = [*path, node_id]
                queue.append((node_id, hop + 1, new_path))
                node = nodes.get(node_id)
                if not node or "Symbol" not in node.get("labels", []):
                    continue
                items.append(
                    {
                        "symbol_id": node.get("symbol_id"),
                        "qualified_name": node.get("qualified_name"),
                        "kind": node.get("kind"),
                        "hop": hop + 1,
                        "path_nodes": [nodes[path_id].get("qualified_name", path_id) for path_id in new_path if path_id in nodes],
                        "file_path": node.get("file_path"),
                    }
                )
                if len(items) >= limit:
                    break
        return items

    def find_callers(self, repo_id: str, symbol_id: str, depth: int, include_candidates: bool, limit: int) -> list[dict[str, Any]]:
        relation_types = {"CALLS"}
        if include_candidates:
            relation_types.add("MAY_CALL")
        start_ids = self._equivalent_symbol_ids(repo_id, symbol_id)
        threshold = 0.3 if include_candidates else 0.8
        return self._traverse_many(repo_id, start_ids, relation_types, depth, reverse=True, include_candidates=include_candidates, min_confidence=threshold, limit=limit)

    def find_callees(self, repo_id: str, symbol_id: str, depth: int, include_candidates: bool, limit: int) -> list[dict[str, Any]]:
        relation_types = {"CALLS"}
        if include_candidates:
            relation_types.add("MAY_CALL")
        start_ids = self._equivalent_symbol_ids(repo_id, symbol_id)
        threshold = 0.3 if include_candidates else 0.8
        return self._traverse_many(repo_id, start_ids, relation_types, depth, reverse=False, include_candidates=include_candidates, min_confidence=threshold, limit=limit)

    def get_class_hierarchy(self, repo_id: str, class_symbol_id: str, depth: int, limit: int) -> list[dict[str, Any]]:
        start_ids = self._equivalent_symbol_ids(repo_id, class_symbol_id)
        ancestors = self._traverse_many(repo_id, start_ids, {"INHERITS"}, depth, reverse=False, limit=limit)
        for item in ancestors:
            item["relation"] = "ancestor"
        descendants = self._traverse_many(repo_id, start_ids, {"INHERITS"}, depth, reverse=True, limit=limit)
        for item in descendants:
            item["relation"] = "descendant"
        merged = []
        seen = set()
        for item in [*ancestors, *descendants]:
            key = (item['symbol_id'], item['relation'])
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
        return merged[:limit]

    def find_overrides(self, repo_id: str, method_symbol_id: str, depth: int, limit: int) -> list[dict[str, Any]]:
        start_ids = self._equivalent_symbol_ids(repo_id, method_symbol_id)
        derived = self._traverse_many(repo_id, start_ids, {"OVERRIDES"}, depth, reverse=True, limit=limit)
        for item in derived:
            item["relation"] = "derived"
        base = self._traverse_many(repo_id, start_ids, {"OVERRIDES"}, depth, reverse=False, limit=limit)
        for item in base:
            item["relation"] = "base"
        merged = []
        seen = set()
        for item in [*derived, *base]:
            key = (item['symbol_id'], item['relation'])
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
        return merged[:limit]

    def summarize_alias_groups(self, repo_id: str, limit: int = 10) -> dict[str, Any]:
        nodes = self._symbol_nodes(repo_id)
        by_qn = {node.get('qualified_name'): node for node in nodes if node.get('qualified_name')}
        visited: set[str] = set()
        groups: list[list[dict[str, Any]]] = []
        alias_adj: dict[str, list[str]] = defaultdict(list)
        for edge in self._load_graph(repo_id)['edges']:
            if edge.get('type') != 'ALIAS_OF':
                continue
            alias_adj.setdefault(edge['source'], []).append(edge['target'])
        for node in nodes:
            symbol_id = node.get('symbol_id')
            if not symbol_id or symbol_id in visited:
                continue
            stack = [node]
            group: list[dict[str, Any]] = []
            while stack:
                current = stack.pop()
                current_id = current.get('symbol_id')
                if not current_id or current_id in visited:
                    continue
                visited.add(current_id)
                group.append(current)
                neighbors = set((current.get('metadata') or {}).get('alias_qualified_names') or [])
                qualified_name = current.get('qualified_name')
                if qualified_name:
                    for other in nodes:
                        if qualified_name in (((other.get('metadata') or {}).get('alias_qualified_names') or [])):
                            if other.get('symbol_id') not in visited:
                                stack.append(other)
                for alias in neighbors:
                    other = by_qn.get(alias)
                    if other and other.get('symbol_id') not in visited:
                        stack.append(other)
                for target_id in alias_adj.get(current_id, []):
                    other = next((item for item in nodes if item.get('symbol_id') == target_id), None)
                    if other and other.get('symbol_id') not in visited:
                        stack.append(other)
            if len(group) > 1:
                groups.append(group)
        summarized = []
        for group in groups:
            files = sorted({item.get('file_path') for item in group if item.get('file_path')})
            canonical = self._canonical_symbol(group)
            summarized.append(
                {
                    'size': len(group),
                    'multi_file': len(files) > 1,
                    'files': files,
                    'qualified_names': sorted(item.get('qualified_name') for item in group if item.get('qualified_name')),
                    'canonical_symbol_id': canonical.get('symbol_id') if canonical else None,
                    'canonical_qualified_name': canonical.get('qualified_name') if canonical else None,
                    'canonical_file_path': canonical.get('file_path') if canonical else None,
                }
            )
        summarized.sort(key=lambda item: (-item['size'], item['qualified_names'][0] if item['qualified_names'] else ''))
        return {
            'group_count': len(summarized),
            'multi_file_group_count': sum(1 for item in summarized if item['multi_file']),
            'groups': summarized[:limit],
        }

    def get_module_exports(self, repo_id: str, module_name: str) -> list[dict[str, Any]]:
        graph = self._load_graph(repo_id)
        module_id = f"module:{repo_id}:{module_name}"
        exports = []
        for edge in graph["edges"]:
            if edge["type"] != "EXPOSES" or edge["source"] != module_id:
                continue
            target = graph["nodes"].get(edge["target"])
            if not target:
                continue
            exports.append(
                {
                    "via": edge.get("properties", {}).get("via", "public_name"),
                    "symbol_id": target.get("symbol_id"),
                    "qualified_name": target.get("qualified_name"),
                    "kind": target.get("kind"),
                    "provider_repo_id": target.get("provider_repo_id"),
                    "provider_symbol_id": target.get("provider_symbol_id"),
                    "module_name": target.get("module_name"),
                    "symbol_name": target.get("symbol_name"),
                }
            )
        return exports

    def get_native_bindings(self, repo_id: str, symbol_id: str) -> list[dict[str, Any]]:
        graph = self._load_graph(repo_id)
        result = []
        for edge in graph["edges"]:
            if edge["type"] != "BINDS_TO_NATIVE" or edge["source"] != symbol_id:
                continue
            target = graph["nodes"].get(edge["target"])
            if not target:
                continue
            result.append(
                {
                    "binding_kind": edge.get("properties", {}).get("binding_kind"),
                    "confidence": edge.get("properties", {}).get("confidence", 1.0),
                    "library": target.get("library_name") or target.get("path_hint"),
                    "native_symbol_hint": target.get("symbol_name"),
                    "source_repo_id": target.get("source_repo_id"),
                    "source_path": target.get("source_path"),
                }
            )
        return result

    def repo_counts(self, repo_id: str) -> dict[str, int]:
        graph = self._load_graph(repo_id)
        node_count = sum(1 for node in graph["nodes"].values() if node.get("repo_id") == repo_id)
        rel_count = sum(1 for edge in graph["edges"] if graph["nodes"].get(edge["source"], {}).get("repo_id") == repo_id)
        return {"node_count": node_count, "rel_count": rel_count}

    def execute_cypher(self, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        raise RuntimeError("Graph store does not support Cypher execution")


class LocalGraphStore(GraphQueryMixin):
    def __init__(self, config: AppConfig) -> None:
        self.base_dir = config.state_dir / "graph"
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _repo_file(self, repo_id: str) -> Path:
        return self.base_dir / f"{repo_id}.json"

    def _load_graph(self, repo_id: str) -> dict[str, Any]:
        path = self._repo_file(repo_id)
        if not path.exists():
            return self._empty_graph()
        return json.loads(path.read_text(encoding="utf-8"))

    def _save_graph(self, repo_id: str, graph: dict[str, Any]) -> None:
        self._repo_file(repo_id).write_text(json.dumps(graph, ensure_ascii=False, sort_keys=True), encoding="utf-8")

    def ensure_indexes(self, repo_id: str) -> None:
        graph = self._load_graph(repo_id)
        self._save_graph(repo_id, graph)

    def health_check(self) -> dict[str, Any]:
        return {"status": "ok", "backend": "local_json", "dev_only": True}

    def drop_repo(self, repo_id: str) -> None:
        path = self._repo_file(repo_id)
        if path.exists():
            path.unlink()

    def clone_repo(self, src_repo_id: str, dst_repo_id: str) -> None:
        graph = self._load_graph(src_repo_id)
        cloned = _clone_graph_payload(graph, src_repo_id, dst_repo_id)
        self._save_graph(dst_repo_id, cloned)

    def replace_file_graph(self, repo_id: str, file_path: str, payload: dict[str, Any]) -> None:
        graph = self._load_graph(repo_id)
        remove_ids = {node_id for node_id, node in graph["nodes"].items() if node.get("file_path") == file_path}
        if remove_ids:
            graph["edges"] = [edge for edge in graph["edges"] if edge["source"] not in remove_ids and edge["target"] not in remove_ids]
            for node_id in remove_ids:
                graph["nodes"].pop(node_id, None)
        for node in payload.get("nodes", []):
            graph["nodes"][node["id"]] = node
        existing_edges = {(edge["type"], edge["source"], edge["target"], json.dumps(edge.get("properties", {}), sort_keys=True)) for edge in graph["edges"]}
        touched_node_ids = set()
        for edge in payload.get("edges", []):
            key = (edge["type"], edge["source"], edge["target"], json.dumps(edge.get("properties", {}), sort_keys=True))
            if key not in existing_edges:
                graph["edges"].append(edge)
                existing_edges.add(key)
        for node in payload.get("nodes", []):
            touched_node_ids.add(node.get('symbol_id') or node.get('id'))
        _materialize_alias_edges(repo_id, graph, touched_node_ids)
        _materialize_cross_file_cpp_edges(repo_id, graph, touched_node_ids)
        self._save_graph(repo_id, graph)

    def remove_file_graph(self, repo_id: str, file_path: str) -> None:
        graph = self._load_graph(repo_id)
        remove_ids = {node_id for node_id, node in graph["nodes"].items() if node.get("file_path") == file_path}
        graph["edges"] = [edge for edge in graph["edges"] if edge["source"] not in remove_ids and edge["target"] not in remove_ids]
        for node_id in remove_ids:
            graph["nodes"].pop(node_id, None)
        self._save_graph(repo_id, graph)


class Neo4jGraphStore(GraphQueryMixin):
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._driver = None
        self._init_error: str | None = None
        if GraphDatabase is None:
            self._init_error = "neo4j driver not installed"
            return
        try:
            self._driver = GraphDatabase.driver(
                config.neo4j.uri,
                auth=(config.neo4j.user, config.neo4j.password),
                connection_timeout=float(os.getenv("CODE_RAG_NEO4J_CONNECT_TIMEOUT", "1.0")),
            )
        except Exception as exc:
            self._driver = None
            self._init_error = str(exc)

    @property
    def available(self) -> bool:
        return self._driver is not None

    def _run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        if not self._driver:
            raise RuntimeError(self._init_error or "neo4j unavailable")
        with self._driver.session() as session:
            return [record.data() for record in session.run(query, **params)]

    def ensure_indexes(self, repo_id: str) -> None:
        if not self._driver:
            return
        queries = [
            "CREATE INDEX entity_id IF NOT EXISTS FOR (n:Entity) ON (n.id)",
            "CREATE INDEX entity_repo IF NOT EXISTS FOR (n:Entity) ON (n.repo_id)",
            "CREATE INDEX entity_symbol IF NOT EXISTS FOR (n:Entity) ON (n.symbol_id)",
            "CREATE INDEX entity_file IF NOT EXISTS FOR (n:Entity) ON (n.file_path)",
            "CREATE INDEX entity_module IF NOT EXISTS FOR (n:Entity) ON (n.module_name)",
        ]
        if not self._driver:
            return
        with self._driver.session() as session:
            for query in queries:
                session.run(query)

    def health_check(self) -> dict[str, Any]:
        if not self._driver:
            return {"status": "error", "backend": "neo4j", "error": self._init_error or "neo4j unavailable"}
        try:
            self._run("RETURN 1 AS ok")
            return {"status": "ok", "backend": "neo4j", "dev_only": False}
        except Exception as exc:
            return {"status": "error", "backend": "neo4j", "error": str(exc)}

    def drop_repo(self, repo_id: str) -> None:
        if not self._driver:
            return
        self._run("MATCH (n:Entity {repo_id: $repo_id}) DETACH DELETE n", repo_id=repo_id)

    def clone_repo(self, src_repo_id: str, dst_repo_id: str) -> None:
        graph = self._load_graph(src_repo_id)
        cloned = _clone_graph_payload(graph, src_repo_id, dst_repo_id)
        self.drop_repo(dst_repo_id)
        nodes = [_encode_neo4j_properties(dict(node)) for node in cloned["nodes"].values()]
        edges = [
            {
                "source": edge["source"],
                "target": edge["target"],
                "rel_type": edge["type"],
                "properties": _encode_neo4j_properties({**edge.get("properties", {}), "repo_id": dst_repo_id, "type": edge["type"]}),
            }
            for edge in cloned["edges"]
        ]
        with self._driver.session() as session:
            if nodes:
                session.run(
                    """
                    UNWIND $nodes AS node
                    MERGE (n:Entity {id: node.id})
                    SET n = node
                    """,
                    nodes=nodes,
                )
            if edges:
                session.run(
                    """
                    UNWIND $edges AS edge
                    MERGE (a:Entity {id: edge.source})
                    ON CREATE SET a.repo_id = $repo_id
                    MERGE (b:Entity {id: edge.target})
                    ON CREATE SET b.repo_id = $repo_id
                    MERGE (a)-[r:LINK {source_id: edge.source, target_id: edge.target, rel_type: edge.rel_type}]->(b)
                    SET r += edge.properties
                    """,
                    repo_id=dst_repo_id,
                    edges=edges,
                )

    def replace_file_graph(self, repo_id: str, file_path: str, payload: dict[str, Any]) -> None:
        if not self._driver:
            raise RuntimeError(self._init_error or "neo4j unavailable")
        normalized_nodes = [_encode_neo4j_properties(dict(node)) for node in payload.get("nodes", [])]
        normalized_edges = []
        for edge in payload.get("edges", []):
            normalized_edges.append(
                {
                    "source": edge["source"],
                    "target": edge["target"],
                    "rel_type": edge["type"],
                    "properties": _encode_neo4j_properties({**edge.get("properties", {}), "repo_id": repo_id, "type": edge["type"]}),
                }
            )
        with self._driver.session() as session:
            session.run(
                "MATCH (n:Entity {repo_id: $repo_id, file_path: $file_path}) DETACH DELETE n",
                repo_id=repo_id,
                file_path=file_path,
            )
            if normalized_nodes:
                session.run(
                    """
                    UNWIND $nodes AS node
                    MERGE (n:Entity {id: node.id})
                    SET n = node
                    """,
                    nodes=normalized_nodes,
                )
            if normalized_edges:
                session.run(
                    """
                    UNWIND $edges AS edge
                    MERGE (a:Entity {id: edge.source})
                    ON CREATE SET a.repo_id = $repo_id
                    MERGE (b:Entity {id: edge.target})
                    ON CREATE SET b.repo_id = $repo_id
                    MERGE (a)-[r:LINK {source_id: edge.source, target_id: edge.target, rel_type: edge.rel_type}]->(b)
                    SET r += edge.properties
                    """,
                    repo_id=repo_id,
                    edges=normalized_edges,
                )
            alias_pairs = []
            snapshot = self._load_graph(repo_id)
            by_qn = {node.get('qualified_name'): node for node in snapshot['nodes'].values() if node.get('repo_id') == repo_id and node.get('qualified_name')}
            for node in payload.get('nodes', []):
                source_id = node.get('symbol_id') or node.get('id')
                for alias in ((node.get('metadata') or {}).get('alias_qualified_names') or []):
                    target = by_qn.get(alias)
                    if not target:
                        continue
                    target_id = target.get('symbol_id') or target.get('id')
                    if source_id == target_id:
                        continue
                    alias_pairs.append({'source': source_id, 'target': target_id})
                    alias_pairs.append({'source': target_id, 'target': source_id})
            touched_file_paths = {node.get('file_path') for node in payload.get('nodes', []) if node.get('file_path')}
            snapshot_symbols = [node for node in snapshot['nodes'].values() if node.get('repo_id') == repo_id and 'Symbol' in node.get('labels', [])]
            for node in snapshot_symbols:
                metadata = node.get('metadata') or {}
                decl_file = metadata.get('clangd_declaration_file_path')
                if node.get('file_path') not in touched_file_paths and decl_file not in touched_file_paths:
                    continue
                target = _ensure_declaration_alias_target(repo_id, snapshot, snapshot_symbols, node)
                if not target:
                    continue
                source_id = node.get('symbol_id') or node.get('id')
                target_id = target.get('symbol_id') or target.get('id')
                if source_id == target_id:
                    continue
                alias_pairs.append({'source': source_id, 'target': target_id})
                alias_pairs.append({'source': target_id, 'target': source_id})
            if alias_pairs:
                session.run(
                    """
                    UNWIND $pairs AS pair
                    MATCH (a:Entity {id: pair.source, repo_id: $repo_id})
                    MATCH (b:Entity {id: pair.target, repo_id: $repo_id})
                    MERGE (a)-[r:LINK {source_id: pair.source, target_id: pair.target, rel_type: 'ALIAS_OF'}]->(b)
                    SET r.repo_id = $repo_id, r.type = 'ALIAS_OF', r.confidence = 0.6, r.resolution_kind = 'source_header_alias'
                    """,
                    repo_id=repo_id,
                    pairs=alias_pairs,
                )
            if payload.get('nodes'):
                snapshot = self._load_graph(repo_id)
                pre_ids = set(snapshot['nodes'].keys())
                touched_ids = {node.get('symbol_id') or node.get('id') for node in payload.get('nodes', []) if node.get('symbol_id') or node.get('id')}
                _materialize_cross_file_cpp_edges(repo_id, snapshot, touched_ids)
                extra_nodes = []
                for node_id, node in snapshot['nodes'].items():
                    if node_id in pre_ids:
                        continue
                    extra_nodes.append(_encode_neo4j_properties(dict(node)))
                if extra_nodes:
                    session.run(
                        """
                        UNWIND $nodes AS node
                        MERGE (n:Entity {id: node.id})
                        SET n = node
                        """,
                        nodes=extra_nodes,
                    )
                extra_edges = []
                existing_now = {(edge['type'], edge['source'], edge['target']) for edge in payload.get('edges', [])}
                extra_node_ids = {node['id'] for node in extra_nodes}
                touched_file_paths = {node.get('file_path') for node in payload.get('nodes', []) if node.get('file_path')}
                for edge in snapshot['edges']:
                    key = (edge['type'], edge['source'], edge['target'])
                    if edge['type'] not in {'INHERITS', 'OVERRIDES', 'ALIAS_OF', 'CONTAINS'} or key in existing_now:
                        continue
                    source_node = snapshot['nodes'].get(edge['source']) or {}
                    target_node = snapshot['nodes'].get(edge['target']) or {}
                    if (
                        edge['source'] not in touched_ids
                        and edge['target'] not in touched_ids
                        and edge['source'] not in extra_node_ids
                        and edge['target'] not in extra_node_ids
                        and source_node.get('file_path') not in touched_file_paths
                        and target_node.get('file_path') not in touched_file_paths
                    ):
                        continue
                    extra_edges.append({'source': edge['source'], 'target': edge['target'], 'rel_type': edge['type'], 'properties': _encode_neo4j_properties({**edge.get('properties', {}), 'repo_id': repo_id, 'type': edge['type']})})
                if extra_edges:
                    session.run(
                        """
                        UNWIND $edges AS edge
                        MATCH (a:Entity {id: edge.source, repo_id: $repo_id})
                        MATCH (b:Entity {id: edge.target, repo_id: $repo_id})
                        MERGE (a)-[r:LINK {source_id: edge.source, target_id: edge.target, rel_type: edge.rel_type}]->(b)
                        SET r += edge.properties
                        """,
                        repo_id=repo_id,
                        edges=extra_edges,
                    )

    def remove_file_graph(self, repo_id: str, file_path: str) -> None:
        if not self._driver:
            return
        self._run("MATCH (n:Entity {repo_id: $repo_id, file_path: $file_path}) DETACH DELETE n", repo_id=repo_id, file_path=file_path)

    def _load_graph(self, repo_id: str) -> dict[str, Any]:
        if not self._driver:
            return self._empty_graph()
        nodes = self._run("MATCH (n:Entity {repo_id: $repo_id}) RETURN properties(n) AS props", repo_id=repo_id)
        edges = self._run(
            """
            MATCH (a:Entity {repo_id: $repo_id})-[r:LINK]->(b:Entity {repo_id: $repo_id})
            RETURN r.rel_type AS rel_type, r.source_id AS source_id, r.target_id AS target_id, properties(r) AS props
            """,
            repo_id=repo_id,
        )
        graph = self._empty_graph()
        for row in nodes:
            props = _decode_neo4j_properties(dict(row["props"]))
            graph["nodes"][props["id"]] = props
        for row in edges:
            props = _decode_neo4j_properties(dict(row["props"]))
            props.pop("repo_id", None)
            props.pop("rel_type", None)
            props.pop("source_id", None)
            props.pop("target_id", None)
            props.pop("type", None)
            graph["edges"].append(
                {
                    "type": row["rel_type"],
                    "source": row["source_id"],
                    "target": row["target_id"],
                    "properties": props,
                }
            )
        return graph

    def execute_cypher(self, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return self._run(query, **(params or {}))


def _clone_graph_payload(graph: dict[str, Any], src_repo_id: str, dst_repo_id: str) -> dict[str, Any]:
    cloned_nodes: dict[str, Any] = {}
    id_map: dict[str, str] = {}
    for node_id, node in graph["nodes"].items():
        new_node = dict(node)
        if node.get("repo_id") == src_repo_id:
            new_node["repo_id"] = dst_repo_id
        if node_id.startswith("file:"):
            new_id = node_id.replace(f"file:{src_repo_id}:", f"file:{dst_repo_id}:")
        elif node_id.startswith("module:"):
            new_id = node_id.replace(f"module:{src_repo_id}:", f"module:{dst_repo_id}:")
        else:
            new_id = node_id
        id_map[node_id] = new_id
        cloned_nodes[new_id] = {**new_node, "id": new_id}
    cloned_edges = []
    for edge in graph["edges"]:
        cloned_edges.append(
            {
                **edge,
                "source": id_map.get(edge["source"], edge["source"]),
                "target": id_map.get(edge["target"], edge["target"]),
            }
        )
    return {"nodes": cloned_nodes, "edges": cloned_edges}


def create_graph_store(config: AppConfig) -> GraphStore:
    backend = os.getenv("CODE_RAG_GRAPH_BACKEND", "auto").lower()
    if backend in {"auto", "neo4j"}:
        neo4j_store = Neo4jGraphStore(config)
        health = neo4j_store.health_check()
        if health.get("status") == "ok" or backend == "neo4j":
            return neo4j_store
    return LocalGraphStore(config)
