from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from config import AppConfig


class LocalVectorStore:
    def __init__(self, config: AppConfig) -> None:
        self.base_dir = config.state_dir / "vector"
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _collection(self, repo_id: str) -> Path:
        return self.base_dir / f"{repo_id}.json"

    def _load(self, repo_id: str) -> dict[str, Any]:
        path = self._collection(repo_id)
        if not path.exists():
            return {"points": {}}
        return json.loads(path.read_text(encoding="utf-8"))

    def _save(self, repo_id: str, data: dict[str, Any]) -> None:
        self._collection(repo_id).write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")

    def health_check(self) -> dict[str, Any]:
        return {"status": "ok", "backend": "local_json", "dev_only": True}

    def create_or_replace_collection(self, repo_id: str) -> None:
        self._save(repo_id, {"points": {}})

    def drop_repo(self, repo_id: str) -> None:
        path = self._collection(repo_id)
        if path.exists():
            path.unlink()

    def clone_repo(self, src_repo_id: str, dst_repo_id: str) -> None:
        data = self._load(src_repo_id)
        cloned = {"points": {}}
        for point_id, point in data["points"].items():
            payload = dict(point["payload"])
            payload["repo_id"] = dst_repo_id
            cloned["points"][point_id] = {**point, "payload": payload}
        self._save(dst_repo_id, cloned)

    def delete_file_points(self, repo_id: str, file_path: str) -> None:
        data = self._load(repo_id)
        data["points"] = {
            point_id: point
            for point_id, point in data["points"].items()
            if point["payload"].get("file_path") != file_path
        }
        self._save(repo_id, data)

    def upsert_points(self, repo_id: str, points: list[dict[str, Any]]) -> None:
        data = self._load(repo_id)
        for point in points:
            data["points"][point["id"]] = point
        self._save(repo_id, data)

    def _idf(self, docs: list[Counter[str]]) -> dict[str, float]:
        total_docs = max(len(docs), 1)
        df: dict[str, int] = defaultdict(int)
        for doc in docs:
            for token in doc:
                df[token] += 1
        return {token: math.log(1 + (total_docs - freq + 0.5) / (freq + 0.5)) for token, freq in df.items()}

    def _bm25_score(self, query_tokens: Counter[str], doc_tokens: Counter[str], idf: dict[str, float], avg_len: float, k1: float = 1.5, b: float = 0.75) -> float:
        doc_len = sum(doc_tokens.values()) or 1
        score = 0.0
        for token, qfreq in query_tokens.items():
            if token not in doc_tokens:
                continue
            tf = doc_tokens[token]
            denom = tf + k1 * (1 - b + b * doc_len / max(avg_len, 1.0))
            score += idf.get(token, 0.0) * ((tf * (k1 + 1)) / denom) * qfreq
        return score

    def _cosine(self, left: list[float], right: list[float]) -> float:
        if not left or not right:
            return 0.0
        numerator = sum(a * b for a, b in zip(left, right))
        left_norm = math.sqrt(sum(a * a for a in left))
        right_norm = math.sqrt(sum(a * a for a in right))
        if left_norm == 0 or right_norm == 0:
            return 0.0
        return numerator / (left_norm * right_norm)

    def search(
        self,
        repo_id: str,
        dense_vector: list[float] | None,
        lexical_text: str,
        top_k: int,
        search_mode: str = "hybrid",
    ) -> list[dict[str, Any]]:
        data = self._load(repo_id)
        points = list(data["points"].values())
        docs = [Counter(point.get("lexical_tokens", [])) for point in points]
        idf = self._idf(docs)
        avg_len = sum(sum(doc.values()) for doc in docs) / max(len(docs), 1)
        query_tokens = Counter(token for token in lexical_text.split() if token)
        scored = []
        for point in points:
            dense_score = self._cosine(dense_vector or [], point.get("vector", [])) if search_mode == "hybrid" and dense_vector else 0.0
            sparse_score = self._bm25_score(query_tokens, Counter(point.get("lexical_tokens", [])), idf, avg_len)
            if search_mode == "sparse_only":
                total = sparse_score
            elif search_mode == "text_filter":
                content = point["payload"].get("content", "")
                total = 1.0 if lexical_text and lexical_text.lower() in content.lower() else 0.0
            else:
                total = dense_score + sparse_score
            if total <= 0:
                continue
            scored.append({"score": total, **point["payload"], "chunk_id": point["id"]})
        scored.sort(key=lambda item: item["score"], reverse=True)
        return scored[:top_k]

    def repo_counts(self, repo_id: str) -> dict[str, int]:
        data = self._load(repo_id)
        return {"point_count": len(data["points"])}
