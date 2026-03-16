from __future__ import annotations

import os
from typing import Any


def resolve_cpp_atomic_backend(cpp_support: dict[str, Any] | None, backend_preference: str = 'auto') -> str:
    cpp_support = cpp_support or {}
    if not cpp_support.get('detected'):
        return 'graph'
    override = os.getenv('CODE_RAG_CPP_BACKEND', '').lower()
    if override:
        return override
    preference = (backend_preference or 'auto').lower()
    if preference == 'auto':
        clangd_status = ((cpp_support.get('clangd') or {}).get('status') or '')
        compile_db_status = cpp_support.get('compile_db_status')
        if clangd_status == 'clangd_ready' and compile_db_status == 'found':
            return 'clangd_primary'
        return 'graph'
    return preference


def resolve_cpp_derived_graph_status(cpp_support: dict[str, Any] | None, tu_summary: dict[str, Any] | None) -> str:
    cpp_support = cpp_support or {}
    if not cpp_support.get('detected'):
        return 'not_applicable'
    if not tu_summary or not int(tu_summary.get('total_observations') or 0):
        return 'not_built'
    if int(tu_summary.get('clangd_derived_files') or 0) > 0:
        return 'clangd_derived'
    extractor_counts = tu_summary.get('extractor_counts') or {}
    kinds = set(extractor_counts.keys())
    if any(kind.startswith('cpp_') for kind in kinds):
        return 'legacy_graph'
    return 'unknown'


def build_cpp_limitations(cpp_support: dict[str, Any] | None, atomic_backend: str, derived_graph_status: str) -> list[str]:
    cpp_support = cpp_support or {}
    limitations: list[str] = []
    if cpp_support.get('compile_db_status') != 'found':
        limitations.append('compile_db_missing')
    clangd_status = ((cpp_support.get('clangd') or {}).get('status') or '')
    if atomic_backend.startswith('clangd') and clangd_status != 'clangd_ready':
        limitations.append('clangd_unavailable')
    if derived_graph_status == 'legacy_graph':
        limitations.append('derived_graph_legacy')
    elif derived_graph_status == 'not_built':
        limitations.append('derived_graph_missing')
    return limitations


def build_cpp_backend_snapshot(cpp_support: dict[str, Any] | None, tu_summary: dict[str, Any] | None, backend_preference: str = 'auto') -> dict[str, Any]:
    cpp_support = dict(cpp_support or {})
    atomic_backend = resolve_cpp_atomic_backend(cpp_support, backend_preference)
    derived_graph_status = resolve_cpp_derived_graph_status(cpp_support, tu_summary)
    limitations = build_cpp_limitations(cpp_support, atomic_backend, derived_graph_status)
    return {
        **cpp_support,
        'atomic_backend': atomic_backend,
        'legacy_extractor_mode': cpp_support.get('legacy_extractor_mode', 'fallback_only'),
        'experimental_extractors_enabled': bool(cpp_support.get('experimental_extractors_enabled')),
        'derived_graph_status': derived_graph_status,
        'limitations': limitations,
    }



def build_cpp_mainline_summary(cpp_support: dict[str, Any] | None, semantic_counts: dict[str, int] | None = None) -> dict[str, Any] | None:
    cpp_support = cpp_support or {}
    if not cpp_support.get('detected') and not cpp_support.get('semantic_mainline'):
        return None
    return {
        'semantic_mainline': cpp_support.get('semantic_mainline'),
        'mainline_status': cpp_support.get('mainline_status'),
        'atomic_backend': cpp_support.get('atomic_backend'),
        'derived_graph_status': cpp_support.get('derived_graph_status'),
        'legacy_extractor_mode': cpp_support.get('legacy_extractor_mode', 'fallback_only'),
        'experimental_extractors_enabled': bool(cpp_support.get('experimental_extractors_enabled')),
        'limitations': cpp_support.get('limitations', []),
        'semantic_counts': semantic_counts or {},
    }



def build_cpp_health_summary(clangd_probe: dict[str, Any], legacy_extractor_mode: str, experimental_extractors_enabled: bool, enabled: bool = True) -> dict[str, Any]:
    if not enabled:
        return {
            'status': 'disabled',
            'semantic_mainline': None,
            'mainline_status': 'disabled',
            'legacy_extractor_mode': legacy_extractor_mode,
            'experimental_extractors_enabled': bool(experimental_extractors_enabled),
            'clangd': {'status': 'disabled'},
        }
    return {
        'status': 'ok' if clangd_probe.get('status') == 'clangd_ready' else 'degraded',
        'semantic_mainline': 'clangd',
        'mainline_status': 'ready' if clangd_probe.get('status') == 'clangd_ready' else 'degraded',
        'legacy_extractor_mode': legacy_extractor_mode,
        'experimental_extractors_enabled': bool(experimental_extractors_enabled),
        'clangd': clangd_probe,
    }
