from __future__ import annotations

from extractors.cpp.callscan import build_call_edges


def test_virtual_dispatch_candidates_use_receiver_type_hierarchy():
    symbols = [
        {'symbol_id': 'base_cls', 'qualified_name': 'src.dispatch.demo.Base', 'name': 'Base', 'kind': 'class', 'module_name': 'src.dispatch', 'metadata': {}},
        {'symbol_id': 'base_area', 'qualified_name': 'src.dispatch.demo.Base.area', 'name': 'area', 'kind': 'method', 'module_name': 'src.dispatch', 'metadata': {}},
        {'symbol_id': 'square_cls', 'qualified_name': 'src.dispatch.demo.Square', 'name': 'Square', 'kind': 'class', 'module_name': 'src.dispatch', 'metadata': {'bases': ['Base']}},
        {'symbol_id': 'square_area', 'qualified_name': 'src.dispatch.demo.Square.area', 'name': 'area', 'kind': 'method', 'module_name': 'src.dispatch', 'metadata': {}},
        {'symbol_id': 'run_fn', 'qualified_name': 'src.dispatch.demo.run', 'qualpath': 'demo.run', 'name': 'run', 'kind': 'function', 'module_name': 'src.dispatch', 'line_start': 1, 'line_end': 3, 'signature': 'int run(Base* shape)'},
    ]
    source = 'int run(Base* shape) {\n    return shape->area();\n}\n'

    edges = build_call_edges('src.dispatch', source, symbols)
    may_calls = [edge for edge in edges if edge['type'] == 'MAY_CALL']
    targets = {edge['target'] for edge in may_calls}
    kinds = {edge['properties']['resolution_kind'] for edge in may_calls}

    assert 'base_area' in targets
    assert 'square_area' in targets
    assert 'virtual_dispatch_candidate' in kinds
