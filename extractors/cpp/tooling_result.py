from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from extractors.id_utils import stable_chunk_id
from extractors.models import ExtractResult
from extractors.python.models import ChunkRecord
from indexing.chunking.treesitter_chunker import TreeSitterChunker


def extract_result_from_observe_v1(repo_id: str, file_path: str, content: bytes, payload: dict[str, Any]) -> ExtractResult:
    source = content.decode('utf-8', errors='ignore')
    module_name = payload.get('module_name') or _module_name_from_path(file_path)
    language = payload.get('language') or _language_from_suffix(file_path)
    content_hash = hashlib.sha256(content).hexdigest()
    graph_nodes = [_normalize_graph_node(repo_id, file_path, module_name, language, node) for node in (payload.get('graph_nodes') or [])]
    graph_edges = list(payload.get('graph_edges') or [])
    chunks = _deserialize_chunks(repo_id, language, file_path, content, payload.get('chunks') or [], graph_nodes)
    return ExtractResult(
        file_path=file_path,
        module_name=module_name,
        language=language,
        content_hash=content_hash,
        size_bytes=len(content),
        parse_status='ok',
        parse_error=None,
        active_version=content_hash[:12],
        graph_nodes=graph_nodes,
        graph_edges=graph_edges,
        chunks=chunks,
        module_dependencies=list(payload.get('module_dependencies') or []),
        symbol_dependencies=list(payload.get('symbol_dependencies') or []),
        warnings=list(payload.get('warnings') or ['cpp_tooling_binary']),
        raw={'extractor_kind': 'cpp_tooling_binary_observe_v1', 'observation': payload.get('observation') or {}},
    )


def _deserialize_chunks(repo_id: str, language: str, file_path: str, content: bytes, chunks_payload: list[dict[str, Any]], graph_nodes: list[dict[str, Any]]) -> list[ChunkRecord]:
    if not chunks_payload:
        source = content.decode('utf-8', errors='ignore')
        return TreeSitterChunker().chunk(repo_id, file_path, language, source)
    chunk_records: list[ChunkRecord] = []
    by_symbol = {node.get('symbol_id'): node for node in graph_nodes if node.get('symbol_id')}
    for index, item in enumerate(chunks_payload):
        symbol_id = item.get('symbol_id')
        qualified_name = item.get('qualified_name')
        if not qualified_name and symbol_id in by_symbol:
            qualified_name = by_symbol[symbol_id].get('qualified_name')
        chunk_type = item.get('chunk_type') or 'symbol'
        chunk_mode = item.get('chunk_mode') or 'symbol'
        body = item.get('content') or qualified_name or ''
        chunk_records.append(
            ChunkRecord(
                chunk_id=item.get('chunk_id') or stable_chunk_id(repo_id, language, qualified_name or f'{file_path}:{index}', chunk_type, index),
                repo_id=repo_id,
                language=language,
                file_path=file_path,
                chunk_type=chunk_type,
                symbol_id=symbol_id,
                qualified_name=qualified_name,
                line_start=int(item.get('line_start') or 1),
                line_end=int(item.get('line_end') or max(int(item.get('line_start') or 1), 1)),
                content=body,
                semantic_text=item.get('semantic_text') or f"{qualified_name or ''}\n{body}".strip(),
                lexical_text=item.get('lexical_text') or f"{qualified_name or ''}\n{body}".strip(),
                version_hash=item.get('version_hash') or 'tooling',
                extractor_kind=item.get('extractor_kind') or 'cpp_tooling_binary',
                chunk_mode=chunk_mode,
                parent_symbol_id=item.get('parent_symbol_id'),
                subchunk_index=int(item.get('subchunk_index') or 0),
                subchunk_count=int(item.get('subchunk_count') or 1),
                prev_chunk_id=item.get('prev_chunk_id'),
                next_chunk_id=item.get('next_chunk_id'),
            )
        )
    return chunk_records


def _module_name_from_path(file_path: str) -> str:
    path = Path(file_path)
    without_suffix = file_path[:-len(path.suffix)] if path.suffix else file_path
    return without_suffix.replace('/', '.').replace('\\', '.')


def _language_from_suffix(file_path: str) -> str:
    suffix = Path(file_path).suffix.lower()
    if suffix in {'.c', '.h'}:
        return 'c'
    return 'cpp'


def _normalize_graph_node(repo_id: str, file_path: str, module_name: str, language: str, node: dict[str, Any]) -> dict[str, Any]:
    payload = dict(node)
    payload.setdefault('repo_id', repo_id)
    payload.setdefault('file_path', file_path)
    payload.setdefault('module_name', module_name)
    metadata = dict(payload.get('metadata') or {})
    metadata.setdefault('language', language)
    payload['metadata'] = metadata
    return payload
