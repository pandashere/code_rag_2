from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from extractors.models import ExtractResult


@dataclass
class ImportSpec:
    src_module: str
    raw_module: str | None
    module_name: str | None
    imported_name: str | None = None
    alias: str | None = None
    level: int = 0
    is_star: bool = False
    is_dynamic: bool = False
    condition_tag: str = "unconditional"
    confidence: float = 1.0
    resolution_kind: str = "unresolved"
    provider_repo_id: str | None = None
    provider_symbol_id: str | None = None
    provider_module_name: str | None = None
    provider_version: str | None = None
    line_start: int = 0
    line_end: int = 0


@dataclass
class BindingInfo:
    symbol_id: str
    binding_kind: str
    native_library: str | None = None
    native_symbol: str | None = None
    confidence: float = 1.0
    source_kind: str | None = None
    path_hint: str | None = None
    source_repo_id: str | None = None
    source_path: str | None = None
    cdef_signature: str | None = None


@dataclass
class CallRecord:
    src_symbol_id: str
    display_name: str
    site_span: list[int]
    dispatch_kind: str
    confidence: float
    resolution_kind: str
    dst_symbol_id: str | None = None
    provider_repo_id: str | None = None
    provider_symbol_id: str | None = None
    provider_module_name: str | None = None
    is_candidate: bool = False


@dataclass
class EffectEvent:
    kind: str
    target: str
    span: list[int]
    confidence: float = 1.0
    display_name: str | None = None
    symbol_id: str | None = None


@dataclass
class ScopeSummary:
    locals: list[str] = field(default_factory=list)
    parameters: list[dict[str, Any]] = field(default_factory=list)
    effects: dict[str, list[str]] = field(default_factory=lambda: {"reads": [], "writes": [], "returns": [], "yields": []})
    calls: list[dict[str, Any]] = field(default_factory=list)
    bindings: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    unresolved: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class SymbolRecord:
    repo_id: str
    file_path: str
    module_name: str
    kind: str
    name: str
    qualpath: str
    qualified_name: str
    symbol_id: str
    parent_symbol_id: str | None
    line_start: int
    line_end: int
    signature: str | None = None
    is_async: bool = False
    is_method: bool = False
    decorators: list[str] = field(default_factory=list)
    bases: list[str] = field(default_factory=list)
    base_symbol_ids: list[str] = field(default_factory=list)
    class_keywords: list[str] = field(default_factory=list)
    docstring: str | None = None
    exports: list[str] = field(default_factory=list)
    version_hash: str = ""
    source_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChunkRecord:
    chunk_id: str
    repo_id: str
    language: str
    file_path: str
    chunk_type: str
    symbol_id: str | None
    qualified_name: str | None
    line_start: int
    line_end: int
    content: str
    semantic_text: str
    lexical_text: str
    version_hash: str
    extractor_kind: str = "python_ast"
    chunk_mode: str = "symbol"
    parent_symbol_id: str | None = None
    subchunk_index: int = 0
    subchunk_count: int = 1
    prev_chunk_id: str | None = None
    next_chunk_id: str | None = None
