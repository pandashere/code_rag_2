from __future__ import annotations

from pathlib import Path


def build_repo(root: Path) -> str:
    (root / 'app').mkdir(parents=True, exist_ok=True)
    (root / 'services').mkdir(parents=True, exist_ok=True)
    (root / 'storage').mkdir(parents=True, exist_ok=True)
    (root / 'tests').mkdir(parents=True, exist_ok=True)
    (root / 'app' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'services' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'storage' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'app' / 'main.py').write_text(
        'from services.user_service import UserService\n\n'
        'def main(user_id: str):\n'
        '    service = UserService()\n'
        '    return service.get_user(user_id)\n',
        encoding='utf-8',
    )
    (root / 'services' / 'user_service.py').write_text(
        'from storage.user_store import UserStore\n\n'
        'class UserService:\n'
        '    def __init__(self):\n'
        '        self.store = UserStore()\n\n'
        '    def get_user(self, user_id: str):\n'
        '        return self.store.get_user(user_id)\n',
        encoding='utf-8',
    )
    (root / 'storage' / 'user_store.py').write_text(
        'class UserStore:\n'
        '    def get_user(self, user_id: str):\n'
        '        return {"id": user_id}\n',
        encoding='utf-8',
    )
    (root / 'tests' / 'test_user_service.py').write_text(
        'def test_happy_path():\n'
        '    assert True\n',
        encoding='utf-8',
    )
    return root.as_posix()


def test_scoped_then_full_reindex_promotes_full_ready(app, tmp_path):
    repo_root = build_repo(tmp_path / 'repo_promote')
    repo = app.state.services['repo'].register('promote_repo', repo_root)

    scoped = app.state.services['indexing'].start(repo['id'], scope_request={'profile': 'core_source'})
    scoped_meta = app.state.services['repo'].get(repo['id'])
    full = app.state.services['indexing'].start(repo['id'], mode='full')
    full_meta = app.state.services['repo'].get(repo['id'])

    assert scoped['status'] == 'succeeded'
    assert scoped_meta['readiness_level'] == 'scoped_ready'
    assert full['status'] == 'succeeded'
    assert full_meta['readiness_level'] == 'full_ready'
    assert full_meta['full_repo_ready'] is True


def test_scoped_incremental_keeps_scope_when_out_of_scope_file_changes(app, tmp_path):
    repo_root = build_repo(tmp_path / 'repo_scoped_change')
    repo = app.state.services['repo'].register('scoped_repo', repo_root)
    first = app.state.services['indexing'].start(repo['id'], scope_request={'profile': 'core_source'})

    test_file = Path(repo_root) / 'tests' / 'test_user_service.py'
    test_file.write_text(test_file.read_text(encoding='utf-8') + '\n# changed\n', encoding='utf-8')

    second = app.state.services['indexing'].start(repo['id'], scope_request={'profile': 'core_source'})
    meta = app.state.services['repo'].get(repo['id'])
    coverage = app.state.services['repo'].coverage(repo['id'])

    assert first['status'] == 'succeeded'
    assert second['status'] == 'succeeded'
    assert meta['readiness_level'] == 'scoped_ready'
    assert coverage['coverage_scope']['full_repo_scope'] is False
    assert coverage['coverage_scope']['profile'] == 'core_source'


def test_cancelled_queued_run_does_not_block_new_index(app, basic_repo_path):
    repo = app.state.services['repo'].register('queued_cancel_repo', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    metadata.create_index_run({'id': 'run_queued_cancel', 'repo_id': repo['id'], 'mode': 'incremental', 'status': 'queued'})
    metadata.save_index_scope(repo['id'], 'run_queued_cancel', {}, {'profile': 'full_repo', 'included_file_count': 3}, {}, requested_scope_complete=False, full_repo_scope=True, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_queued_cancel', state='queued', stage='queued', stage_message='queued', total_files=3, processed_files=0, failed_files=0, skipped_files=0, partial_ready=False)

    cancelled = app.state.services['indexing'].cancel(repo['id'], 'run_queued_cancel')
    rerun = app.state.services['indexing'].start(repo['id'])

    assert cancelled['status'] == 'cancelled'
    assert rerun['status'] == 'succeeded'
