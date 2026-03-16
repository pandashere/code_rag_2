from __future__ import annotations

from query.architecture import build_architecture_overview, build_architecture_paths


def sample_graph():
    nodes = {
        'entry': {'id': 'entry', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'api/main.py', 'module_name': 'api.main', 'qualified_name': 'api.main.create_app', 'name': 'create_app', 'kind': 'function'},
        'service': {'id': 'service', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'services/query_service.py', 'module_name': 'services.query_service', 'qualified_name': 'services.query_service.QueryService.search', 'name': 'search', 'kind': 'method'},
        'store': {'id': 'store', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'storage/graph_store.py', 'module_name': 'storage.graph_store', 'qualified_name': 'storage.graph_store.create_graph_store', 'name': 'create_graph_store', 'kind': 'function'},
    }
    edges = [
        {'type': 'CALLS', 'source': 'entry', 'target': 'service', 'properties': {}},
        {'type': 'CALLS', 'source': 'service', 'target': 'store', 'properties': {}},
    ]
    return {'nodes': nodes, 'edges': edges}


def test_architecture_overview_includes_neighbors_and_role_summary():
    overview = build_architecture_overview(sample_graph(), 'repo', limit=5)
    assert overview['entrypoints']
    assert overview['entrypoints'][0]['sample_neighbors']
    assert overview['hot_modules'][0]['role_summary']


def test_architecture_paths_marks_complete_pipeline():
    graph = sample_graph()
    anchors = [graph['nodes']['entry']]
    paths = build_architecture_paths(graph, 'repo', anchors, max_paths=3)
    assert paths
    assert paths[0]['edges']
    assert paths[0]['is_complete_pipeline'] is True
    assert paths[0]['missing_hops'] == []
    assert paths[0]['path_kind'] == 'entry_to_backend'



def test_architecture_paths_can_jump_via_alias_edges():
    graph = {
        'nodes': {
            'src_fn': {'id': 'src_fn', 'symbol_id': 'src_fn', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'src/math.cpp', 'module_name': 'src.math', 'qualified_name': 'src.math.demo.multiply', 'name': 'multiply', 'kind': 'function', 'metadata': {'alias_qualified_names': ['include.math.demo.multiply']}},
            'hdr_fn': {'id': 'hdr_fn', 'symbol_id': 'hdr_fn', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'include/math.hpp', 'module_name': 'include.math', 'qualified_name': 'include.math.demo.multiply', 'name': 'multiply', 'kind': 'function', 'metadata': {}},
            'service': {'id': 'service', 'symbol_id': 'service', 'repo_id': 'repo', 'labels': ['Symbol', 'Function'], 'file_path': 'services/query_service.py', 'module_name': 'services.query_service', 'qualified_name': 'services.query_service.QueryService.search', 'name': 'search', 'kind': 'method'},
        },
        'edges': [
            {'type': 'CALLS', 'source': 'hdr_fn', 'target': 'service', 'properties': {}},
        ],
    }
    paths = build_architecture_paths(graph, 'repo', [graph['nodes']['src_fn']], max_paths=3)
    assert paths
    flat = [edge['type'] for edge in paths[0]['edges']]
    assert 'ALIAS_OF' in flat
