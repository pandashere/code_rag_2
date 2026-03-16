from __future__ import annotations

from config import AppConfig
from storage.vector_store import LocalVectorStore



def test_vector_store_search_clone_and_delete(tmp_path):
    config = AppConfig()
    config.metadata_db.url = f"sqlite:///{tmp_path / 'metadata.db'}"
    store = LocalVectorStore(config)
    store.create_or_replace_collection('repo1')
    store.upsert_points(
        'repo1',
        [
            {
                'id': 'p1',
                'vector': [1.0, 0.0],
                'lexical_tokens': ['hello', 'world'],
                'payload': {'repo_id': 'repo1', 'file_path': 'a.py', 'content': 'hello world', 'qualified_name': 'a.fn'},
            },
            {
                'id': 'p2',
                'vector': [0.0, 1.0],
                'lexical_tokens': ['other', 'symbol'],
                'payload': {'repo_id': 'repo1', 'file_path': 'b.py', 'content': 'other text', 'qualified_name': 'b.fn'},
            },
        ],
    )
    results = store.search('repo1', [1.0, 0.0], 'hello', top_k=5, search_mode='hybrid')
    assert results[0]['chunk_id'] == 'p1'
    store.clone_repo('repo1', 'repo2')
    assert store.repo_counts('repo2')['point_count'] == 2
    assert all(item['payload']['repo_id'] == 'repo2' for item in store._load('repo2')['points'].values())
    store.delete_file_points('repo1', 'a.py')
    assert store.repo_counts('repo1')['point_count'] == 1
