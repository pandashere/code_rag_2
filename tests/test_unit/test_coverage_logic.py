from __future__ import annotations

from services.coverage_logic import build_base_warnings, build_coverage_scope, build_empty_result_warning, blocking_reason, compute_flags


def test_coverage_logic_builds_scoped_scope():
    scope = {
        'run_id': 'run1',
        'requested_scope_complete': True,
        'full_repo_scope': False,
        'coverage_kind': 'scoped_complete',
        'resolved_scope': {
            'included_file_count': 3,
            'profile': 'core_source',
            'effective_include_globs': ['api/**'],
            'effective_exclude_globs': ['tests/**'],
        },
    }
    progress = {'processed_files': 3, 'total_files': 3}

    coverage = build_coverage_scope(scope, progress, 'scoped_ready')

    assert coverage['requested_scope_complete'] is True
    assert coverage['full_repo_scope'] is False
    assert coverage['coverage_kind'] == 'scoped_complete'
    assert coverage['profile'] == 'core_source'


def test_coverage_logic_generates_warnings_and_flags():
    scope = {'coverage_kind': 'scoped_complete', 'profile': 'core_source', 'effective_exclude_globs': ['tests/**']}
    warnings = build_base_warnings('scoped_ready', scope)
    empty = build_empty_result_warning('scoped_ready', scope)
    flags = compute_flags('scoped_ready')

    assert any(item['code'] == 'SCOPED_INDEX_ONLY' for item in warnings)
    assert empty is not None and empty['code'] == 'RESULT_MAY_BE_OUT_OF_SCOPE'
    assert flags['ready'] is True
    assert blocking_reason('scoped_ready') == 'scoped_only'
