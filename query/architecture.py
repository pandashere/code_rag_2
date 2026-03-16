from __future__ import annotations

from collections import Counter, deque
from typing import Any


_ROLE_PRIORITY = ['entry', 'router', 'service', 'manager', 'pipeline', 'store', 'backend', 'client']
_PATH_EDGE_TYPES = {'CALLS', 'MAY_CALL', 'CONTAINS', 'DEFINES', 'ALIAS_OF'}
_BUCKETS = {
    'entry': 'entrypoints',
    'router': 'routers',
    'service': 'services',
    'pipeline': 'pipelines',
    'store': 'stores',
    'client': 'clients',
    'backend': 'backends',
    'manager': 'managers',
}


def classify_symbol_role(item: dict[str, Any]) -> dict[str, Any]:
    file_path = (item.get('file_path') or '').lower()
    module_name = (item.get('module_name') or '').lower()
    qualified_name = (item.get('qualified_name') or '').lower()
    name = (item.get('name') or qualified_name.split('.')[-1]).lower()
    kind = (item.get('kind') or '').lower()

    scores: dict[str, int] = Counter()
    reasons: dict[str, list[str]] = {role: [] for role in _ROLE_PRIORITY}

    def add(role: str, score: int, reason: str) -> None:
        scores[role] += score
        reasons[role].append(reason)

    if name in {'main', 'create_app', 'build_app', 'bootstrap', 'run_server'}:
        add('entry', 8, 'entry_name')
    if qualified_name.endswith('.main') or qualified_name.endswith('.create_app'):
        add('entry', 6, 'entry_qualified_name')
    if file_path.startswith('api/routers/') or '/routers/' in file_path or module_name.startswith('api.routers') or '.routers.' in module_name:
        add('router', 8, 'router_path')
    if kind == 'function' and ('@router' in (item.get('content') or '') or 'app.' in (item.get('content') or '')):
        add('router', 3, 'router_handler_body')
    if file_path.startswith('services/') or '/services/' in file_path or module_name.startswith('services.') or name.endswith('service'):
        add('service', 8, 'service_path_or_name')
    if file_path.startswith('indexing/') or '/indexing/' in file_path or 'pipeline' in qualified_name or name.endswith('pipeline') or name.endswith('indexer'):
        add('pipeline', 8, 'pipeline_path_or_name')
    if name.endswith('manager') or name.endswith('controller'):
        add('manager', 7, 'manager_name')
    if module_name.startswith('storage.') or file_path.startswith('storage/') or '/storage/' in file_path or name.endswith('store'):
        add('store', 8, 'store_path_or_name')
    if 'graph_store' in module_name or 'vector_store' in module_name or 'embedder' in module_name or 'client' in module_name and kind in {'class', 'function', 'method'}:
        add('backend', 6, 'backend_adapter_module')
    if name.endswith('client') or '/client' in file_path or '.client' in module_name:
        add('client', 7, 'client_path_or_name')

    role = 'symbol'
    confidence = 0.0
    why_matched: list[str] = []
    if scores:
        role = sorted(scores.items(), key=lambda item: (-item[1], _ROLE_PRIORITY.index(item[0])))[0][0]
        confidence = min(0.99, 0.35 + scores[role] / 12.0)
        why_matched = reasons[role]
    return {'role': role, 'confidence': round(confidence, 3), 'why_matched': why_matched}


def _alias_edges(graph: dict[str, Any], repo_id: str) -> list[dict[str, Any]]:
    nodes = [node for node in graph['nodes'].values() if node.get('repo_id') == repo_id and 'Symbol' in node.get('labels', [])]
    by_qn = {node.get('qualified_name'): node for node in nodes if node.get('qualified_name')}
    edges = []
    seen = set()
    for node in nodes:
        source_id = node.get('symbol_id') or node.get('id')
        aliases = ((node.get('metadata') or {}).get('alias_qualified_names') or [])
        for alias in aliases:
            target = by_qn.get(alias)
            if not target:
                continue
            target_id = target.get('symbol_id') or target.get('id')
            key = tuple(sorted((source_id, target_id)))
            if source_id == target_id or key in seen:
                continue
            seen.add(key)
            edges.append({'type': 'ALIAS_OF', 'source': source_id, 'target': target_id, 'properties': {'confidence': 0.6}})
            edges.append({'type': 'ALIAS_OF', 'source': target_id, 'target': source_id, 'properties': {'confidence': 0.6}})
    return edges




