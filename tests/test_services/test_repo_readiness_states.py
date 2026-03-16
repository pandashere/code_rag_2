from __future__ import annotations

from datetime import datetime, timedelta, timezone

UTC = timezone.utc


def create_run(metadata, repo_id: str, run_id: str, status: str, *, full_repo_scope: bool, requested_scope_complete: bool, coverage_kind: str):
    metadata.create_index_run({'id': run_id, 'repo_id': repo_id, 'mode': 'incremental', 'status': status, 'stats_json': {'files_processed': 0, 'files_failed': 0, 'files_skipped': 0}})
    metadata.save_index_scope(
        repo_id,
        run_id,
        {'profile': 'core_source' if not full_repo_scope else None},
        {
            'profile': 'core_source' if not full_repo_scope else 'full_repo',
            'included_file_count': 3,
            'effective_include_globs': ['api/**'],
            'effective_exclude_globs': ['tests/**'],
            'requested_files': ['api/main.py'],
        },
        {'enabled': True, 'added_files': 0, 'reasons': []},
        requested_scope_complete=requested_scope_complete,
        full_repo_scope=full_repo_scope,
        coverage_kind=coverage_kind,
    )


def test_repo_readiness_not_indexed(app, basic_repo_path):
    repo = app.state.services['repo'].register('state_none', basic_repo_path)

    meta = app.state.services['repo'].get(repo['id'])
    coverage = app.state.services['repo'].coverage(repo['id'])

    assert meta['readiness_level'] == 'not_indexed'
    assert meta['ready'] is False
    assert meta['query_ready'] is False
    assert coverage['latest_queryable_run'] is None


def test_repo_readiness_indexing(app, basic_repo_path):
    repo = app.state.services['repo'].register('state_indexing', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_indexing', 'running', full_repo_scope=False, requested_scope_complete=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_indexing', state='running', stage='file_processing', stage_message='writing graph vector metadata', total_files=3, processed_files=0, failed_files=0, skipped_files=0, partial_ready=False)

    meta = app.state.services['repo'].get(repo['id'])

    assert meta['readiness_level'] == 'indexing'
    assert meta['query_ready'] is False
    assert meta['ready'] is False


def test_repo_readiness_partial_ready(app, basic_repo_path):
    repo = app.state.services['repo'].register('state_partial', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_partial', 'running', full_repo_scope=False, requested_scope_complete=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_partial', state='running', stage='file_processing', stage_message='writing graph vector metadata', total_files=3, processed_files=1, failed_files=0, skipped_files=0, partial_ready=True)

    meta = app.state.services['repo'].get(repo['id'])
    coverage = app.state.services['repo'].coverage(repo['id'])

    assert meta['readiness_level'] == 'partial_ready'
    assert meta['query_ready'] is True
    assert meta['ready'] is True
    assert coverage['coverage_scope']['coverage_kind'] == 'partial_in_progress'


def test_repo_readiness_scoped_and_full(app, basic_repo_path):
    repo_scoped = app.state.services['repo'].register('state_scoped', basic_repo_path)
    repo_full = app.state.services['repo'].register('state_full', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo_scoped['id'], 'run_scoped', 'succeeded', full_repo_scope=False, requested_scope_complete=True, coverage_kind='scoped_complete')
    create_run(metadata, repo_full['id'], 'run_full', 'succeeded', full_repo_scope=True, requested_scope_complete=True, coverage_kind='full_repo_complete')

    scoped = app.state.services['repo'].get(repo_scoped['id'])
    full = app.state.services['repo'].get(repo_full['id'])

    assert scoped['readiness_level'] == 'scoped_ready'
    assert scoped['scope_ready'] is True
    assert scoped['full_repo_ready'] is False
    assert full['readiness_level'] == 'full_ready'
    assert full['scope_ready'] is True
    assert full['full_repo_ready'] is True


def test_repo_readiness_expired_overrides_runs(app, basic_repo_path):
    repo = app.state.services['repo'].register('state_expired', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_full', 'succeeded', full_repo_scope=True, requested_scope_complete=True, coverage_kind='full_repo_complete')
    metadata.update_repository(repo['id'], is_ephemeral=1, expires_at=(datetime.now(UTC) - timedelta(minutes=5)).isoformat())

    meta = app.state.services['repo'].get(repo['id'])

    assert meta['readiness_level'] == 'expired'
    assert meta['query_ready'] is False
    assert meta['ready'] is False
