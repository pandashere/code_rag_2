from __future__ import annotations

import re
from collections import defaultdict, deque

_CALL_RE = re.compile(r'(?<![\w:~])([A-Za-z_~][\w:~]*)\s*\(')
_MEMBER_CALL_RE = re.compile(r'([A-Za-z_][\w]*)\s*(?:->|\.)\s*([A-Za-z_~][\w]*)\s*\(')
_PARAM_RE = re.compile(r'([A-Za-z_][\w:<>]*)\s*(?:[&*]+)?\s+([A-Za-z_][\w]*)$')
_SKIP_NAMES = {
    'if', 'for', 'while', 'switch', 'return', 'sizeof', 'alignof', 'catch', 'static_cast', 'reinterpret_cast',
    'const_cast', 'dynamic_cast', 'new', 'delete', 'decltype', 'requires',
}


def build_call_edges(module_name: str, source: str, symbols: list[dict[str, object]]) -> list[dict[str, object]]:
    lines = source.splitlines()
    callable_symbols = [item for item in symbols if item.get('kind') in {'function', 'method'}]
    if not callable_symbols:
        return []
    by_simple: dict[str, list[dict[str, object]]] = {}
    by_qualified: dict[str, dict[str, object]] = {}
    class_symbols = [item for item in symbols if item.get('kind') in {'class', 'struct'}]
    descendants = _build_descendant_map(class_symbols)
    for symbol in callable_symbols:
        by_simple.setdefault(str(symbol.get('name') or ''), []).append(symbol)
        by_qualified[str(symbol.get('qualified_name') or '')] = symbol
    edges: list[dict[str, object]] = []
    existing: set[tuple[str, str, str]] = set()
    for symbol in callable_symbols:
        start = max(int(symbol.get('line_start', 1) or 1), 1)
        end = max(int(symbol.get('line_end', start) or start), start)
        body = '\n'.join(lines[start - 1:end])
        param_types = _parameter_types(str((symbol.get('signature') or '')))
        for match in _MEMBER_CALL_RE.finditer(body):
            receiver_name, method_name = match.groups()
            if method_name in _SKIP_NAMES:
                continue
            virtual_candidates = _virtual_candidates(module_name, receiver_name, method_name, param_types, class_symbols, descendants, callable_symbols)
            if virtual_candidates:
                for target in virtual_candidates:
                    _append_edge(edges, existing, symbol, target, 'MAY_CALL', 0.55, {'resolution_kind': 'virtual_dispatch_candidate', 'display_name': method_name, 'receiver_name': receiver_name})
                continue
            generic_candidates = [item for item in callable_symbols if item.get('kind') == 'method' and item.get('name') == method_name]
            for target in generic_candidates:
                _append_edge(edges, existing, symbol, target, 'MAY_CALL', 0.35, {'resolution_kind': 'member_access_candidate', 'display_name': method_name, 'receiver_name': receiver_name})
        for match in _CALL_RE.finditer(body):
            call_name = match.group(1)
            if call_name in _SKIP_NAMES or call_name == symbol.get('name'):
                continue
            if match.start() > 0 and body[match.start() - 1] in '.>':
                continue
            candidates = _resolve_candidates(module_name, call_name, symbol, by_simple, by_qualified)
            if not candidates:
                continue
            rel_type = 'CALLS' if len(candidates) == 1 else 'MAY_CALL'
            confidence = 0.8 if rel_type == 'CALLS' else 0.45
            for target in candidates:
                _append_edge(edges, existing, symbol, target, rel_type, confidence, {'resolution_kind': 'fallback_name_scan', 'display_name': call_name})
    return edges


def _append_edge(edges, existing, source_symbol, target_symbol, rel_type, confidence, props):
    source_id = source_symbol['symbol_id']
    target_id = target_symbol['symbol_id']
    key = (source_id, target_id, rel_type)
    if key in existing or target_id == source_id:
        return
    existing.add(key)
    edges.append({'type': rel_type, 'source': source_id, 'target': target_id, 'properties': {'confidence': confidence, **props}})


def _resolve_candidates(module_name: str, call_name: str, symbol: dict[str, object], by_simple: dict[str, list[dict[str, object]]], by_qualified: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    if '::' in call_name:
        qualified = f"{module_name}.{call_name.replace('::', '.')}"
        target = by_qualified.get(qualified)
        return [target] if target else []
    same_module = [item for item in by_simple.get(call_name, []) if item.get('module_name') == symbol.get('module_name')]
    if len(same_module) == 1:
        return same_module
    if symbol.get('qualpath'):
        scope_parts = str(symbol['qualpath']).split('.')[:-1]
        for idx in range(len(scope_parts), -1, -1):
            prefix = '.'.join(scope_parts[:idx])
            qualified = f"{module_name}.{prefix + '.' if prefix else ''}{call_name}"
            target = by_qualified.get(qualified)
            if target:
                return [target]
    return same_module


def _parameter_types(signature: str) -> dict[str, str]:
    if '(' not in signature or ')' not in signature:
        return {}
    params_text = signature.split('(', 1)[1].rsplit(')', 1)[0].strip()
    if not params_text or params_text == 'void':
        return {}
    result: dict[str, str] = {}
    for raw in params_text.split(','):
        token = raw.strip()
        match = _PARAM_RE.search(token)
        if not match:
            continue
        type_name, var_name = match.groups()
        result[var_name] = type_name.split('::')[-1]
    return result


def _build_descendant_map(class_symbols: list[dict[str, object]]) -> dict[str, set[str]]:
    by_qn = {str(item.get('qualified_name')): item for item in class_symbols if item.get('qualified_name')}
    children: dict[str, set[str]] = defaultdict(set)
    for item in class_symbols:
        qn = str(item.get('qualified_name') or '')
        for base in ((item.get('metadata') or {}).get('bases') or []):
            bare = str(base).split('::')[-1]
            for candidate_qn in by_qn:
                if candidate_qn.endswith('.' + bare):
                    children[candidate_qn].add(qn)
    descendants: dict[str, set[str]] = defaultdict(set)
    for qn in by_qn:
        queue = deque(children.get(qn, set()))
        seen = set()
        while queue:
            child = queue.popleft()
            if child in seen:
                continue
            seen.add(child)
            descendants[qn].add(child)
            queue.extend(children.get(child, set()))
    return descendants


def _virtual_candidates(module_name: str, receiver_name: str, method_name: str, param_types: dict[str, str], class_symbols: list[dict[str, object]], descendants: dict[str, set[str]], callable_symbols: list[dict[str, object]]) -> list[dict[str, object]]:
    receiver_type = param_types.get(receiver_name)
    if not receiver_type:
        return []
    base_classes = [item for item in class_symbols if str(item.get('qualified_name') or '').endswith('.' + receiver_type)]
    if not base_classes:
        return []
    qn_to_method = {(str(item.get('qualified_name') or '')): item for item in callable_symbols if item.get('kind') == 'method'}
    candidates: list[dict[str, object]] = []
    seen = set()
    for base in base_classes:
        base_qn = str(base.get('qualified_name') or '')
        owner_qns = [base_qn, *sorted(descendants.get(base_qn, set()))]
        for owner_qn in owner_qns:
            method_qn = f'{owner_qn}.{method_name}'
            method = qn_to_method.get(method_qn)
            if method and method['symbol_id'] not in seen:
                seen.add(method['symbol_id'])
                candidates.append(method)
    return candidates
