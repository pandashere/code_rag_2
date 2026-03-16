from __future__ import annotations

from query.architecture import build_architecture_overview


def test_architecture_overview_dedupes_alias_linked_cpp_symbols():
    graph = {
        'nodes': {
            'src_cls': {'id': 'src_cls', 'symbol_id': 'src_cls', 'repo_id': 'repo', 'labels': ['Symbol', 'Class'], 'file_path': 'src/shape.cpp', 'module_name': 'src.shape', 'qualified_name': 'src.shape.demo.Square', 'name': 'Square', 'kind': 'class', 'metadata': {'source_kind': 'definition', 'alias_qualified_names': ['include.shape.demo.Square']}},
            'hdr_cls': {'id': 'hdr_cls', 'symbol_id': 'hdr_cls', 'repo_id': 'repo', 'labels': ['Symbol', 'Class'], 'file_path': 'include/shape.hpp', 'module_name': 'include.shape', 'qualified_name': 'include.shape.demo.Square', 'name': 'Square', 'kind': 'class', 'metadata': {'source_kind': 'declaration'}},
            'service': {'id': 'service', 'symbol_id': 'service', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'services/query_service.py', 'module_name': 'services.query_service', 'qualified_name': 'services.query_service.QueryService.search', 'name': 'search', 'kind': 'method', 'metadata': {}},
        },
        'edges': [
            {'type': 'ALIAS_OF', 'source': 'src_cls', 'target': 'hdr_cls', 'properties': {}},
            {'type': 'ALIAS_OF', 'source': 'hdr_cls', 'target': 'src_cls', 'properties': {}},
            {'type': 'CALLS', 'source': 'src_cls', 'target': 'service', 'properties': {}},
        ],
    }
    overview = build_architecture_overview(graph, 'repo', limit=10)
    names = [item['qualified_name'] for item in overview['hot_symbols']]
    assert names.count('src.shape.demo.Square') == 1
    assert 'include.shape.demo.Square' not in names
