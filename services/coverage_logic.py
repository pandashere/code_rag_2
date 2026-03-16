from __future__ import annotations

from typing import Any

from storage.metadata_db import MetadataDB


QUERY_READY_LEVELS = {'partial_ready', 'scoped_ready', 'full_ready'}
SCOPE_READY_LEVELS = {'scoped_ready', 'full_ready'}


def collect_run_state(metadata: MetadataDB, repo_id: str) -> dict[str, Any]:
    full_run = metadata.latest_full_succeeded_run(repo_id)
    scoped_run = metadata.latest_scoped_succeeded_run(repo_id)
    partial_run = metadata.latest_partial_run(repo_id)
    active_run = metadata.get_active_run(repo_id)
    active_progress = metadata.get_index_progress(repo_id, active_run['id']) if active_run else None
    latest_queryable = full_run or scoped_run or partial_run
    return {
        'full_run': full_run,
        'scoped_run': scoped_run,
        'partial_run': partial_run,
        'active_run': active_run,
        'active_progress': active_progress,
        'latest_queryable_run': latest_queryable,
    }


def compute_readiness_level(repo: dict[str, Any], run_state: dict[str, Any], now: str) -> str:
    if repo.get('is_ephemeral') and repo.get('expires_at') and repo['expires_at'] <= now:
        return 'expired'
    if run_state['full_run']:
        return 'full_ready'
    if run_state['scoped_run']:
        return 'scoped_ready'
    if run_state['active_progress'] and run_state['active_progress'].get('partial_ready'):
        return 'partial_ready'
    if run_state['partial_run']:
        return 'partial_ready'
    if run_state['active_run']:
        return 'indexing'
    return 'not_indexed'


def build_coverage_scope(scope: dict[str, Any] | None, progress: dict[str, Any] | None, readiness_level: str, run_id: str | None = None) -> dict[str, Any]:
    scope = scope or {}
    progress = progress or {}
    resolved_scope = scope.get('resolved_scope', {})
    requested_scope_complete = bool(scope.get('requested_scope_complete', scope.get('scope_complete', False)))
    full_repo_scope = bool(scope.get('full_repo_scope', False))
    coverage_kind = scope.get('coverage_kind') or (
        'full_repo_complete' if readiness_level == 'full_ready'
        else 'scoped_complete' if readiness_level == 'scoped_ready'
        else 'partial_in_progress'
    )
    return {
        'run_id': run_id or scope.get('run_id') or progress.get('run_id'),
        'indexed_files': progress.get('processed_files', 0),
        'requested_files': resolved_scope.get('included_file_count', progress.get('total_files', 0)),
        'requested_scope_complete': requested_scope_complete,
        'full_repo_scope': full_repo_scope,
        'coverage_kind': coverage_kind,
        'profile': resolved_scope.get('profile'),
        'effective_include_globs': resolved_scope.get('effective_include_globs', []),
        'effective_exclude_globs': resolved_scope.get('effective_exclude_globs', []),
    }


def build_base_warnings(readiness_level: str, coverage_scope: dict[str, Any]) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    if readiness_level == 'partial_ready':
        warnings.append(
            {
                'code': 'PARTIAL_INDEX_IN_PROGRESS',
                'message': 'results are based on partially indexed artifacts',
                'details': {
                    'coverage_kind': coverage_scope['coverage_kind'],
                    'profile': coverage_scope.get('profile'),
                },
            }
        )
    elif readiness_level == 'scoped_ready':
        warnings.append(
            {
                'code': 'SCOPED_INDEX_ONLY',
                'message': 'results are limited to the indexed scope rather than the full repository',
                'details': {
                    'coverage_kind': coverage_scope['coverage_kind'],
                    'profile': coverage_scope.get('profile'),
                    'effective_exclude_globs': coverage_scope.get('effective_exclude_globs', [])[:10],
                },
            }
        )
    return warnings


def build_empty_result_warning(readiness_level: str, coverage_scope: dict[str, Any]) -> dict[str, Any] | None:
    if readiness_level not in {'partial_ready', 'scoped_ready'}:
        return None
    return {
        'code': 'RESULT_MAY_BE_OUT_OF_SCOPE',
        'message': 'requested symbol or relation may be outside the currently indexed scope',
        'details': {
            'coverage_kind': coverage_scope['coverage_kind'],
            'profile': coverage_scope.get('profile'),
            'effective_exclude_globs': coverage_scope.get('effective_exclude_globs', [])[:10],
        },
    }


def compute_flags(readiness_level: str) -> dict[str, bool]:
    return {
        'query_ready': readiness_level in QUERY_READY_LEVELS,
        'scope_ready': readiness_level in SCOPE_READY_LEVELS,
        'full_repo_ready': readiness_level == 'full_ready',
        'partial_ready': readiness_level == 'partial_ready',
        'ready': readiness_level in QUERY_READY_LEVELS,
        'expired': readiness_level == 'expired',
    }


def blocking_reason(readiness_level: str) -> str | None:
    if readiness_level == 'scoped_ready':
        return 'scoped_only'
    if readiness_level == 'partial_ready':
        return 'partial_in_progress'
    if readiness_level == 'indexing':
        return 'no_queryable_run'
    if readiness_level == 'expired':
        return 'repo_expired'
    return None


def next_actions(readiness_level: str, coverage_scope: dict[str, Any]) -> list[dict[str, Any]]:
    if readiness_level == 'scoped_ready':
        return [{'action': 'run_full_repo_index', 'reason': 'current queryable artifacts only cover the configured scope'}]
    if readiness_level == 'partial_ready':
        return [{'action': 'wait_for_active_run', 'reason': 'the active indexing run has not completed yet'}]
    if readiness_level == 'indexing':
        return [{'action': 'wait_for_active_run', 'reason': 'indexing is still in progress'}]
    if readiness_level == 'full_ready':
        return [{'action': 'query_current_scope', 'reason': 'the repository has full query coverage'}]
    if not coverage_scope.get('full_repo_scope', False):
        return [{'action': 'expand_scope', 'reason': 'target may be outside the indexed scope'}]
    return []
