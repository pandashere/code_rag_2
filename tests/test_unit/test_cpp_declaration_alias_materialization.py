from __future__ import annotations

from storage.graph_store import _materialize_cross_file_cpp_edges


def test_materialize_cross_file_cpp_edges_creates_alias_and_placeholder_method():
    repo_id = 'repo_demo'
    graph = {
        'nodes': {
            'src_class': {
                'id': 'src_class', 'labels': ['Symbol', 'Class'], 'repo_id': repo_id,
                'file_path': 'src/impl.cpp', 'module_name': 'src.impl', 'symbol_id': 'src_class',
                'kind': 'class', 'name': 'Api', 'qualpath': 'Api', 'qualified_name': 'src.impl.Api',
                'line_start': 1, 'line_end': 1, 'signature': 'class Api',
                'metadata': {'clangd_declaration_file_path': 'include/api.hpp', 'source_kind': 'placeholder'},
            },
            'src_method': {
                'id': 'src_method', 'labels': ['Symbol', 'Function'], 'repo_id': repo_id,
                'file_path': 'src/impl.cpp', 'module_name': 'src.impl', 'symbol_id': 'src_method',
                'kind': 'method', 'name': 'ping', 'qualpath': 'Api.ping', 'qualified_name': 'src.impl.Api.ping',
                'line_start': 2, 'line_end': 2, 'signature': 'ping()',
                'metadata': {'clangd_declaration_file_path': 'include/api.hpp', 'clangd_owner_name': 'Api', 'source_kind': 'definition'},
            },
            'hdr_class': {
                'id': 'hdr_class', 'labels': ['Symbol', 'Class'], 'repo_id': repo_id,
                'file_path': 'include/api.hpp', 'module_name': 'include.api', 'symbol_id': 'hdr_class',
                'kind': 'class', 'name': 'Api', 'qualpath': 'Api', 'qualified_name': 'include.api.Api',
                'line_start': 1, 'line_end': 1, 'signature': 'class Api',
                'metadata': {'source_kind': 'definition'},
            },
        },
        'edges': [],
    }

    _materialize_cross_file_cpp_edges(repo_id, graph, {'src_class', 'src_method'})

    alias_edges = [edge for edge in graph['edges'] if edge['type'] == 'ALIAS_OF']
    contains_edges = [edge for edge in graph['edges'] if edge['type'] == 'CONTAINS']
    assert len(alias_edges) >= 2
    assert any(edge['properties'].get('resolution_kind') == 'clangd_declaration_alias' for edge in alias_edges)
    assert contains_edges
    assert any(node.get('file_path') == 'include/api.hpp' and node.get('kind') == 'method' for node in graph['nodes'].values())
