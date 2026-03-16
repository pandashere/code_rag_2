from __future__ import annotations

from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB


class CrossRepoResolver:
    def __init__(self, metadata: MetadataDB, graph_store: LocalGraphStore) -> None:
        self.metadata = metadata
        self.graph_store = graph_store

    def resolve(self, repo_id: str, symbol_or_callsite: str) -> dict:
        rows = self.metadata.fetch_all(
            """
            SELECT * FROM cross_repo_resolutions
            WHERE consumer_repo_id = ? AND stale = 0 AND (
                imported_module = ? OR imported_name = ? OR target_symbol_id = ?
            )
            ORDER BY confidence DESC
            """,
            (repo_id, symbol_or_callsite, symbol_or_callsite, symbol_or_callsite),
        )
        if not rows:
            return {"provider_repo_id": None, "target_symbol_id": None, "hop_trace": []}
        row = rows[0]
        target = None
        target_symbol_id = row.get("target_symbol_id")
        if target_symbol_id:
            target = self.graph_store.get_symbol(row["provider_repo_id"], target_symbol_id)
        elif row.get("imported_name"):
            exports = self.graph_store.get_module_exports(row["provider_repo_id"], row["imported_module"])
            matched = next((item for item in exports if item.get("qualified_name", "").endswith(f".{row['imported_name']}") or item.get("symbol_name") == row["imported_name"]), None)
            if matched and matched.get("symbol_id"):
                target_symbol_id = matched["symbol_id"]
                target = self.graph_store.get_symbol(row["provider_repo_id"], target_symbol_id)
            if target is None:
                candidates = [
                    node
                    for node in self.graph_store._symbol_nodes(row["provider_repo_id"])
                    if node.get("name") == row["imported_name"] and str(node.get("module_name", "")).startswith(row["imported_module"])
                ]
                if len(candidates) == 1:
                    target = candidates[0]
                    target_symbol_id = target.get("symbol_id")
        hop_trace = [
            f"{repo_id}:{symbol_or_callsite}",
            f"registry:{row['provider_repo_id']}",
        ]
        if target:
            hop_trace.append(target["qualified_name"])
        return {
            "provider_repo_id": row["provider_repo_id"],
            "target_symbol_id": target_symbol_id,
            "hop_trace": hop_trace,
            "target": target,
        }
