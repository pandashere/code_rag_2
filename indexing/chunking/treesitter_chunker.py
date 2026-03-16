from __future__ import annotations

import math
from dataclasses import dataclass

from extractors.id_utils import stable_chunk_id
from extractors.python.models import ChunkRecord


@dataclass
class TreeSitterChunk:
    file_path: str
    language: str
    node_type: str
    name: str | None
    line_start: int
    line_end: int
    content: str
    extractor_kind: str = "fallback_window"


class TreeSitterChunker:
    def chunk(self, repo_id: str, file_path: str, language: str, source: str) -> list[ChunkRecord]:
        words = source.split()
        if not words:
            return []
        window = 384
        overlap = 64
        chunks = []
        lines = source.splitlines()
        for index, start in enumerate(range(0, len(words), window - overlap)):
            slice_words = words[start : start + window]
            if not slice_words:
                continue
            content = " ".join(slice_words)
            line_start = 1 + math.floor((start / max(len(words), 1)) * max(len(lines), 1))
            line_end = min(len(lines), line_start + 80)
            chunks.append(
                ChunkRecord(
                    chunk_id=stable_chunk_id(repo_id, language, f"win:{file_path}:{start}:{start + len(slice_words)}", "window", index),
                    repo_id=repo_id,
                    language=language,
                    file_path=file_path,
                    chunk_type="window",
                    symbol_id=None,
                    qualified_name=None,
                    line_start=line_start,
                    line_end=line_end,
                    content=content,
                    semantic_text=content,
                    lexical_text=content,
                    version_hash="window",
                    extractor_kind="fallback_window",
                    chunk_mode="window",
                    subchunk_index=index,
                )
            )
        total = len(chunks)
        for idx, chunk in enumerate(chunks):
            chunk.subchunk_count = total
            chunk.prev_chunk_id = chunks[idx - 1].chunk_id if idx > 0 else None
            chunk.next_chunk_id = chunks[idx + 1].chunk_id if idx + 1 < total else None
        return chunks
