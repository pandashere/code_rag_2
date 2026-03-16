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


def test_api_task_missing_run_edges(client, basic_repo_path):
    repo = client.post('/repos', json={'name': 'task_missing_edges', 'root_path': basic_repo_path}).json()

    get_task = client.get(f"/repos/{repo['id']}/index/tasks/missing")
    get_progress = client.get(f"/repos/{repo['id']}/index/tasks/missing/progress")

    assert get_task.status_code == 404
    assert get_task.json()['error']['code'] == 'RUN_NOT_FOUND'
    assert get_progress.status_code == 404
    assert get_progress.json()['error']['code'] == 'RUN_NOT_FOUND'


def test_api_task_cancel_not_allowed_for_finished_run(client, basic_repo_path, app):
    repo = client.post('/repos', json={'name': 'task_cancel_done', 'root_path': basic_repo_path}).json()
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_done', 'succeeded', full_repo_scope=True, requested_scope_complete=True, coverage_kind='full_repo_complete')

    response = client.post(f"/repos/{repo['id']}/index/tasks/run_done/cancel")

    assert response.status_code == 409
    assert response.json()['error']['code'] == 'CANCEL_NOT_ALLOWED'


def test_api_create_task_rejects_empty_scope(client, basic_repo_path):
    repo = client.post('/repos', json={'name': 'task_empty_scope', 'root_path': basic_repo_path}).json()

    response = client.post(f"/repos/{repo['id']}/index/tasks", json={'files': ['does/not/exist.py'], 'mode': 'incremental'})

    assert response.status_code == 400
    assert response.json()['error']['code'] == 'INVALID_REQUEST'


def test_api_list_repos_reports_mixed_readiness_levels(client, basic_repo_path, app):
    metadata = app.state.services['repo'].metadata
    repo_none = client.post('/repos', json={'name': 'list_none', 'root_path': basic_repo_path}).json()
    repo_scoped = client.post('/repos', json={'name': 'list_scoped', 'root_path': basic_repo_path}).json()
    repo_full = client.post('/repos', json={'name': 'list_full', 'root_path': basic_repo_path}).json()
    create_run(metadata, repo_scoped['id'], 'run_scoped', 'succeeded', full_repo_scope=False, requested_scope_complete=True, coverage_kind='scoped_complete')
    create_run(metadata, repo_full['id'], 'run_full', 'succeeded', full_repo_scope=True, requested_scope_complete=True, coverage_kind='full_repo_complete')

    response = client.get('/repos?limit=100')
    items = {item['name']: item for item in response.json()['items']}

    assert response.status_code == 200
    assert items['list_none']['readiness_level'] == 'not_indexed'
    assert items['list_scoped']['readiness_level'] == 'scoped_ready'
    assert items['list_full']['readiness_level'] == 'full_ready'
