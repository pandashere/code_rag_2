from __future__ import annotations

from embedding.embedder import Embedder
from embedding.sparse import build_sparse_query_text
from query.architecture import rerank_search_results
from storage.vector_store import LocalVectorStore


class SearchEngine:
    def __init__(self, vector_store: LocalVectorStore, embedder: Embedder) -> None:
        self.vector_store = vector_store
        self.embedder = embedder

    def search(self, repo_id: str, query: str, top_k: int = 10) -> dict:
        lexical = build_sparse_query_text(query)
        warnings = []
        mode = "hybrid"
        degraded = False
        dense_vector = None
        try:
            dense_vector = self.embedder.embed(query)
        except Exception:
            mode = "sparse_only"
            degraded = True
            warnings.append({"code": "EMBEDDING_UNAVAILABLE", "message": "dense embedding unavailable"})
        raw_results = self.vector_store.search(repo_id, dense_vector, lexical, top_k=max(top_k, 50), search_mode=mode)
        if not raw_results and mode == "sparse_only":
            mode = "text_filter"
            raw_results = self.vector_store.search(repo_id, None, query, top_k=max(top_k, 50), search_mode=mode)
        results = rerank_search_results(query, raw_results, top_k)
        return {"items": results, "search_mode": mode, "degraded": degraded, "warnings": warnings}
