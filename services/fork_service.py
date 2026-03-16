from __future__ import annotations

from api.errors import DomainError
from config import AppConfig
from embedding.embedder import Embedder
from indexing.fork_manager import ForkManager
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB
from storage.repositories import RepositoryStore
from storage.registry_store import RegistryStore
from storage.vector_store import LocalVectorStore


class ForkService:
    def __init__(
        self,
        repositories: RepositoryStore,
        metadata: MetadataDB,
        graph_store: LocalGraphStore,
        vector_store: LocalVectorStore,
        registry_store: RegistryStore,
        embedder: Embedder,
        config: AppConfig,
    ) -> None:
        self.repositories = repositories
        self.metadata = metadata
        self.manager = ForkManager(metadata, graph_store, vector_store, registry_store, embedder, config)
        self.config = config

    def create(self, source_repo_id: str, revision: str, name: str | None = None, origin: str = "mcp") -> dict:
        source_repo = self.repositories.get(source_repo_id)
        if not source_repo:
            raise DomainError("FORK_SOURCE_NOT_FOUND", f"Source repository '{source_repo_id}' not found")
        if source_repo.get("lifecycle_status") == "deleting":
            raise DomainError("REPO_DELETING", f"Repository '{source_repo_id}' is deleting")
        active = self.metadata.list_active_forks(source_repo_id=source_repo_id, offset=0, limit=self.config.fork.max_forks_per_source)
        if active["total"] >= self.config.fork.max_forks_per_source:
            raise DomainError("FORK_LIMIT_EXCEEDED", "Per-source fork limit exceeded")
        global_active = self.metadata.list_active_forks(offset=0, limit=self.config.fork.max_active_forks)
        if global_active["total"] >= self.config.fork.max_active_forks:
            raise DomainError("FORK_LIMIT_EXCEEDED", "Global fork limit exceeded")
        try:
            return self.manager.create_fork(source_repo, revision, name=name, origin=origin)
        except DomainError:
            raise
        except Exception as exc:
            raise DomainError("FORK_REVISION_INVALID", str(exc))

    def list(self, source_repo_id: str | None = None, offset: int = 0, limit: int = 20) -> dict:
        return self.metadata.list_active_forks(source_repo_id=source_repo_id, offset=offset, limit=limit)

    def extend_ttl(self, repo_id: str, hours: int = 24) -> dict:
        repo = self.repositories.get(repo_id)
        if not repo:
            raise DomainError("REPO_NOT_FOUND", f"Repository '{repo_id}' not found")
        if not repo.get("is_ephemeral"):
            raise DomainError("INVALID_REQUEST", "Only ephemeral forks support TTL extension")
        if repo.get("expires_at") and repo["expires_at"] <= self.metadata.now():
            raise DomainError("FORK_EXPIRED", f"Repository '{repo_id}' has expired")
        updated = self.metadata.extend_fork_ttl(repo_id, hours)
        return {"repo_id": repo_id, "expires_at": updated["expires_at"], "ttl_hours": hours}

    def delete(self, repo_id: str, via_mcp: bool = False) -> dict:
        repo = self.repositories.get(repo_id)
        if not repo:
            raise DomainError("REPO_NOT_FOUND", f"Repository '{repo_id}' not found")
        if via_mcp and not (repo.get("origin") == "mcp" and repo.get("is_ephemeral")):
            raise DomainError("FORK_DELETE_FORBIDDEN", f"Repository '{repo_id}' cannot be deleted via MCP")
        self.manager.delete_fork(repo)
        return {"deleted_repo_id": repo_id, "rebound_repo_id": repo.get("fork_source_id")}
