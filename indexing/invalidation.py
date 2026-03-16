from __future__ import annotations

from collections import deque
from typing import Any

from config import AppConfig
from storage.metadata_db import MetadataDB


PRIORITY = {
    "deleted": 5,
    "export_changed": 4,
    "signature_changed": 3,
    "inheritance_changed": 2,
    "cross_repo_stale": 2,
    "body_only": 1,
}


class Invalidator:
    def __init__(self, metadata: MetadataDB, config: AppConfig) -> None:
        self.metadata = metadata
        self.config = config

    def expand(
        self,
        repo_id: str,
        seed_modules: list[str],
        seed_symbol_ids: list[str],
        total_file_count: int,
        seed_reason: str = "signature_changed",
    ) -> dict[str, Any]:
        visited: dict[str, str] = {}
        queue = deque((module_name, seed_reason, 0) for module_name in seed_modules if module_name)
        affected_modules: set[str] = set(seed_modules)
        affected_files: set[str] = set()
        while queue:
            module_name, reason, distance = queue.popleft()
            current = visited.get(module_name)
            if current and PRIORITY[current] >= PRIORITY[reason]:
                continue
            visited[module_name] = reason
            affected_modules.add(module_name)
            reverse_module_rows = self.metadata.fetch_all(
                "SELECT DISTINCT src_module FROM module_dependencies WHERE repo_id = ? AND dst_module = ?",
                (repo_id, module_name),
            )
            for row in reverse_module_rows:
                src_module = row["src_module"]
                queue.append((src_module, reason, distance + 1))
                file_row = self.metadata.fetch_one(
                    "SELECT file_path FROM files WHERE repo_id = ? AND module_name = ?",
                    (repo_id, src_module),
                )
                if file_row:
                    affected_files.add(file_row["file_path"])
            if len(affected_files) and total_file_count and (len(affected_files) / max(total_file_count, 1)) > self.config.indexing.max_affected_set_ratio:
                return {"full_rebuild": True, "affected_files": set(), "affected_modules": set()}
        for symbol_id in seed_symbol_ids:
            rows = self.metadata.fetch_all(
                "SELECT DISTINCT src_symbol_id FROM symbol_dependencies WHERE repo_id = ? AND dst_symbol_id = ?",
                (repo_id, symbol_id),
            )
            for row in rows:
                summary = self.metadata.fetch_one(
                    "SELECT file_path FROM function_summaries WHERE repo_id = ? AND symbol_id = ?",
                    (repo_id, row["src_symbol_id"]),
                )
                if summary:
                    affected_files.add(summary["file_path"])
        stale_rows = self.metadata.fetch_all(
            "SELECT DISTINCT src_module FROM cross_repo_resolutions WHERE consumer_repo_id = ? AND stale = 1",
            (repo_id,),
        )
        for row in stale_rows:
            file_row = self.metadata.fetch_one(
                "SELECT file_path FROM files WHERE repo_id = ? AND module_name = ?",
                (repo_id, row["src_module"]),
            )
            if file_row:
                affected_files.add(file_row["file_path"])
        return {
            "full_rebuild": False,
            "affected_files": affected_files,
            "affected_modules": affected_modules,
        }
