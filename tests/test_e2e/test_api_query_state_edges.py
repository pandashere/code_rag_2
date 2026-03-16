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
            'included_file_count': 1,
            'effective_include_globs': ['pkg/**'],
            'effective_exclude_globs': ['tests/**'],
            'requested_files': ['pkg/core.py'],
        },
        {'enabled': True, 'added_files': 0, 'reasons': []},
        requested_scope_complete=requested_scope_complete,
        full_repo_scope=full_repo_scope,
        coverage_kind=coverage_kind,
    )


def test_api_query_rejects_not_indexed_repo(client, basic_repo_path):
    repo = client.post('/repos', json={'name': 'q_none', 'root_path': basic_repo_path}).json()

    response = client.post(f"/repos/{repo['id']}/search", json={'query': 'greet', 'max_results': 5})

    assert response.status_code == 409
    assert response.json()['error']['code'] == 'REPO_NOT_READY'


def test_api_query_rejects_indexing_repo_before_partial_ready(client, basic_repo_path, app):
    repo = client.post('/repos', json={'name': 'q_indexing', 'root_path': basic_repo_path}).json()
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_indexing', 'running', full_repo_scope=False, requested_scope_complete=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_indexing', state='running', stage='file_processing', stage_message='writing graph vector metadata', total_files=1, processed_files=0, failed_files=0, skipped_files=0, partial_ready=False)

    response = client.post(f"/repos/{repo['id']}/search", json={'query': 'greet', 'max_results': 5})

    assert response.status_code == 409
    payload = response.json()
    assert payload['error']['code'] == 'REPO_NOT_READY'
    assert payload['error']['details']['readiness_level'] == 'indexing'


def test_api_query_allows_partial_ready_active_run(client, basic_repo_path, app):
    repo = client.post('/repos', json={'name': 'q_partial', 'root_path': basic_repo_path}).json()
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_partial', 'running', full_repo_scope=False, requested_scope_complete=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_partial', state='running', stage='file_processing', stage_message='writing graph vector metadata', total_files=1, processed_files=1, failed_files=0, skipped_files=0, partial_ready=True)

    response = client.post(f"/repos/{repo['id']}/search", json={'query': 'greet', 'max_results': 5})

    assert response.status_code == 200
    payload = response.json()
    assert payload['partial'] is True
    assert payload['readiness_level'] == 'partial_ready'
    assert any(item['code'] == 'PARTIAL_INDEX_IN_PROGRESS' for item in payload['warnings'])


def test_api_query_rejects_deleting_repo(client, basic_repo_path, app):
    repo = client.post('/repos', json={'name': 'q_deleting', 'root_path': basic_repo_path}).json()
    app.state.services['repo'].repositories.update(repo['id'], lifecycle_status='deleting')

    response = client.post(f"/repos/{repo['id']}/graph/definition", json={'qualified_name': 'pkg.core.greet'})

    assert response.status_code == 409
    assert response.json()['error']['code'] == 'REPO_DELETING'


def test_api_query_rejects_expired_repo(client, basic_repo_path, app):
    repo = client.post('/repos', json={'name': 'q_expired', 'root_path': basic_repo_path}).json()
    metadata = app.state.services['repo'].metadata
    metadata.update_repository(repo['id'], is_ephemeral=1, expires_at=(datetime.now(UTC) - timedelta(minutes=5)).isoformat())

    coverage = client.get(f"/repos/{repo['id']}/coverage")
    response = client.post(f"/repos/{repo['id']}/search", json={'query': 'greet', 'max_results': 5})

    assert coverage.status_code == 200
    assert coverage.json()['readiness_level'] == 'expired'
    assert response.status_code == 409
    assert response.json()['error']['code'] == 'FORK_EXPIRED'
