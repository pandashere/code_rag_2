from __future__ import annotations

from pathlib import Path
from typing import Any

from extractors.id_utils import stable_symbol_id


def add_include_module_nodes_and_edges(
    repo_id: str,
    current_module_name: str,
    language: str,
    graph_nodes: list[dict[str, Any]],
    graph_edges: list[dict[str, Any]],
    module_dependencies: list[dict[str, Any]],
) -> None:
    existing_ids = {node['id'] for node in graph_nodes}
    module_symbol = next((node for node in graph_nodes if node.get('kind') == 'module' and node.get('qualified_name') == current_module_name), None)
    if not module_symbol:
        return
    existing_edges = {(edge['type'], edge['source'], edge['target']) for edge in graph_edges}
    for dep in module_dependencies:
        if dep.get('edge_kind') != 'include':
            continue
        include_name = str(dep['dst_module'])
        include_module = _module_name_from_include(include_name)
        include_symbol_id = stable_symbol_id(repo_id, include_module, include_module, 'module')
        if include_symbol_id not in existing_ids:
            graph_nodes.append(
                {
                    'id': include_symbol_id,
                    'labels': ['Symbol'],
                    'repo_id': repo_id,
                    'file_path': include_name,
                    'module_name': include_module,
                    'symbol_id': include_symbol_id,
                    'kind': 'module',
                    'name': include_module.split('.')[-1],
                    'qualpath': include_module,
                    'qualified_name': include_module,
                    'line_start': 1,
                    'line_end': 1,
                    'signature': include_name,
                    'version_hash': 'include_placeholder',
                    'metadata': {'language': language, 'include_placeholder': True},
                }
            )
            existing_ids.add(include_symbol_id)
        edge_key = ('IMPORTS', module_symbol['symbol_id'], include_symbol_id)
        if edge_key not in existing_edges:
            graph_edges.append(
                {
                    'type': 'IMPORTS',
                    'source': module_symbol['symbol_id'],
                    'target': include_symbol_id,
                    'properties': {'confidence': dep.get('confidence', 1.0), 'resolution_kind': 'include'},
                }
            )
            existing_edges.add(edge_key)


def add_alias_edges(repo_id: str, graph_nodes: list[dict[str, Any]], graph_edges: list[dict[str, Any]]) -> None:
    by_qn = {node.get('qualified_name'): node for node in graph_nodes if node.get('qualified_name')}
    existing_edges = {(edge['type'], edge['source'], edge['target']) for edge in graph_edges}
    for node in graph_nodes:
        source_id = node.get('symbol_id') or node.get('id')
        if not source_id:
            continue
        aliases = ((node.get('metadata') or {}).get('alias_qualified_names') or [])
        for alias in aliases:
            target = by_qn.get(alias)
            if target is None:
                continue
            target_id = target.get('symbol_id') or target.get('id')
            for left, right in ((source_id, target_id), (target_id, source_id)):
                key = ('ALIAS_OF', left, right)
                if left == right or key in existing_edges:
                    continue
                existing_edges.add(key)
                graph_edges.append(
                    {
                        'type': 'ALIAS_OF',
                        'source': left,
                        'target': right,
                        'properties': {'confidence': 0.6, 'resolution_kind': 'source_header_alias'},
                    }
                )


def add_hierarchy_and_override_edges(module_name: str, symbols: list[dict[str, Any]], graph_edges: list[dict[str, Any]]) -> None:
    by_qn = {symbol['qualified_name']: symbol for symbol in symbols}
    methods_by_class: dict[str, dict[str, dict[str, Any]]] = {}
    for symbol in symbols:
        if symbol.get('kind') == 'method':
            class_qn = '.'.join(str(symbol.get('qualified_name')).split('.')[:-1])
            methods_by_class.setdefault(class_qn, {})[symbol['name']] = symbol
    existing_edges = {(edge['type'], edge['source'], edge['target']) for edge in graph_edges}
    for symbol in symbols:
        if symbol.get('kind') not in {'class', 'struct'}:
            continue
        bases = list((symbol.get('metadata') or {}).get('bases') or [])
        if not bases:
            continue
        for base_name in bases:
            base_qn = _resolve_base_qn(module_name, symbol['qualified_name'], base_name, by_qn)
            if not base_qn:
                continue
            base_symbol = by_qn[base_qn]
            inherit_key = ('INHERITS', symbol['symbol_id'], base_symbol['symbol_id'])
            if inherit_key not in existing_edges:
                graph_edges.append(
                    {
                        'type': 'INHERITS',
                        'source': symbol['symbol_id'],
                        'target': base_symbol['symbol_id'],
                        'properties': {'confidence': 0.8, 'resolution_kind': 'same_file_hierarchy'},
                    }
                )
                existing_edges.add(inherit_key)
            derived_methods = methods_by_class.get(symbol['qualified_name'], {})
            base_methods = methods_by_class.get(base_qn, {})
            for method_name, derived_method in derived_methods.items():
                base_method = base_methods.get(method_name)
                if not base_method:
                    continue
                override_key = ('OVERRIDES', derived_method['symbol_id'], base_method['symbol_id'])
                if override_key in existing_edges:
                    continue
                graph_edges.append(
                    {
                        'type': 'OVERRIDES',
                        'source': derived_method['symbol_id'],
                        'target': base_method['symbol_id'],
                        'properties': {'confidence': 0.7, 'resolution_kind': 'same_file_override'},
                    }
                )
                existing_edges.add(override_key)


def _module_name_from_include(include_name: str) -> str:
    path = Path(include_name)
    without_suffix = include_name[:-len(path.suffix)] if path.suffix else include_name
    return without_suffix.replace('/', '.').replace('\\', '.')


def _resolve_base_qn(module_name: str, class_qn: str, base_name: str, by_qn: dict[str, dict[str, Any]]) -> str | None:
    bare = base_name.split('::')[-1]
    if '::' in base_name:
        candidate = f"{module_name}.{base_name.replace('::', '.')}"
        if candidate in by_qn:
            return candidate
    parts = class_qn.split('.')[:-1]
    for idx in range(len(parts), 0, -1):
        prefix = '.'.join(parts[:idx])
        candidate = f"{prefix}.{bare}"
        if candidate in by_qn:
            return candidate
    candidate = f"{module_name}.{bare}"
    if candidate in by_qn:
        return candidate
    return None
