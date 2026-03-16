from __future__ import annotations

import pytest

from api.errors import DomainError
from indexing.concurrency import IndexLockError



def test_indexing_service_delegates_to_pipeline(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    service = app.state.services['indexing']
    called = {}

    monkeypatch.setattr(service.concurrency, 'ensure_repo_idle', lambda repo_id: called.setdefault('repo_id', repo_id))
    monkeypatch.setattr(service.pipeline, 'run', lambda repo_obj, mode='incremental', **kwargs: {'repo_id': repo_obj['id'], 'mode': mode, 'kwargs': kwargs})

    result = service.start(repo['id'], mode='full')
    assert called['repo_id'] == repo['id']
    assert result['repo_id'] == repo['id']
    assert result['mode'] == 'full'
    assert 'requested_files' in result['kwargs']



def test_indexing_service_translates_lock_error(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    service = app.state.services['indexing']
    monkeypatch.setattr(service.concurrency, 'ensure_repo_idle', lambda repo_id: (_ for _ in ()).throw(IndexLockError('run-lock')))
    with pytest.raises(DomainError) as exc:
        service.start(repo['id'])
    assert exc.value.code == 'INDEX_IN_PROGRESS'
    assert exc.value.details['run_id'] == 'run-lock'



def test_indexing_service_cancel_transitions_running_run(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    run = metadata.create_index_run({'id': 'run_cancel', 'repo_id': repo['id'], 'mode': 'incremental', 'status': 'running'})
    result = app.state.services['indexing'].cancel(repo['id'], run['id'])
    assert result['status'] == 'cancelling'
    assert result['cancel_requested_at'] is not None
