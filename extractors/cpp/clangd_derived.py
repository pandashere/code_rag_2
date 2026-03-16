from __future__ import annotations

from pathlib import Path
from typing import Any

from config import CppConfig
from extractors.cpp.clangd_backend import ClangdBackend, _call_item_to_payload, _resolve_repo_path, _type_item_to_payload
from extractors.cpp.clangd_lsp import ClangdLspClient
from extractors.models import ExtractResult
from services.cpp_backend_logic import resolve_cpp_atomic_backend


_CALLABLE_KINDS = {'function', 'method'}
_CLASS_KINDS = {'class', 'struct'}


def _repo_relative(repo_root: str, file_path: str) -> str:
    try:
        return Path(file_path).resolve().relative_to(Path(repo_root).resolve()).as_posix()
    except Exception:
        return file_path.replace('\\', '/').lstrip('/')


def _owner_name(node: dict[str, Any]) -> str | None:
    qn = str(node.get('qualified_name') or '')
    parts = qn.split('.')
    if node.get('kind') == 'method' and len(parts) >= 2:
        return parts[-2]
    return None


def apply_clangd_derived_graph(result: ExtractResult, repo_root: str, cpp_config: CppConfig) -> ExtractResult:
    if result.language != 'cpp':
        return result
    compile_db_path = (result.raw or {}).get('compile_db_path')
    backend_mode = resolve_cpp_atomic_backend(
        {
            'detected': True,
            'compile_db_status': 'found' if compile_db_path else 'missing',
            'clangd': {'status': ClangdBackend(repo_root, cpp_config).probe().get('status')},
        },
        cpp_config.backend_preference,
    )
    if backend_mode not in {'clangd_primary', 'clangd', 'hybrid'}:
        return result
    backend = ClangdBackend(repo_root, cpp_config)
    probe = backend.probe()
    if probe.get('status') != 'clangd_ready':
        return result
    binary = backend.locate()
    if not binary:
        return result

    file_path = _resolve_repo_path(repo_root, result.file_path)
    symbol_nodes = [node for node in result.graph_nodes if 'Symbol' in node.get('labels', []) and node.get('file_path') == result.file_path]
    by_qn = {str(node.get('qualified_name')): node for node in symbol_nodes if node.get('qualified_name')}
    by_symbol_id = {str(node.get('symbol_id')): node for node in symbol_nodes if node.get('symbol_id')}
    methods_by_class: dict[str, dict[str, dict[str, Any]]] = {}
    for node in symbol_nodes:
        if node.get('kind') == 'method':
            class_qn = '.'.join(str(node.get('qualified_name') or '').split('.')[:-1])
            methods_by_class.setdefault(class_qn, {})[str(node.get('name') or '')] = node

    existing_edges = {(edge['type'], edge['source'], edge['target']): edge for edge in result.graph_edges}
    added_edges = 0
    declaration_hints = 0

    def add_edge(edge_type: str, source_id: str, target_id: str, properties: dict[str, Any]) -> None:
        nonlocal added_edges
        if not source_id or not target_id or source_id == target_id:
            return
        key = (edge_type, source_id, target_id)
        current = existing_edges.get(key)
        if current is not None:
            current_props = dict(current.get('properties') or {})
            changed = False
            for prop_key, prop_value in properties.items():
                if current_props.get(prop_key) != prop_value:
                    current_props[prop_key] = prop_value
                    changed = True
            if changed:
                current['properties'] = current_props
                added_edges += 1
            return
        edge = {'type': edge_type, 'source': source_id, 'target': target_id, 'properties': properties}
        existing_edges[key] = edge
        result.graph_edges.append(edge)
        added_edges += 1

    with ClangdLspClient(binary.as_posix(), repo_root, timeout_seconds=backend.timeout_seconds) as client:
        init = client.initialize(repo_root)
        if init.get('error'):
            return result
        client.initialized()
        client.did_open(file_path)

        for node in symbol_nodes:
            kind = str(node.get('kind') or '')
            line = int(node.get('line_start') or 1)
            if kind in _CALLABLE_KINDS:
                items = client.prepare_call_hierarchy(file_path, line, 0)
                if items:
                    outgoing = client.outgoing_calls(items[0])
                    for raw in outgoing:
                        target = raw.get('to') if isinstance(raw, dict) else None
                        if not isinstance(target, dict):
                            continue
                        payload = _call_item_to_payload(target, repo_root)
                        target_node = by_qn.get(payload['qualified_name'])
                        if not target_node:
                            continue
                        add_edge(
                            'CALLS',
                            str(node.get('symbol_id') or ''),
                            str(target_node.get('symbol_id') or ''),
                            {'confidence': 0.92, 'resolution_kind': 'clangd_call_hierarchy', 'origin': 'clangd_direct'},
                        )
            if kind in _CALLABLE_KINDS | _CLASS_KINDS:
                declarations = client.declaration(file_path, line, 0)
                for raw_decl in declarations:
                    if not isinstance(raw_decl, dict):
                        continue
                    decl_uri = raw_decl.get('uri') or ''
                    decl_path = decl_uri.replace('file://', '') if decl_uri.startswith('file://') else decl_uri
                    if not decl_path:
                        continue
                    rel_decl_path = _repo_relative(repo_root, decl_path)
                    if rel_decl_path == result.file_path:
                        continue
                    metadata = dict(node.get('metadata') or {})
                    metadata['clangd_declaration_file_path'] = rel_decl_path
                    owner_name = _owner_name(node)
                    if owner_name:
                        metadata['clangd_owner_name'] = owner_name
                    node['metadata'] = metadata
                    declaration_hints += 1
                    break
            if kind in _CLASS_KINDS:
                items = client.prepare_type_hierarchy(file_path, line, 0)
                if items:
                    current = items[0]
                    for raw in client.type_hierarchy_supertypes(current):
                        payload = _type_item_to_payload(raw, repo_root, 'ancestor')
                        target_node = by_qn.get(payload['qualified_name'])
                        if not target_node:
                            continue
                        add_edge(
                            'INHERITS',
                            str(node.get('symbol_id') or ''),
                            str(target_node.get('symbol_id') or ''),
                            {'confidence': 0.94, 'resolution_kind': 'clangd_type_hierarchy', 'origin': 'clangd_direct'},
                        )
                        derived_methods = methods_by_class.get(str(node.get('qualified_name') or ''), {})
                        base_methods = methods_by_class.get(str(target_node.get('qualified_name') or ''), {})
                        for method_name, derived_method in derived_methods.items():
                            base_method = base_methods.get(method_name)
                            if not base_method:
                                continue
                            add_edge(
                                'OVERRIDES',
                                str(derived_method.get('symbol_id') or ''),
                                str(base_method.get('symbol_id') or ''),
                                {'confidence': 0.88, 'resolution_kind': 'clangd_override_derived', 'origin': 'clangd_derived'},
                            )
                    for raw in client.type_hierarchy_subtypes(current):
                        payload = _type_item_to_payload(raw, repo_root, 'descendant')
                        child_node = by_qn.get(payload['qualified_name'])
                        if not child_node:
                            continue
                        add_edge(
                            'INHERITS',
                            str(child_node.get('symbol_id') or ''),
                            str(node.get('symbol_id') or ''),
                            {'confidence': 0.94, 'resolution_kind': 'clangd_type_hierarchy', 'origin': 'clangd_direct'},
                        )
        client.shutdown()

    if added_edges or declaration_hints:
        for node in result.graph_nodes:
            if 'Symbol' not in node.get('labels', []):
                continue
            metadata = dict(node.get('metadata') or {})
            if metadata.get('limitation') == 'fallback_cpp_extractor':
                metadata.pop('limitation', None)
            metadata['semantic_backend'] = 'clangd'
            metadata['derived_graph_status'] = 'clangd_derived'
            node['metadata'] = metadata
        raw = dict(result.raw or {})
        observation = dict(raw.get('tu_observation') or {})
        observation['clangd_derived'] = True
        observation['derived_edge_count'] = added_edges
        observation['declaration_hint_count'] = declaration_hints
        raw['tu_observation'] = observation
        raw['graph_derivation'] = 'clangd_derived'
        raw['semantic_backend'] = 'clangd'
        base_extractor = raw.get('extractor_kind')
        raw['legacy_base_extractor'] = base_extractor
        if base_extractor == 'cpp_fallback':
            raw['extractor_kind'] = 'cpp_clangd_derived_fallback'
        raw.pop('limitation', None)
        result.raw = raw
        result.warnings = [warning for warning in result.warnings if warning != 'cpp_fallback_extractor']
        if 'cpp_clangd_derived_graph' not in result.warnings:
            result.warnings.append('cpp_clangd_derived_graph')
    return result
