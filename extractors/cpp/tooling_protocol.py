from __future__ import annotations

from typing import Any

_REQUIRED_OBSERVE_KEYS = {'graph_nodes', 'graph_edges'}


def normalize_tooling_response(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError('tooling response must be an object')
    mode = payload.get('mode')
    if mode == 'observe_v1':
        return normalize_observe_v1(payload)
    if mode == 'ast_dump_json':
        return normalize_ast_dump_json(payload)
    if 'payload' in payload and payload.get('ast_kind'):
        return normalize_ast_dump_json({**payload, 'mode': 'ast_dump_json'})
    raise ValueError('unknown tooling response mode')


def normalize_observe_v1(payload: dict[str, Any]) -> dict[str, Any]:
    result = payload.get('result')
    if not isinstance(result, dict):
        raise ValueError('observe_v1.result must be an object')
    missing = sorted(_REQUIRED_OBSERVE_KEYS - set(result))
    if missing:
        raise ValueError(f'observe_v1.result missing keys: {missing}')
    if not isinstance(result.get('graph_nodes'), list):
        raise ValueError('observe_v1.result.graph_nodes must be a list')
    if not isinstance(result.get('graph_edges'), list):
        raise ValueError('observe_v1.result.graph_edges must be a list')
    normalized = dict(payload)
    normalized.setdefault('status', 'ok')
    normalized['mode'] = 'observe_v1'
    normalized['result'] = result
    return normalized


def normalize_ast_dump_json(payload: dict[str, Any]) -> dict[str, Any]:
    ast_payload = payload.get('payload')
    if not isinstance(ast_payload, dict):
        raise ValueError('ast_dump_json.payload must be an object')
    normalized = dict(payload)
    normalized.setdefault('status', 'ok')
    normalized['mode'] = 'ast_dump_json'
    normalized.setdefault('ast_kind', ast_payload.get('kind'))
    normalized.setdefault('inner_count', len(ast_payload.get('inner', [])) if isinstance(ast_payload.get('inner'), list) else 0)
    normalized['payload'] = ast_payload
    return normalized
