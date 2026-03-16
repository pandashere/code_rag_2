from __future__ import annotations

import shutil
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from config import AppConfig
from embedding.embedder import Embedder
from indexing.pipeline import IndexingPipeline
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB
from storage.registry_store import RegistryStore
from storage.vector_store import LocalVectorStore


UTC = timezone.utc


class ForkManager:
    def __init__(
        self,
        metadata: MetadataDB,
        graph_store: LocalGraphStore,
        vector_store: LocalVectorStore,
        registry_store: RegistryStore,
        embedder: Embedder,
        config: AppConfig,
    ) -> None:
        self.metadata = metadata
        self.graph_store = graph_store
        self.vector_store = vector_store
        self.registry_store = registry_store
        self.embedder = embedder
        self.config = config

    def resolve_revision(self, root_path: str, revision: str) -> str:
        result = subprocess.run(
            ["git", "-C", root_path, "rev-parse", revision],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

    def create_fork(self, source_repo: dict[str, Any], revision: str, name: str | None = None, origin: str = "mcp") -> dict[str, Any]:
        latest = self.metadata.latest_succeeded_run(source_repo["id"])
        commit_sha = self.resolve_revision(source_repo["root_path"], revision)
        fork_repo_id = f"repo_{uuid.uuid4().hex}"
        worktree_path = Path(self.config.fork.worktree_base) / fork_repo_id
        if worktree_path.exists():
            shutil.rmtree(worktree_path)
        subprocess.run(
            ["git", "-C", source_repo["root_path"], "worktree", "add", str(worktree_path), commit_sha],
            check=True,
            capture_output=True,
            text=True,
        )
        repo = self.metadata.create_repository(
            {
                "id": fork_repo_id,
                "name": name or f"{source_repo['name']}-fork-{commit_sha[:8]}",
                "root_path": worktree_path.as_posix(),
                "default_branch": source_repo.get("default_branch"),
                "python_version": source_repo.get("python_version", "3.13"),
                "config_json": source_repo.get("config_json", {}),
                "validation_status": "ok",
                "origin": origin,
                "fork_source_id": source_repo["id"],
                "fork_revision": revision,
                "fork_commit_sha": commit_sha,
                "fork_snapshot_run_id": latest["id"] if latest else None,
                "is_ephemeral": 1,
                "expires_at": (datetime.now(UTC) + timedelta(hours=self.config.fork.ttl_hours)).isoformat(),
            }
        )
        pipeline = IndexingPipeline(self.metadata, self.graph_store, self.vector_store, self.registry_store, self.embedder, self.config)
        mode = "fork_bootstrap" if latest else "full"
        run = pipeline.run(repo, mode=mode)
        return {"repo": repo, "run": run, "commit_sha": commit_sha, "bootstrap_mode": mode if latest else "full_build"}

    def delete_fork(self, repo: dict[str, Any]) -> None:
        root_path = repo["root_path"]
        if repo.get("fork_source_id"):
            try:
                subprocess.run(
                    ["git", "-C", repo["fork_source_id"], "worktree", "remove", root_path, "--force"],
                    check=False,
                    capture_output=True,
                    text=True,
                )
            except Exception:
                pass
        if Path(root_path).exists():
            shutil.rmtree(root_path, ignore_errors=True)
        self.graph_store.drop_repo(repo["id"])
        self.vector_store.drop_repo(repo["id"])
        self.metadata.delete_repo_metadata(repo["id"])
