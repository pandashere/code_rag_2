from __future__ import annotations

from storage.registry_store import RegistryStore


class RegistrySync:
    def __init__(self, registry: RegistryStore) -> None:
        self.registry = registry

    def publish(self, repo_id: str, run_id: str, module_names: list[str]) -> None:
        packages = []
        for module_name in sorted(set(module_names)):
            package_name = module_name.split(".")[0]
            packages.append(
                {
                    "package_name": package_name,
                    "module_prefix": module_name,
                    "distribution": None,
                    "is_namespace": 0,
                    "priority": 100,
                }
            )
        self.registry.publish_repo_packages(repo_id, run_id, packages)
        self.registry.mark_stale_for_provider(repo_id)
