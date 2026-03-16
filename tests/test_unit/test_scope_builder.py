from __future__ import annotations

import ast

from extractors.python.scopes import ScopeBuilder



def test_scope_builder_tracks_bound_names_directives_and_comprehension_scopes():
    source = '''
x = 1

def outer(a):
    local = 1
    values = [i for i in range(3)]
    def inner():
        nonlocal local
        global x
        y = 2
        return local + y + x
    return inner
'''
    tree = ast.parse(source)
    frames = ScopeBuilder().build(tree)
    outer = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == 'outer')
    inner = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == 'inner')
    comp = next(node for node in ast.walk(tree) if isinstance(node, ast.ListComp))
    outer_frame = frames[outer]
    inner_frame = frames[inner]
    comp_frame = frames[comp]
    assert {'a', 'local', 'values', 'inner'} <= outer_frame.bound_names
    assert inner_frame.nonlocal_names == {'local'}
    assert inner_frame.global_names == {'x'}
    assert 'y' in inner_frame.bound_names
    assert 'i' in comp_frame.bound_names
    assert 'i' not in outer_frame.bound_names
