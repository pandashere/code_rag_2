from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from config import AppConfig
from embedding.circuit_breaker import CircuitBreaker


class Embedder:
    def __init__(self, config: AppConfig, breaker: CircuitBreaker) -> None:
        self.config = config
        self.breaker = breaker
        self.provider = config.embedding.provider.lower()
        self.model = config.embedding.model
        self.dimension = config.embedding.dimension
        self.batch_size = max(config.embedding.batch_size, 1)
        self.api_key = config.embedding.api_key
        self.base_url = config.embedding.base_url.rstrip('/')
        self.timeout_seconds = config.embedding.timeout_seconds
        self.last_error: str | None = None

    def zero_vector(self) -> list[float]:
        return [0.0] * self.dimension

    def _normalize(self, vector: list[float]) -> list[float]:
        norm = sum(value * value for value in vector) ** 0.5
        if norm:
            return [value / norm for value in vector]
        return vector

    def _hash_embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in text.split():
            index = abs(hash(token)) % self.dimension
            vector[index] += 1.0
        return self._normalize(vector)

    def _chunks(self, items: list[str]) -> list[list[str]]:
        return [items[index : index + self.batch_size] for index in range(0, len(items), self.batch_size)]

    def _openai_request(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError('OPENAI_API_KEY is not configured')
        payload: dict[str, Any] = {
            'model': self.model,
            'input': texts,
        }
        if self.model.startswith('text-embedding-3') and self.dimension:
            payload['dimensions'] = self.dimension
        request = urllib.request.Request(
            f'{self.base_url}/embeddings',
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {self.api_key}',
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode('utf-8')
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode('utf-8', errors='ignore')
            raise RuntimeError(f'openai embedding http error {exc.code}: {detail}') from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f'openai embedding connection error: {exc.reason}') from exc
        payload = json.loads(body)
        data = sorted(payload.get('data', []), key=lambda item: item.get('index', 0))
        vectors = [item.get('embedding', []) for item in data]
        if len(vectors) != len(texts):
            raise RuntimeError('embedding response size mismatch')
        return [self._normalize([float(value) for value in vector]) for vector in vectors]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.breaker.allow():
            raise RuntimeError('EMBEDDING_UNAVAILABLE')
        try:
            if self.provider == 'local':
                vectors = [self._hash_embed(text) for text in texts]
            elif self.provider == 'openai':
                vectors = []
                for chunk in self._chunks(texts):
                    vectors.extend(self._openai_request(chunk))
            else:
                raise RuntimeError(f'Unsupported embedding provider: {self.provider}')
            self.breaker.record_success()
            self.last_error = None
            return vectors
        except Exception as exc:
            self.breaker.record_failure()
            self.last_error = str(exc)
            raise

    def embed_many_safe(self, texts: list[str]) -> list[list[float]] | None:
        try:
            return self.embed_many(texts)
        except Exception:
            return None

    def embed(self, text: str) -> list[float]:
        vectors = self.embed_many([text])
        return vectors[0]

    def status(self) -> dict[str, Any]:
        configured = True
        if self.provider == 'openai':
            configured = bool(self.api_key)
        return {
            'provider': self.provider,
            'model': self.model,
            'state': self.breaker.status(),
            'configured': configured,
            'base_url': self.base_url if self.provider == 'openai' else None,
            'dimension': self.dimension,
            'last_error': self.last_error,
        }
