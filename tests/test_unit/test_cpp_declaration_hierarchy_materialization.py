from __future__ import annotations

from storage.graph_store import _materialize_cross_file_cpp_edges


def test_materialize_cross_file_cpp_edges_uses_declaration_bases_for_hierarchy_and_override():
    repo_id = 'repo_demo'
    graph = {
        'nodes': {
            'src_derived': {
                'id': 'src_derived', 'labels': ['Symbol', 'Class'], 'repo_id': repo_id,
                'file_path': 'src/shape.cpp', 'module_name': 'src.shape', 'symbol_id': 'src_derived',
                'kind': 'class', 'name': 'Derived', 'qualpath': 'Derived', 'qualified_name': 'src.shape.Derived',
                'line_start': 1, 'line_end': 1, 'signature': 'class Derived',
                'metadata': {'clangd_declaration_file_path': 'include/shape.hpp', 'source_kind': 'placeholder'},
            },
            'src_method': {
                'id': 'src_method', 'labels': ['Symbol', 'Function'], 'repo_id': repo_id,
                'file_path': 'src/shape.cpp', 'module_name': 'src.shape', 'symbol_id': 'src_method',
                'kind': 'method', 'name': 'area', 'qualpath': 'Derived.area', 'qualified_name': 'src.shape.Derived.area',
                'line_start': 2, 'line_end': 2, 'signature': 'area()',
                'metadata': {'clangd_declaration_file_path': 'include/shape.hpp', 'clangd_owner_name': 'Derived', 'source_kind': 'definition'},
            },
            'hdr_base': {
                'id': 'hdr_base', 'labels': ['Symbol', 'Class'], 'repo_id': repo_id,
                'file_path': 'include/shape.hpp', 'module_name': 'include.shape', 'symbol_id': 'hdr_base',
                'kind': 'class', 'name': 'Base', 'qualpath': 'Base', 'qualified_name': 'include.shape.Base',
                'line_start': 1, 'line_end': 1, 'signature': 'class Base', 'metadata': {'source_kind': 'definition'},
            },
            'hdr_base_method': {
                'id': 'hdr_base_method', 'labels': ['Symbol', 'Function'], 'repo_id': repo_id,
                'file_path': 'include/shape.hpp', 'module_name': 'include.shape', 'symbol_id': 'hdr_base_method',
                'kind': 'method', 'name': 'area', 'qualpath': 'Base.area', 'qualified_name': 'include.shape.Base.area',
                'line_start': 2, 'line_end': 2, 'signature': 'area()', 'metadata': {'source_kind': 'definition'},
            },
            'hdr_derived': {
                'id': 'hdr_derived', 'labels': ['Symbol', 'Class'], 'repo_id': repo_id,
                'file_path': 'include/shape.hpp', 'module_name': 'include.shape', 'symbol_id': 'hdr_derived',
                'kind': 'class', 'name': 'Derived', 'qualpath': 'Derived', 'qualified_name': 'include.shape.Derived',
                'line_start': 3, 'line_end': 3, 'signature': 'class Derived', 'metadata': {'source_kind': 'definition', 'bases': ['Base']},
            },
        },
        'edges': [],
    }

    _materialize_cross_file_cpp_edges(repo_id, graph, {'src_derived', 'src_method'})

    assert any(edge['type'] == 'INHERITS' and edge['source'] == 'src_derived' and edge['target'] == 'hdr_base' for edge in graph['edges'])
    assert any(edge['type'] == 'OVERRIDES' and edge['source'] == 'src_method' and edge['target'] == 'hdr_base_method' for edge in graph['edges'])
