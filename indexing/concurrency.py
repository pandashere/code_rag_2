from __future__ import annotations

from storage.metadata_db import MetadataDB


class IndexLockError(RuntimeError):
    pass


class ConcurrencyController:
    def __init__(self, metadata: MetadataDB) -> None:
        self.metadata = metadata

    def ensure_repo_idle(self, repo_id: str) -> None:
        active = self.metadata.get_active_run(repo_id)
        if active:
            raise IndexLockError(active['id'])
