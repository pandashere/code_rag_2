from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ExtractResult:
    file_path: str
    module_name: str | None
    language: str
    content_hash: str
    size_bytes: int
    parse_status: str
    parse_error: str | None
    active_version: str
    graph_nodes: list[dict[str, Any]] = field(default_factory=list)
    graph_edges: list[dict[str, Any]] = field(default_factory=list)
    symbols: list[Any] = field(default_factory=list)
    imports: list[Any] = field(default_factory=list)
    chunks: list[Any] = field(default_factory=list)
    summaries: list[dict[str, Any]] = field(default_factory=list)
    module_dependencies: list[dict[str, Any]] = field(default_factory=list)
    symbol_dependencies: list[dict[str, Any]] = field(default_factory=list)
    cross_repo_resolutions: list[dict[str, Any]] = field(default_factory=list)
    bindings: list[Any] = field(default_factory=list)
    exports: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
