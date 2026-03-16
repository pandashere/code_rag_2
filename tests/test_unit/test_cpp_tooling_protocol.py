from __future__ import annotations

import pytest

from extractors.cpp.tooling_protocol import normalize_ast_dump_json, normalize_observe_v1, normalize_tooling_response


def test_normalize_observe_v1_accepts_minimal_payload():
    payload = {'mode': 'observe_v1', 'result': {'graph_nodes': [], 'graph_edges': []}}
    normalized = normalize_observe_v1(payload)
    assert normalized['mode'] == 'observe_v1'
    assert normalized['status'] == 'ok'


def test_normalize_ast_dump_json_accepts_payload():
    payload = {'mode': 'ast_dump_json', 'payload': {'kind': 'TranslationUnitDecl', 'inner': []}}
    normalized = normalize_ast_dump_json(payload)
    assert normalized['mode'] == 'ast_dump_json'
    assert normalized['ast_kind'] == 'TranslationUnitDecl'
    assert normalized['inner_count'] == 0


def test_normalize_tooling_response_rejects_bad_observe_payload():
    with pytest.raises(ValueError):
        normalize_tooling_response({'mode': 'observe_v1', 'result': {'graph_nodes': []}})
