from __future__ import annotations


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


def test_api_repo_coverage_not_indexed(client, basic_repo_path):
    repo = client.post('/repos', json={'name': 'api_state_none', 'root_path': basic_repo_path}).json()

    repo_meta = client.get(f"/repos/{repo['id']}")
    coverage = client.get(f"/repos/{repo['id']}/coverage")

    assert repo_meta.status_code == 200
    assert repo_meta.json()['readiness_level'] == 'not_indexed'
    assert repo_meta.json()['query_ready'] is False
    assert coverage.status_code == 200
    assert coverage.json()['latest_queryable_run'] is None


def test_api_repo_coverage_scoped_and_architecture_endpoints(client, basic_repo_path, app):
    repo = client.post('/repos', json={'name': 'api_state_scoped', 'root_path': basic_repo_path}).json()
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_scoped', 'succeeded', full_repo_scope=False, requested_scope_complete=True, coverage_kind='scoped_complete')

    coverage = client.get(f"/repos/{repo['id']}/coverage")
    overview_get = client.get(f"/repos/{repo['id']}/architecture/overview?max_items=5")

    assert coverage.status_code == 200
    assert coverage.json()['coverage_scope']['coverage_kind'] == 'scoped_complete'
    assert coverage.json()['coverage_scope']['requested_scope_complete'] is True
    assert overview_get.status_code == 200
    assert 'entrypoints' in overview_get.json()


def test_api_task_cancel_queued_and_running(client, basic_repo_path, app):
    repo = client.post('/repos', json={'name': 'api_cancel', 'root_path': basic_repo_path}).json()
    metadata = app.state.services['repo'].metadata

    create_run(metadata, repo['id'], 'run_queued', 'queued', full_repo_scope=False, requested_scope_complete=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_queued', state='queued', stage='queued', stage_message='queued', total_files=1, processed_files=0, failed_files=0, skipped_files=0, partial_ready=False)
    queued_cancel = client.post(f"/repos/{repo['id']}/index/tasks/run_queued/cancel")
    assert queued_cancel.status_code == 200
    assert queued_cancel.json()['status'] == 'cancelled'

    create_run(metadata, repo['id'], 'run_running', 'running', full_repo_scope=False, requested_scope_complete=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_running', state='running', stage='file_processing', stage_message='writing graph vector metadata', total_files=1, processed_files=0, failed_files=0, skipped_files=0, partial_ready=False)
    running_cancel = client.post(f"/repos/{repo['id']}/index/tasks/run_running/cancel")
    assert running_cancel.status_code == 200
    assert running_cancel.json()['status'] == 'cancelling'
