from __future__ import annotations

from extractors.cpp.clangd_backend import _call_item_to_payload, _type_item_to_payload


def test_type_item_to_payload():
    item = {'name': 'Square', 'detail': 'demo', 'uri': 'file:///tmp/repo/include/shape.hpp'}
    payload = _type_item_to_payload(item, 'ancestor')
    assert payload['qualified_name'] == 'demo.Square'
    assert payload['relation'] == 'ancestor'
    assert payload['source'] == 'clangd_type_hierarchy'


def test_call_item_to_payload():
    item = {'name': 'multiply', 'detail': 'demo', 'uri': 'file:///tmp/repo/src/math.cpp'}
    payload = _call_item_to_payload(item)
    assert payload['qualified_name'] == 'demo.multiply'
    assert payload['source'] == 'clangd_call_hierarchy'
