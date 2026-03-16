from __future__ import annotations

import time


def test_scope_preview_excludes_nested_pycache_and_returns_examples(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic_scope', basic_repo_path)

    preview = app.state.services['indexing'].preview(repo['id'])

    assert preview['included_file_count'] == 3
    assert all('__pycache__' not in item for item in preview['files_preview'])
    assert any(item['rule'] == 'cache_dirs' for item in preview['excluded_summary'])
    cache_rule = next(item for item in preview['excluded_summary'] if item['rule'] == 'cache_dirs')
    assert cache_rule['examples']


def test_scoped_bootstrap_marks_repo_scoped_ready_and_allows_queries(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic_partial', basic_repo_path)

    run = app.state.services['indexing'].start(repo['id'], scope_request={'files': ['pkg/core.py']})
    repo_meta = app.state.services['repo'].get(repo['id'])
    coverage = app.state.services['repo'].coverage(repo['id'])
    definition = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.greet')
    missing = app.state.services['query'].definition(repo['id'], qualified_name='pkg.consumer.run')

    assert run['status'] == 'succeeded'
    assert repo_meta['readiness_level'] == 'scoped_ready'
    assert repo_meta['ready'] is True
    assert repo_meta['scope_ready'] is True
    assert repo_meta['full_repo_ready'] is False
    assert coverage['coverage_scope']['requested_scope_complete'] is True
    assert coverage['coverage_scope']['full_repo_scope'] is False
    assert coverage['coverage_scope']['coverage_kind'] == 'scoped_complete'
    assert definition['partial'] is True
    assert definition['items'][0]['qualified_name'] == 'pkg.core.greet'
    assert any(item['code'] == 'SCOPED_INDEX_ONLY' for item in definition['warnings'])
    assert missing['items'] == []
    assert any(item['code'] == 'RESULT_MAY_BE_OUT_OF_SCOPE' for item in missing['warnings'])



def test_async_index_task_exposes_progress_and_scope_fields(client, basic_repo_path):
    repo_resp = client.post('/repos', json={'name': 'basic_async', 'root_path': basic_repo_path})
    repo_id = repo_resp.json()['id']

    preview = client.post(f'/repos/{repo_id}/index/preview', json={'files': ['pkg/core.py']})
    assert preview.status_code == 200
    assert preview.json()['included_file_count'] == 1
    assert preview.json()['effective_include_globs']

    task = client.post(f'/repos/{repo_id}/index/tasks', json={'files': ['pkg/core.py'], 'mode': 'incremental'})
    assert task.status_code == 200
    run_id = task.json()['id']

    final = None
    for _ in range(60):
        current = client.get(f'/repos/{repo_id}/index/tasks/{run_id}')
        assert current.status_code == 200
        payload = current.json()
        assert payload['progress']['total_files'] == 1
        if payload['status'] in {'succeeded', 'partial', 'failed', 'cancelled'}:
            final = payload
            break
        time.sleep(0.05)

    assert final is not None
    assert final['status'] == 'succeeded'
    assert final['scope']['requested_scope_complete'] is True
    assert final['scope']['full_repo_scope'] is False
    assert final['scope']['coverage_kind'] == 'scoped_complete'
    assert final['progress']['processed_files'] == 1
    assert final['progress']['stage_message']


def test_architecture_overview_returns_role_buckets(client, basic_repo_path):
    repo = client.post('/repos', json={'name': 'basic_arch', 'root_path': basic_repo_path}).json()
    repo_id = repo['id']
    assert client.post(f'/repos/{repo_id}/index', json={'mode': 'incremental'}).status_code == 200

    overview = client.post(f'/repos/{repo_id}/architecture/overview', json={'max_items': 5})

    assert overview.status_code == 200
    payload = overview.json()
    assert 'entrypoints' in payload
    assert 'services' in payload
    assert 'hot_symbols' in payload
