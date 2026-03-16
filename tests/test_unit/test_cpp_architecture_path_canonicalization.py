from __future__ import annotations

from query.architecture import build_architecture_paths


def test_architecture_paths_dedupes_alias_linked_cpp_anchors():
    graph = {
        'nodes': {
            'src_fn': {'id': 'src_fn', 'symbol_id': 'src_fn', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'src/math.cpp', 'module_name': 'src.math', 'qualified_name': 'src.math.demo.multiply', 'name': 'multiply', 'kind': 'function', 'metadata': {'source_kind': 'definition', 'alias_qualified_names': ['include.math.demo.multiply']}},
            'hdr_fn': {'id': 'hdr_fn', 'symbol_id': 'hdr_fn', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'include/math.hpp', 'module_name': 'include.math', 'qualified_name': 'include.math.demo.multiply', 'name': 'multiply', 'kind': 'function', 'metadata': {'source_kind': 'declaration'}},
            'service': {'id': 'service', 'symbol_id': 'service', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'services/query_service.py', 'module_name': 'services.query_service', 'qualified_name': 'services.query_service.QueryService.search', 'name': 'search', 'kind': 'method', 'metadata': {}},
        },
        'edges': [
            {'type': 'ALIAS_OF', 'source': 'src_fn', 'target': 'hdr_fn', 'properties': {}},
            {'type': 'ALIAS_OF', 'source': 'hdr_fn', 'target': 'src_fn', 'properties': {}},
            {'type': 'CALLS', 'source': 'hdr_fn', 'target': 'service', 'properties': {}},
        ],
    }
    paths = build_architecture_paths(graph, 'repo', [graph['nodes']['src_fn'], graph['nodes']['hdr_fn']], max_paths=5)
    assert len(paths) == 1
    assert paths[0]['nodes'][0]['qualified_name'] == 'src.math.demo.multiply'
    assert paths[0]['nodes'][-1]['qualified_name'] == 'services.query_service.QueryService.search'
