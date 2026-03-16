from __future__ import annotations

import pytest

from api.errors import DomainError


def create_run(metadata, repo_id: str, run_id: str, status: str):
    metadata.create_index_run({'id': run_id, 'repo_id': repo_id, 'mode': 'incremental', 'status': status, 'stats_json': {'files_processed': 0, 'files_failed': 0, 'files_skipped': 0}})
    metadata.save_index_scope(repo_id, run_id, {}, {'profile': 'full_repo', 'included_file_count': 1}, {}, requested_scope_complete=status == 'succeeded', full_repo_scope=True, coverage_kind='full_repo_complete' if status == 'succeeded' else 'partial_in_progress')


def test_indexing_service_get_task_missing_run(app, basic_repo_path):
    repo = app.state.services['repo'].register('task_missing', basic_repo_path)

    with pytest.raises(DomainError) as exc:
        app.state.services['indexing'].get_task(repo['id'], 'missing')
    assert exc.value.code == 'RUN_NOT_FOUND'


def test_indexing_service_get_progress_missing_run(app, basic_repo_path):
    repo = app.state.services['repo'].register('progress_missing', basic_repo_path)

    with pytest.raises(DomainError) as exc:
        app.state.services['indexing'].get_progress(repo['id'], 'missing')
    assert exc.value.code == 'RUN_NOT_FOUND'


def test_indexing_service_cancel_finished_run_not_allowed(app, basic_repo_path):
    repo = app.state.services['repo'].register('cancel_done', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_done', 'succeeded')

    with pytest.raises(DomainError) as exc:
        app.state.services['indexing'].cancel(repo['id'], 'run_done')
    assert exc.value.code == 'CANCEL_NOT_ALLOWED'


def test_indexing_service_create_task_rejects_empty_scope(app, basic_repo_path):
    repo = app.state.services['repo'].register('empty_scope', basic_repo_path)

    with pytest.raises(DomainError) as exc:
        app.state.services['indexing'].create_task(repo['id'], scope_request={'files': ['does/not/exist.py']})
    assert exc.value.code == 'INVALID_REQUEST'


def test_indexing_service_start_rejects_validation_failed_repo(app, tmp_path):
    empty = tmp_path / 'empty_repo'
    empty.mkdir(parents=True)
    repo = app.state.services['repo'].register('invalid_repo', empty.as_posix())

    with pytest.raises(DomainError) as exc:
        app.state.services['indexing'].start(repo['id'])
    assert exc.value.code == 'VALIDATION_FAILED'
