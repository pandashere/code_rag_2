from __future__ import annotations

from config import AppConfig
from embedding.embedder import Embedder
from extractors.cpp.clangd_backend import ClangdBackend
from services.cpp_backend_logic import build_cpp_health_summary
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB
from storage.vector_store import LocalVectorStore


class HealthService:
    def __init__(self, metadata: MetadataDB, graph_store: LocalGraphStore, vector_store: LocalVectorStore, embedder: Embedder, config: AppConfig) -> None:
        self.metadata = metadata
        self.graph_store = graph_store
        self.vector_store = vector_store
        self.embedder = embedder
        self.config = config

    def get_health(self) -> dict:
        try:
            self.metadata.fetch_one("SELECT 1 AS ok")
            metadata_status = "ok"
        except Exception:
            metadata_status = "error"
        embedding = self.embedder.status()
        embedding_status = 'ok'
        if not embedding.get('configured', True):
            embedding_status = 'degraded'
        if embedding.get('last_error'):
            embedding_status = 'degraded'
        if embedding.get('state') == 'open':
            embedding_status = 'degraded'
        graph = self.graph_store.health_check()
        vector = self.vector_store.health_check()
        metadata_component = {"status": metadata_status, "backend": "sqlite"}
        clangd = ClangdBackend('.', self.config.cpp).probe() if self.config.cpp.enabled else {'status': 'disabled'}
        cpp_mainline = build_cpp_health_summary(
            clangd,
            self.config.cpp.legacy_extractor_mode,
            self.config.cpp.experimental_extractors_enabled,
            enabled=self.config.cpp.enabled,
        )
        components = {
            "graph": graph,
            "vector": vector,
            "metadata": metadata_component,
            "embedding": {"status": embedding_status, **embedding},
            "language_cpp": cpp_mainline,
            "metadata_db": {"status": metadata_status},
            "neo4j": graph,
            "qdrant": vector,
        }
        return {
            "status": "ok" if metadata_status == "ok" and embedding_status == 'ok' else "degraded",
            "components": components,
        }
