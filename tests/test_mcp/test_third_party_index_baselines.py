from __future__ import annotations

from pathlib import Path

from third_party_index_baselines import BaselineConfig, SemanticIndexBaseline, TextIndexBaseline


def build_repo(root: Path) -> str:
    (root / 'api').mkdir(parents=True, exist_ok=True)
    (root / 'services').mkdir(parents=True, exist_ok=True)
    (root / 'storage').mkdir(parents=True, exist_ok=True)
    (root / 'tests').mkdir(parents=True, exist_ok=True)
    (root / 'api' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'services' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'storage' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'api' / 'main.py').write_text('from services.user_service import UserService\n\ndef create_app():\n    return UserService()\n', encoding='utf-8')
    (root / 'services' / 'user_service.py').write_text('from storage.user_store import UserStore\n\nclass UserService:\n    def __init__(self):\n        self.store = UserStore()\n\n    def get_user(self, user_id: str):\n        return self.store.get_user(user_id)\n', encoding='utf-8')
    (root / 'storage' / 'user_store.py').write_text('class UserStore:\n    def get_user(self, user_id: str):\n        return {"id": user_id}\n', encoding='utf-8')
    (root / 'tests' / 'test_user.py').write_text('def test_user():\n    assert True\n', encoding='utf-8')
    return root.as_posix()


def test_text_index_baseline_indexes_core_source(tmp_path, monkeypatch):
    repo_root = build_repo(tmp_path / 'text_repo')
    monkeypatch.chdir(repo_root)
    baseline = TextIndexBaseline(BaselineConfig(repo_root=repo_root, state_dir=(tmp_path / 'text_state').as_posix(), profile='core_source'))

    info = baseline.ensure_index()
    result = baseline.search('UserStore get_user', 5)

    assert info['chunk_count'] > 0
    assert info['file_count'] == 3
    assert result['items']
    assert any('storage/user_store.py' in item['file_path'] for item in result['items'])


def test_semantic_index_baseline_indexes_core_source(tmp_path, monkeypatch):
    repo_root = build_repo(tmp_path / 'sem_repo')
    monkeypatch.chdir(repo_root)
    baseline = SemanticIndexBaseline(BaselineConfig(repo_root=repo_root, state_dir=(tmp_path / 'sem_state').as_posix(), profile='core_source'))

    info = baseline.ensure_index()
    result = baseline.search('service fetches user from store', 5)

    assert info['chunk_count'] > 0
    assert info['file_count'] == 3
    assert result['items']
    assert any('services/user_service.py' in item['file_path'] or 'storage/user_store.py' in item['file_path'] for item in result['items'])
