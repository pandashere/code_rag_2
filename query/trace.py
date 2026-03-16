from __future__ import annotations

from collections import deque

from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB


class TraceEngine:
    def __init__(self, metadata: MetadataDB, graph_store: LocalGraphStore) -> None:
        self.metadata = metadata
        self.graph_store = graph_store

    def trace_local_variable(self, repo_id: str, symbol_id: str, var_name: str) -> dict:
        summary = self.metadata.get_function_summary(repo_id, symbol_id)
        if not summary:
            return {"events": [], "truncated": False}
        events = [event for event in summary["summary_json"].get("events", []) if event["target"].endswith(f":{var_name}") or event["target"] == var_name]
        return {"events": events, "truncated": False}

    def trace_effect(self, repo_id: str, target: str, direction: str = "forward", depth: int = 2) -> dict:
        queue = deque([(target, 0)])
        seen = {target}
        events = []
        unresolved = []
        while queue:
            current, hop = queue.popleft()
            if hop > depth:
                continue
            summaries = self.metadata.list_function_summaries(repo_id)
            for summary in summaries:
                effects = summary["summary_json"].get("effects", {})
                writes = effects.get("writes", [])
                reads = effects.get("reads", [])
                matched = current in writes if direction == "forward" else current in reads
                if not matched:
                    continue
                events.append(
                    {
                        "symbol_id": summary["symbol_id"],
                        "effects": effects,
                        "hop": hop,
                        "events": summary["summary_json"].get("events", []),
                    }
                )
                callees = self.graph_store.find_callees(repo_id, summary["symbol_id"], depth=1, include_candidates=True, limit=20)
                for callee in callees:
                    next_target = callee["qualified_name"]
                    if next_target not in seen:
                        seen.add(next_target)
                        queue.append((next_target, hop + 1))
        return {"events": events, "unresolved": unresolved, "confidence": 1.0 if events else 0.0}
