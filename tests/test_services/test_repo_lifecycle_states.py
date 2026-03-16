from __future__ import annotations


def test_delete_not_indexed_repo_then_reregister(app, basic_repo_path):
    repo = app.state.services['repo'].register('delete_plain', basic_repo_path)
    app.state.services['repo'].delete(repo['id'])

    repos = app.state.services['repo'].list(offset=0, limit=100)['items']
    assert all(item['id'] != repo['id'] for item in repos)

    repo2 = app.state.services['repo'].register('delete_plain_again', basic_repo_path)
    meta = app.state.services['repo'].get(repo2['id'])
    assert meta['readiness_level'] == 'not_indexed'


def test_delete_scoped_ready_repo_removes_query_access(app, basic_repo_path):
    repo = app.state.services['repo'].register('delete_scoped', basic_repo_path)
    app.state.services['indexing'].start(repo['id'], scope_request={'files': ['pkg/core.py']})
    assert app.state.services['repo'].get(repo['id'])['query_ready'] is True

    app.state.services['repo'].delete(repo['id'])
    repos = app.state.services['repo'].list(offset=0, limit=100)['items']

    assert all(item['id'] != repo['id'] for item in repos)


def test_delete_full_ready_repo_allows_reregister_and_reindex(app, basic_repo_path):
    repo = app.state.services['repo'].register('delete_full', basic_repo_path)
    app.state.services['indexing'].start(repo['id'], mode='full')
    app.state.services['repo'].delete(repo['id'])

    repo2 = app.state.services['repo'].register('delete_full_again', basic_repo_path)
    rerun = app.state.services['indexing'].start(repo2['id'], mode='full')
    meta = app.state.services['repo'].get(repo2['id'])

    assert rerun['status'] == 'succeeded'
    assert meta['readiness_level'] == 'full_ready'



def test_delete_repo_while_active_run_then_reregister(app, basic_repo_path):
    repo = app.state.services['repo'].register('delete_running', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    metadata.create_index_run({'id': 'run_running_delete', 'repo_id': repo['id'], 'mode': 'incremental', 'status': 'running'})
    metadata.save_index_scope(repo['id'], 'run_running_delete', {}, {'profile': 'core_source', 'included_file_count': 1}, {}, requested_scope_complete=False, full_repo_scope=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_running_delete', state='running', stage='file_processing', stage_message='writing graph vector metadata', total_files=1, processed_files=0, failed_files=0, skipped_files=0, partial_ready=False)

    app.state.services['repo'].delete(repo['id'])
    repo2 = app.state.services['repo'].register('delete_running_again', basic_repo_path)

    assert repo2['id'] != repo['id']
    assert app.state.services['repo'].get(repo2['id'])['readiness_level'] == 'not_indexed'
