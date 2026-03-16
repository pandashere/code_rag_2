from __future__ import annotations

from storage.metadata_db import MetadataDB


class RepositoryStore:
    def __init__(self, metadata: MetadataDB) -> None:
        self.metadata = metadata

    def create(self, payload: dict) -> dict:
        return self.metadata.create_repository(payload)

    def get(self, repo_id: str) -> dict | None:
        return self.metadata.get_repository(repo_id)

    def list(self, offset: int = 0, limit: int = 20) -> dict:
        return self.metadata.list_repositories(offset=offset, limit=limit)

    def update(self, repo_id: str, **updates) -> dict | None:
        return self.metadata.update_repository(repo_id, **updates)

    def delete(self, repo_id: str) -> None:
        self.metadata.delete_repo_metadata(repo_id)
