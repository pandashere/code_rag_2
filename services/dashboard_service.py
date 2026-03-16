from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any

from api.errors import DomainError
from observability.metrics import GLOBAL_METRICS
from services.health_service import HealthService
from storage.metadata_db import MetadataDB
from storage.repositories import RepositoryStore


UTC = timezone.utc


class DashboardService:
    def __init__(self, metadata: MetadataDB, repositories: RepositoryStore, health_service: HealthService, max_recent_runs: int = 20) -> None:
        self.metadata = metadata
        self.repositories = repositories
        self.health_service = health_service
        self.max_recent_runs = max_recent_runs
        self._cache: dict[str, tuple[datetime, Any]] = {}
        self._lock = Lock()

    def _get_or_set(self, key: str, ttl_seconds: int, builder):
        now = datetime.now(UTC)
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > now:
                return cached[1]
        value = builder()
        with self._lock:
            self._cache[key] = (now + timedelta(seconds=ttl_seconds), value)
        return value

    def overview(self, ttl_seconds: int = 30) -> dict:
        return self._get_or_set("overview", ttl_seconds, self._build_overview)

    def _build_overview(self) -> dict:
        storage_rows = self.metadata.dashboard_storage_rows()
        return {
            "health": self.health_service.get_health(),
            "repo_count": len(self.repositories.list(limit=10000)["items"]),
            "active_index_runs": (self.metadata.fetch_one("SELECT COUNT(*) AS c FROM index_runs WHERE status IN ('queued', 'running', 'cancelling')") or {"c": 0})["c"],
            "active_forks": self.metadata.list_active_forks(limit=10000)["total"],
            "total_symbols": sum(row["symbol_count"] for row in storage_rows),
            "total_chunks": sum(row["chunk_count"] for row in storage_rows),
            "recent_runs": self.metadata.dashboard_recent_runs(self.max_recent_runs),
            "registry_health": {
                "registered_packages": len(self.metadata.list_repo_packages()),
                "stale_resolutions": (self.metadata.fetch_one("SELECT COUNT(*) AS c FROM cross_repo_resolutions WHERE stale = 1") or {"c": 0})["c"],
                "last_sync_failure_at": None,
            },
            "warnings": [],
        }

    def storage(self, ttl_seconds: int = 60) -> dict:
        return self._get_or_set("storage", ttl_seconds, self._build_storage)

    def _build_storage(self) -> dict:
        rows = self.metadata.dashboard_storage_rows()
        return {
            "neo4j": {
                "node_count": sum(row["neo4j_node_count"] for row in rows),
                "relationship_count": sum(row["neo4j_rel_count"] for row in rows),
                "estimated_size_mb": None,
                "is_estimated": True,
            },
            "qdrant": {
                "vector_count": sum(row["qdrant_point_count"] for row in rows),
                "collection_count": len(rows),
                "estimated_size_mb": None,
                "is_approximate": True,
            },
            "metadata": {
                "table_row_counts": {
                    "repositories": (self.metadata.fetch_one("SELECT COUNT(*) AS c FROM repositories") or {"c": 0})["c"],
                    "files": (self.metadata.fetch_one("SELECT COUNT(*) AS c FROM files") or {"c": 0})["c"],
                    "function_summaries": (self.metadata.fetch_one("SELECT COUNT(*) AS c FROM function_summaries") or {"c": 0})["c"],
                },
                "db_size_mb": round(self.metadata.db_path.stat().st_size / (1024 * 1024), 3) if self.metadata.db_path.exists() else 0.0,
            },
            "per_repo": rows,
            "warnings": [],
        }

    def repos(self, search: str | None = None, sort_by: str = "created_at", offset: int = 0, limit: int = 20, ttl_seconds: int = 60) -> dict:
        key = f"repos:{search}:{sort_by}:{offset}:{limit}"
        return self._get_or_set(key, ttl_seconds, lambda: self._build_repos(search, sort_by, offset, limit))

    def _build_repos(self, search: str | None, sort_by: str, offset: int, limit: int) -> dict:
        repo_page = self.repositories.list(offset=0, limit=10000)
        stats_by_repo = {row["repo_id"]: row for row in self.metadata.dashboard_storage_rows()}
        items = []
        for repo in repo_page["items"]:
            if search and search.lower() not in repo["name"].lower() and search.lower() not in repo["id"].lower():
                continue
            latest_run = self.metadata.latest_succeeded_run(repo["id"])
            items.append(
                {
                    "repo": repo,
                    "stats": stats_by_repo.get(repo["id"], {}),
                    "latest_run": latest_run,
                    "lifecycle_status": repo.get("lifecycle_status", "active"),
                }
            )
        items.sort(key=lambda item: item["repo"].get(sort_by) or item["repo"].get("created_at") or "", reverse=True)
        page = items[offset : offset + limit]
        return {"repos": page, "total": len(items), "offset": offset, "limit": limit, "has_more": offset + limit < len(items)}

    def repo_stats(self, repo_id: str, ttl_seconds: int = 60) -> dict:
        return self._get_or_set(f"repo_stats:{repo_id}", ttl_seconds, lambda: self._build_repo_stats(repo_id))

    def _build_repo_stats(self, repo_id: str) -> dict:
        repo = self.repositories.get(repo_id)
        if not repo:
            raise DomainError("REPO_NOT_FOUND", f"Repository '{repo_id}' not found")
        storage = self.metadata.dashboard_repo_stats(repo_id) or {}
        recent_runs = self.metadata.list_index_runs(repo_id, limit=self.max_recent_runs)["items"]
        forks = self.metadata.list_active_forks(source_repo_id=repo_id, limit=1000)["items"]
        return {
            "repo": repo,
            "storage": storage,
            "recent_index_runs": recent_runs,
            "symbol_stats": {"by_kind": storage.get("symbol_stats_by_kind", {}), "total": storage.get("symbol_count", 0)},
            "chunk_stats": {"total": storage.get("chunk_count", 0), "avg_tokens": 0.0, "by_type": {"function": storage.get("chunk_count", 0)}},
            "active_forks": [
                {
                    "fork_repo_id": item["id"],
                    "revision": item.get("fork_revision"),
                    "created_at": item.get("created_at"),
                    "expires_at": item.get("expires_at"),
                    "ttl_remaining_seconds": self._ttl_remaining(item.get("expires_at")),
                    "fork_display_status": "active",
                    "origin": item.get("origin"),
                }
                for item in forks
            ],
        }

    def forks(self, offset: int = 0, limit: int = 20, ttl_seconds: int = 30) -> dict:
        key = f"forks:{offset}:{limit}"
        return self._get_or_set(key, ttl_seconds, lambda: self._build_forks(offset, limit))

    def _build_forks(self, offset: int, limit: int) -> dict:
        page = self.metadata.list_active_forks(offset=offset, limit=limit)
        items = []
        for item in page["items"]:
            source_repo = self.repositories.get(item.get("fork_source_id")) if item.get("fork_source_id") else None
            latest_run = self.metadata.latest_succeeded_run(item["id"])
            items.append(
                {
                    "fork_repo_id": item["id"],
                    "source_repo_id": item.get("fork_source_id"),
                    "source_repo_name": source_repo["name"] if source_repo else None,
                    "revision": item.get("fork_revision"),
                    "created_at": item.get("created_at"),
                    "expires_at": item.get("expires_at"),
                    "ttl_remaining_seconds": self._ttl_remaining(item.get("expires_at")),
                    "fork_display_status": "active",
                    "origin": item.get("origin"),
                    "latest_run_status": latest_run["status"] if latest_run else None,
                }
            )
        return {"forks": items, "total": page["total"], "offset": offset, "limit": limit, "has_more": page["has_more"]}

    def timeseries(self, metric: str, repo_id: str | None = None, range_: str = "24h", step: str = "5m", ttl_seconds: int = 30) -> dict:
        key = f"ts:{metric}:{repo_id}:{range_}:{step}"
        return self._get_or_set(key, ttl_seconds, lambda: self._build_timeseries(metric, repo_id, range_, step))

    def _build_timeseries(self, metric: str, repo_id: str | None, range_: str, step: str) -> dict:
        if metric in {"index_run_count", "search_qps", "error_rate"}:
            series = GLOBAL_METRICS.collect_series(metric)
            points = [{"timestamp": event.timestamp.isoformat(), "value": event.value} for event in series]
        else:
            snapshots = self.metadata.dashboard_snapshots(repo_id=repo_id, limit=10000)
            field_map = {
                "symbol_count": "symbol_count",
                "chunk_count": "chunk_count",
                "neo4j_size": "neo4j_estimated_size_mb",
                "qdrant_size": "qdrant_estimated_size_mb",
                "metadata_size": "metadata_estimated_size_mb",
            }
            field = field_map.get(metric, metric)
            points = [
                {"timestamp": row["snapshot_at"], "value": float(row.get(field) or 0.0)}
                for row in snapshots
                if not repo_id or row["repo_id"] == repo_id
            ]
        return {"metric": metric, "repo_id": repo_id, "data_points": points, "range": range_, "step": step}

    def _ttl_remaining(self, expires_at: str | None) -> int:
        if not expires_at:
            return 0
        expires = datetime.fromisoformat(expires_at)
        return max(int((expires - datetime.now(UTC)).total_seconds()), 0)
