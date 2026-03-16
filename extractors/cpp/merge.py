from __future__ import annotations

from typing import Any

from extractors.models import ExtractResult


def merge_cpp_extract_results(results: list[dict[str, Any]]) -> ExtractResult:
    if not results:
        raise ValueError('results must not be empty')
    base: ExtractResult = results[0]['result']
    nodes_by_id = {node['id']: dict(node) for node in base.graph_nodes}
    chunks_by_id = {chunk.chunk_id: chunk for chunk in base.chunks}
    edges = list(base.graph_edges)
    edge_keys = {_edge_key(edge) for edge in edges}
    conflict_kinds: set[str] = set()
    observed_commands: list[str] = []
    ast_kinds: list[str] = []
    for bundle in results:
        command = bundle.get('command')
        ast_result = bundle.get('ast_result') or {}
        result: ExtractResult = bundle['result']
        if command is not None and getattr(command, 'command_hash', None):
            observed_commands.append(command.command_hash)
        if ast_result.get('ast_kind'):
            ast_kinds.append(ast_result['ast_kind'])
        for node in result.graph_nodes:
            existing = nodes_by_id.get(node['id'])
            if existing and _node_conflicts(existing, node):
                if existing.get('signature') != node.get('signature'):
                    conflict_kinds.add('signature_mismatch')
                if existing.get('line_start') != node.get('line_start') or existing.get('line_end') != node.get('line_end'):
                    conflict_kinds.add('span_mismatch')
            nodes_by_id[node['id']] = dict(node)
        for edge in result.graph_edges:
            key = _edge_key(edge)
            if key not in edge_keys:
                edge_keys.add(key)
                edges.append(edge)
        for chunk in result.chunks:
            chunks_by_id.setdefault(chunk.chunk_id, chunk)

    merged = ExtractResult(
        file_path=base.file_path,
        module_name=base.module_name,
        language=base.language,
        content_hash=base.content_hash,
        size_bytes=base.size_bytes,
        parse_status=base.parse_status,
        parse_error=base.parse_error,
        active_version=base.active_version,
        graph_nodes=list(nodes_by_id.values()),
        graph_edges=edges,
        chunks=list(chunks_by_id.values()),
        module_dependencies=base.module_dependencies,
        symbol_dependencies=base.symbol_dependencies,
        warnings=sorted(set(base.warnings + (['cpp_tu_merge_conflict'] if conflict_kinds else []))),
        raw=dict(base.raw),
    )
    merged.raw.update(
        {
            'extractor_kind': 'cpp_clang_ast_merged',
            'tu_observation': {
                'merge_conflict': bool(conflict_kinds),
                'conflict_kinds': sorted(conflict_kinds),
                'observed_commands': observed_commands,
                'observation_count': len(results),
                'ast_kinds': sorted(set(ast_kinds)),
                'file_path': base.file_path,
            },
        }
    )
    return merged


def _edge_key(edge: dict[str, Any]) -> tuple[str, str, str, tuple[tuple[str, Any], ...]]:
    props = tuple(sorted((edge.get('properties') or {}).items()))
    return edge['type'], edge['source'], edge['target'], props


def _node_conflicts(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return any(
        left.get(field) != right.get(field)
        for field in ('qualified_name', 'signature', 'line_start', 'line_end')
    )
