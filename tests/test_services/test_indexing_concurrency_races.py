from __future__ import annotations

import threading
import time


def test_concurrent_sync_starts_allow_only_one_active_run(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('race_sync', basic_repo_path)
    service = app.state.services['indexing']
    original_run = service.pipeline.run
    lock = threading.Lock()
    started = threading.Event()
    release = threading.Event()

    def blocking_run(repo_obj, mode='incremental', **kwargs):
        with lock:
            started.set()
        release.wait(timeout=3)
        return original_run(repo_obj, mode=mode, **kwargs)

    monkeypatch.setattr(service.pipeline, 'run', blocking_run)
    results = []

    def worker():
        try:
            results.append(('ok', service.start(repo['id'])))
        except Exception as exc:  # DomainError
            results.append(('err', exc))

    t1 = threading.Thread(target=worker)
    t1.start()
    started.wait(timeout=2)
    t2 = threading.Thread(target=worker)
    t2.start()
    time.sleep(0.2)
    release.set()
    t1.join(timeout=5)
    t2.join(timeout=5)

    oks = [item for kind, item in results if kind == 'ok']
    errs = [item for kind, item in results if kind == 'err']
    assert len(oks) == 1
    assert len(errs) == 1
    assert getattr(errs[0], 'code', None) == 'INDEX_IN_PROGRESS'


def test_concurrent_async_task_creation_returns_lock_error(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('race_async', basic_repo_path)
    service = app.state.services['indexing']
    original_submit = service._executor.submit
    started = threading.Event()
    release = threading.Event()

    def wrapped_submit(fn, *args, **kwargs):
        def wrapped():
            started.set()
            release.wait(timeout=3)
            return fn(*args, **kwargs)
        return original_submit(wrapped)

    monkeypatch.setattr(service._executor, 'submit', wrapped_submit)
    first = service.create_task(repo['id'], scope_request={'files': ['pkg/core.py']})
    started.wait(timeout=2)

    try:
        service.create_task(repo['id'], scope_request={'files': ['pkg/core.py']})
        second_error = None
    except Exception as exc:
        second_error = exc
    finally:
        release.set()

    assert first['status'] in {'queued', 'running', 'succeeded'}
    assert getattr(second_error, 'code', None) == 'INDEX_IN_PROGRESS'


def test_delete_repo_blocks_new_start_while_deleting(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('race_delete', basic_repo_path)
    app.state.services['indexing'].start(repo['id'], scope_request={'files': ['pkg/core.py']})
    original_drop = app.state.services['repo'].graph_store.drop_repo
    release = threading.Event()

    def blocking_drop(repo_id):
        release.wait(timeout=3)
        return original_drop(repo_id)

    monkeypatch.setattr(app.state.services['repo'].graph_store, 'drop_repo', blocking_drop)
    errors = []

    def deleter():
        app.state.services['repo'].delete(repo['id'])

    thread = threading.Thread(target=deleter)
    thread.start()
    time.sleep(0.2)
    try:
        app.state.services['indexing'].start(repo['id'])
    except Exception as exc:
        errors.append(exc)
    release.set()
    thread.join(timeout=5)

    assert errors
    assert getattr(errors[0], 'code', None) == 'REPO_DELETING'
