from __future__ import annotations

from config import AppConfig
from query.search import SearchEngine
from storage.vector_store import LocalVectorStore


class FailingEmbedder:
    def embed(self, text: str):
        raise RuntimeError('boom')



def test_search_engine_degrades_to_sparse_only_and_text_filter(tmp_path):
    config = AppConfig()
    config.metadata_db.url = f"sqlite:///{tmp_path / 'metadata.db'}"
    store = LocalVectorStore(config)
    store.create_or_replace_collection('repo')
    store.upsert_points(
        'repo',
        [
            {
                'id': 'p1',
                'vector': [1.0, 0.0],
                'lexical_tokens': ['alpha'],
                'payload': {'repo_id': 'repo', 'file_path': 'a.py', 'content': 'contains alpha', 'qualified_name': 'a.alpha'},
            },
            {
                'id': 'p2',
                'vector': [0.0, 1.0],
                'lexical_tokens': ['beta'],
                'payload': {'repo_id': 'repo', 'file_path': 'b.py', 'content': 'needle-in-content-only', 'qualified_name': 'b.beta'},
            },
        ],
    )
    engine = SearchEngine(store, FailingEmbedder())
    sparse = engine.search('repo', 'alpha', top_k=5)
    assert sparse['search_mode'] == 'sparse_only'
    assert sparse['degraded'] is True
    assert sparse['items'][0]['chunk_id'] == 'p1'
    filtered = engine.search('repo', 'needle-in-content-only', top_k=5)
    assert filtered['search_mode'] == 'text_filter'
    assert filtered['items'][0]['chunk_id'] == 'p2'
