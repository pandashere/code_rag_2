from __future__ import annotations

from embedding.circuit_breaker import CircuitBreaker
from tests.support_virtual_embedding_api import VirtualEmbeddingAPI


def test_indexing_pipeline_uses_embedder_vectors(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('basic_embed', basic_repo_path)
    pipeline = app.state.services['indexing'].pipeline

    def fake_embed_many(texts):
        return [[0.25, 0.75] for _ in texts]

    monkeypatch.setattr(pipeline.embedder, 'embed_many_safe', fake_embed_many)
    monkeypatch.setattr(pipeline.embedder, 'zero_vector', lambda: [0.0, 0.0])
    pipeline.embedder.dimension = 2

    app.state.services['indexing'].start(repo['id'])
    points = app.state.services['query'].search_engine.vector_store._load(repo['id'])['points']
    assert points
    assert all(point['vector'] == [0.25, 0.75] for point in points.values())
    assert all(point['payload']['embedding_provider'] == pipeline.embedder.provider for point in points.values())


def test_indexing_and_search_use_virtual_openai_embedding_api(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic_embed_openai', basic_repo_path)
    embedder = app.state.services['indexing'].pipeline.embedder
    embedder.provider = 'openai'
    embedder.api_key = 'test-key'
    embedder.model = 'text-embedding-3-small'
    embedder.dimension = 4
    embedder.batch_size = 2
    embedder.breaker = CircuitBreaker(3, 30)

    with VirtualEmbeddingAPI() as api:
        embedder.base_url = api.base_url

        run = app.state.services['indexing'].start(repo['id'])
        points = app.state.services['query'].search_engine.vector_store._load(repo['id'])['points']
        search = app.state.services['query'].search(repo['id'], 'greet name', 5)

    assert run['status'] == 'succeeded'
    assert points
    assert all(len(point['vector']) == 4 for point in points.values())
    assert all(point['payload']['embedding_provider'] == 'openai' for point in points.values())
    assert search['search_mode'] == 'hybrid'
    assert search['items']
    assert len(api.requests) >= 2
    assert all(request.path == '/v1/embeddings' for request in api.requests)
    assert api.requests[-1].payload['input'] == ['greet name']