def _symbol_rank(node: dict[str, Any]) -> tuple[int, int, int, int, int]:
    metadata = node.get('metadata') or {}
    source_kind = metadata.get('source_kind')
    is_definition = 1 if source_kind == 'definition' else 0
    is_declaration = 1 if source_kind == 'declaration' else 0
    is_placeholder = 1 if metadata.get('generated_placeholder') else 0
    is_include_placeholder = 1 if metadata.get('include_placeholder') else 0
    file_path = str(node.get('file_path') or '')
    in_src = 1 if file_path.startswith('src/') else 0
    return (is_definition, in_src, is_declaration, -is_placeholder, -is_include_placeholder)


def _canonical_symbol_groups(graph: dict[str, Any], repo_id: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
    nodes = [node for node in graph['nodes'].values() if node.get('repo_id') == repo_id and 'Symbol' in node.get('labels', [])]
    by_id = {node.get('symbol_id') or node.get('id'): node for node in nodes}
    parent: dict[str, str] = {}

    def find(node_id: str) -> str:
        parent.setdefault(node_id, node_id)
        while parent[node_id] != node_id:
            parent[node_id] = parent[parent[node_id]]
            node_id = parent[node_id]
        return node_id

    def union(left: str, right: str) -> None:
        root_left = find(left)
        root_right = find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    for edge in [*graph['edges'], *_alias_edges(graph, repo_id)]:
        if edge['type'] != 'ALIAS_OF':
            continue
        source = edge.get('source')
        target = edge.get('target')
        if source in by_id and target in by_id:
            union(source, target)

    groups: dict[str, list[dict[str, Any]]] = {}
    for node_id, node in by_id.items():
        groups.setdefault(find(node_id), []).append(node)

    canonical_nodes: list[dict[str, Any]] = []
    node_to_canonical: dict[str, str] = {}
    for members in groups.values():
        canonical = sorted(members, key=_symbol_rank, reverse=True)[0]
        canonical_id = canonical.get('symbol_id') or canonical.get('id')
        canonical_nodes.append(canonical)
        for member in members:
            node_to_canonical[member.get('symbol_id') or member.get('id')] = canonical_id
    return canonical_nodes, node_to_canonical

def rerank_search_results(query: str, items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    query_lc = query.lower().strip()
    role_terms = {'entry', 'router', 'service', 'manager', 'pipeline', 'store', 'backend', 'client'}
    query_role_hits = {term for term in role_terms if term in query_lc}
    query_tokens = [token for token in query_lc.replace('/', ' ').replace('_', ' ').split() if token]
    rescored = []
    for item in items[:50]:
        score = float(item.get('score', 0.0))
        qualified_name = (item.get('qualified_name') or '').lower()
        symbol_name = qualified_name.split('.')[-1] if qualified_name else ''
        file_path = (item.get('file_path') or '').lower()
        chunk_type = (item.get('chunk_type') or '').lower()
        role_info = classify_symbol_role(item)
        if query_lc and qualified_name == query_lc:
            score += 12
        if query_lc and symbol_name == query_lc:
            score += 8
        if query_tokens and any(token in file_path for token in query_tokens):
            score += 5
        if query_role_hits and role_info['role'] in query_role_hits:
            score += 3
        if chunk_type in {'module', 'class'}:
            score -= 3
            if any(other.get('qualified_name') and other.get('qualified_name') != item.get('qualified_name') and other.get('file_path') == item.get('file_path') for other in items[:50]):
                score -= 2
        rescored.append({**item, 'score': score, 'role': role_info['role'], 'role_confidence': role_info['confidence']})
    rescored.sort(key=lambda item: item['score'], reverse=True)
    return rescored[:limit]


def build_architecture_overview(graph: dict[str, Any], repo_id: str, limit: int = 10) -> dict[str, Any]:
    nodes, canonical_map = _canonical_symbol_groups(graph, repo_id)
    by_id = {node.get('symbol_id') or node.get('id'): node for node in nodes}
    buckets: dict[str, list[dict[str, Any]]] = {name: [] for name in _BUCKETS.values()}
    degree: Counter[str] = Counter()
    adjacency: dict[str, list[str]] = {}
    for edge in [*graph['edges'], *_alias_edges(graph, repo_id)]:
        source = canonical_map.get(edge['source'], edge['source'])
        target = canonical_map.get(edge['target'], edge['target'])
        if source == target:
            continue
        degree[source] += 1
        degree[target] += 1
        adjacency.setdefault(source, []).append(target)
        adjacency.setdefault(target, []).append(source)
    module_roles: dict[str, Counter[str]] = {}
    for node in nodes:
        role_info = classify_symbol_role(node)
        node_id = node.get('symbol_id') or node.get('id')
        neighbors = []
        for neighbor_id in adjacency.get(node_id, [])[:3]:
            neighbor = by_id.get(neighbor_id) or graph['nodes'].get(neighbor_id)
            if neighbor and neighbor.get('repo_id') == repo_id:
                neighbors.append(neighbor.get('qualified_name'))
        payload = {
            'qualified_name': node.get('qualified_name'),
            'file_path': node.get('file_path'),
            'role': role_info['role'],
            'confidence': role_info['confidence'],
            'why_matched': role_info['why_matched'],
            'sample_neighbors': [item for item in neighbors if item],
        }
        role = role_info['role']
        if role in _BUCKETS:
            buckets[_BUCKETS[role]].append(payload)
        if node.get('file_path'):
            module_roles.setdefault(node['file_path'], Counter())[role] += 1
    for key in buckets:
        buckets[key].sort(key=lambda item: (-item['confidence'], item['qualified_name'] or ''))
        buckets[key] = buckets[key][:limit]
    hot_symbols = sorted(
        [
            {
                'qualified_name': node.get('qualified_name'),
                'file_path': node.get('file_path'),
                'degree': degree.get(node.get('symbol_id') or node.get('id'), 0),
                'role': classify_symbol_role(node)['role'],
            }
            for node in nodes
        ],
        key=lambda item: (-item['degree'], item['qualified_name'] or ''),
    )[:limit]
    hot_modules = [
        {
            'file_path': file_path,
            'symbol_count': sum(counter.values()),
            'role_summary': dict(counter.most_common(3)),
        }
        for file_path, counter in sorted(module_roles.items(), key=lambda item: (-sum(item[1].values()), item[0]))[:limit]
    ]
    return {**buckets, 'hot_modules': hot_modules, 'hot_symbols': hot_symbols}


def build_architecture_paths(graph: dict[str, Any], repo_id: str, anchors: list[dict[str, Any]], max_paths: int = 5) -> list[dict[str, Any]]:
    nodes = graph['nodes']
    canonical_nodes, canonical_map = _canonical_symbol_groups(graph, repo_id)
    canonical_node_ids = {node.get('symbol_id') or node.get('id') for node in canonical_nodes}
    forward: dict[str, list[dict[str, Any]]] = {}
    reverse: dict[str, list[dict[str, Any]]] = {}
    all_edges = [*graph['edges'], *_alias_edges(graph, repo_id)]
    for edge in all_edges:
        if edge['type'] not in _PATH_EDGE_TYPES:
            continue
        forward.setdefault(edge['source'], []).append(edge)
        reverse.setdefault(edge['target'], []).append(edge)

    def shortest_path(start_id: str, direction: str, target_roles: set[str], max_depth: int = 4) -> list[str]:
        adjacency = forward if direction == 'forward' else reverse
        queue = deque([(start_id, [start_id])])
        seen = {start_id}
        while queue:
            node_id, path = queue.popleft()
            if len(path) - 1 >= max_depth:
                continue
            for edge in adjacency.get(node_id, []):
                next_id = edge['target'] if direction == 'forward' else edge['source']
                if next_id in seen:
                    continue
                seen.add(next_id)
                next_node = nodes.get(next_id)
                if not next_node or next_node.get('repo_id') != repo_id:
                    continue
                next_path = [*path, next_id]
                role = classify_symbol_role(next_node)['role']
                if role in target_roles:
                    return next_path
                queue.append((next_id, next_path))
        return [start_id]

    def extend_forward_chain(path_ids: list[str]) -> list[str]:
        if not path_ids:
            return path_ids
        roles = [classify_symbol_role(nodes.get(node_id, {}))['role'] for node_id in path_ids]
        last_id = path_ids[-1]
        if any(role in {'store', 'backend', 'client'} for role in roles):
            return path_ids
        if roles and roles[-1] in {'entry', 'router'}:
            service_path = shortest_path(last_id, 'forward', {'service', 'manager', 'pipeline', 'store', 'backend', 'client'})
            if len(service_path) > 1:
                path_ids = [*path_ids, *service_path[1:]]
                last_id = path_ids[-1]
                roles = [classify_symbol_role(nodes.get(node_id, {}))['role'] for node_id in path_ids]
        if roles and roles[-1] in {'service', 'manager', 'pipeline'}:
            backend_path = shortest_path(last_id, 'forward', {'store', 'backend', 'client'})
            if len(backend_path) > 1:
                path_ids = [*path_ids, *backend_path[1:]]
        return path_ids

    def missing_roles(roles: list[str]) -> list[str]:
        required = ['service']
        if any(role in {'entry', 'router'} for role in roles):
            required = ['entry_or_router', 'service', 'store_or_backend']
        missing = []
        if 'entry_or_router' in required and not any(role in {'entry', 'router'} for role in roles):
            missing.append('entry_or_router')
        if 'service' in required and 'service' not in roles:
            missing.append('service')
        if 'store_or_backend' in required and not any(role in {'store', 'backend', 'client'} for role in roles):
            missing.append('store_or_backend')
        return missing

    paths = []
    seen_anchor_ids: set[str] = set()
    for anchor in anchors[:max_paths * 2]:
        anchor_id = canonical_map.get(anchor.get('symbol_id') or anchor.get('id'), anchor.get('symbol_id') or anchor.get('id'))
        if not anchor_id or anchor_id in seen_anchor_ids or anchor_id not in canonical_node_ids:
            continue
        seen_anchor_ids.add(anchor_id)
        node = nodes.get(anchor_id)
        if not node:
            continue
        anchor_role = classify_symbol_role(node)['role']
        upstream = []
        if anchor_role not in {'entry', 'router'}:
            upstream = shortest_path(anchor_id, 'reverse', {'entry', 'router', 'service'})
            if upstream == [anchor_id]:
                upstream = []
        downstream = shortest_path(anchor_id, 'forward', {'service', 'manager', 'pipeline', 'store', 'backend', 'client'})
        combined = [*upstream[:-1], anchor_id, *downstream[1:]] if upstream else downstream
        if not combined:
            combined = [anchor_id]
        combined = extend_forward_chain(combined)
        materialized_nodes = []
        edges = []
        roles = []
        for index, node_id in enumerate(combined):
            node_payload = nodes.get(node_id, {})
            role_info = classify_symbol_role(node_payload)
            roles.append(role_info['role'])
            materialized_nodes.append({
                'qualified_name': node_payload.get('qualified_name'),
                'file_path': node_payload.get('file_path'),
                'role': role_info['role'],
            })
            if index + 1 < len(combined):
                next_id = combined[index + 1]
                edge = next((item for item in forward.get(node_id, []) if item['target'] == next_id), None)
                if edge:
                    edges.append({'type': edge['type'], 'source': node_payload.get('qualified_name'), 'target': nodes.get(next_id, {}).get('qualified_name')})
        miss = missing_roles(roles)
        is_complete = not miss and any(role in {'store', 'backend', 'client'} for role in roles)
        confidence = 0.35 + min(len(edges), 5) * 0.1 + (0.15 if is_complete else 0)
        path_kind = 'entry_to_backend' if is_complete else 'router_to_service' if any(role in {'router', 'entry'} for role in roles) and any(role == 'service' for role in roles) else 'service_to_store' if any(role in {'service', 'manager', 'pipeline'} for role in roles) and any(role in {'store', 'backend', 'client'} for role in roles) else 'symbol_context'
        reason = path_kind
        paths.append({
            'reason': reason,
            'path_kind': path_kind,
            'confidence': round(min(confidence, 0.95), 3),
            'nodes': materialized_nodes,
            'edges': edges,
            'role_sequence': roles,
            'is_complete_pipeline': is_complete,
            'missing_hops': miss,
        })
    return paths[:max_paths]
