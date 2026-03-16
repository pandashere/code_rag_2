from __future__ import annotations

from storage.metadata_db import MetadataDB


class RegistryStore:
    def __init__(self, metadata: MetadataDB) -> None:
        self.metadata = metadata

    def publish_repo_packages(self, repo_id: str, run_id: str, packages: list[dict]) -> None:
        self.metadata.replace_repo_packages(repo_id, run_id, packages)

    def list_packages(self) -> list[dict]:
        return self.metadata.list_repo_packages()

    def lookup(self, module_name: str) -> list[dict]:
        return self.metadata.lookup_repo_packages(module_name)

    def mark_stale_for_provider(self, provider_repo_id: str) -> int:
        return self.metadata.mark_cross_repo_stale(provider_repo_id)
