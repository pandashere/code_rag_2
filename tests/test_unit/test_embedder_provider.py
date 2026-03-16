from __future__ import annotations

import pytest

from config import AppConfig
from embedding.circuit_breaker import CircuitBreaker
from embedding.embedder import Embedder
from tests.support_virtual_embedding_api import VirtualEmbeddingAPI


def make_openai_embedder(base_url: str, *, dimension: int = 3, batch_size: int = 10, failure_threshold: int = 3) -> Embedder:
    config = AppConfig()
    config.embedding.provider = 'openai'
    config.embedding.api_key = 'test-key'
    config.embedding.base_url = base_url
    config.embedding.model = 'text-embedding-3-small'
    config.embedding.dimension = dimension
    config.embedding.batch_size = batch_size
    return Embedder(config, CircuitBreaker(failure_threshold, 30))


def test_openai_embedder_calls_virtual_api():
    with VirtualEmbeddingAPI() as api:
        embedder = make_openai_embedder(api.base_url, dimension=3, batch_size=10)

        vectors = embedder.embed_many(['hello', 'world'])

        assert len(api.requests) == 1
        request = api.requests[0]
        assert request.path == '/v1/embeddings'
        assert request.headers['Authorization'] == 'Bearer test-key'
        assert request.payload['model'] == 'text-embedding-3-small'
        assert request.payload['input'] == ['hello', 'world']
        assert request.payload['dimensions'] == 3
        assert vectors == [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]


def test_openai_embedder_batches_virtual_api_requests():
    with VirtualEmbeddingAPI() as api:
        embedder = make_openai_embedder(api.base_url, dimension=4, batch_size=2)

        vectors = embedder.embed_many(['alpha', 'beta', 'gamma'])

        assert len(api.requests) == 2
        assert api.requests[0].payload['input'] == ['alpha', 'beta']
        assert api.requests[1].payload['input'] == ['gamma']
        assert len(vectors) == 3
        assert all(len(vector) == 4 for vector in vectors)


def test_openai_embedder_raises_http_error_from_virtual_api():
    with VirtualEmbeddingAPI() as api:
        api.enqueue_json({'error': {'message': 'upstream unavailable'}}, status=503)
        embedder = make_openai_embedder(api.base_url, failure_threshold=1)

        with pytest.raises(RuntimeError, match='openai embedding http error 503'):
            embedder.embed_many(['hello'])

        status = embedder.status()
        assert status['state'] == 'open'
        assert '503' in (status['last_error'] or '')


def test_openai_embedder_detects_response_size_mismatch_from_virtual_api():
    with VirtualEmbeddingAPI() as api:
        api.enqueue_json({'data': [{'index': 0, 'embedding': [1.0, 0.0, 0.0]}]})
        embedder = make_openai_embedder(api.base_url)

        with pytest.raises(RuntimeError, match='embedding response size mismatch'):
            embedder.embed_many(['hello', 'world'])

        assert embedder.last_error == 'embedding response size mismatch'


def test_openai_embedder_safe_mode_stops_hitting_virtual_api_after_breaker_opens():
    with VirtualEmbeddingAPI() as api:
        api.enqueue_json({'error': {'message': 'boom-1'}}, status=500)
        api.enqueue_json({'error': {'message': 'boom-2'}}, status=500)
        embedder = make_openai_embedder(api.base_url, failure_threshold=2)

        assert embedder.embed_many_safe(['first']) is None
        assert embedder.embed_many_safe(['second']) is None
        assert embedder.status()['state'] == 'open'
        assert len(api.requests) == 2

        assert embedder.embed_many_safe(['third']) is None
        assert len(api.requests) == 2


def test_local_embedder_still_available_without_api_key():
    config = AppConfig()
    config.embedding.provider = 'local'
    config.embedding.dimension = 8
    embedder = Embedder(config, CircuitBreaker(3, 30))

    vector = embedder.embed('hello world')

    assert len(vector) == 8
    assert any(value != 0 for value in vector)
