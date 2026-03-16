from __future__ import annotations

import ast
import re
from dataclasses import replace
from typing import Any

from extractors.python.models import ChunkRecord, ImportSpec, SymbolRecord
from extractors.python.symbols import stable_chunk_id


TOKEN_LIMIT = 512
CLASS_TOKEN_LIMIT = 256
MODULE_TOKEN_LIMIT = 256


def _tokenize(text: str) -> list[str]:
    return [token for token in re.split(r"[^A-Za-z0-9_./]+", text) if token]


def _split_identifier(name: str) -> list[str]:
    base = name.replace("/", ".").replace("-", "_")
    parts = []
    for piece in base.split("."):
        if not piece:
            continue
        parts.extend(re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+", piece) or [piece])
    return [part.lower() for part in parts if part]


def build_semantic_text(symbol: SymbolRecord) -> str:
    decorators = "\n".join(f"@{item}" if not item.startswith("@") else item for item in symbol.decorators[:4])
    signature = symbol.signature or symbol.qualified_name
    source = symbol.source_text or ""
    body = source
    if symbol.docstring and symbol.docstring in body:
        body = body.replace(symbol.docstring, "", 1)
    if symbol.kind in {"function", "method"}:
        return "\n".join(part for part in [decorators, signature, symbol.docstring or "", body] if part).strip()
    if symbol.kind == "class":
        field_lines = []
        for line in source.splitlines():
            stripped = line.strip()
            if stripped.startswith("def ") or stripped.startswith("async def "):
                continue
            field_lines.append(line)
        field_block = "\n".join(field_lines)
        return "\n".join(part for part in [decorators, signature, symbol.docstring or "", field_block] if part).strip()
    if symbol.kind == "module":
        notes = "\n".join(source.splitlines()[:20])
        return "\n".join(part for part in [symbol.docstring or "", notes] if part).strip()
    return "\n".join(part for part in [signature, body] if part).strip()


def build_lexical_text(symbol: SymbolRecord, imports: list[ImportSpec], file_path: str) -> str:
    bag: list[str] = []
    bag.extend(_split_identifier(symbol.qualified_name) * 3)
    bag.extend(_split_identifier(file_path) * 2)
    bag.extend([symbol.kind, "python"])
    for item in imports:
        if item.module_name:
            bag.extend(_split_identifier(item.module_name) * 2)
        if item.alias:
            bag.extend(_split_identifier(item.alias))
        if item.imported_name:
            bag.extend(_split_identifier(item.imported_name))
    bag.extend(_split_identifier(symbol.source_text))
    filtered = [token for token in bag if 1 < len(token) < 64]
    return " ".join(filtered)


def _chunk_symbol(symbol: SymbolRecord, imports: list[ImportSpec], anchor: str, ordinal_start: int = 0) -> list[ChunkRecord]:
    semantic_text = build_semantic_text(symbol)
    lexical_text = build_lexical_text(symbol, imports, symbol.file_path)
    content = symbol.source_text
    limit = TOKEN_LIMIT if symbol.kind in {"function", "method"} else CLASS_TOKEN_LIMIT if symbol.kind == "class" else MODULE_TOKEN_LIMIT
    tokens = semantic_text.split()
    if len(tokens) <= limit or symbol.kind not in {"function", "method"}:
        return [
            ChunkRecord(
                chunk_id=stable_chunk_id(symbol.repo_id, "python", anchor, symbol.kind, ordinal_start),
                repo_id=symbol.repo_id,
                language="python",
                file_path=symbol.file_path,
                chunk_type=symbol.kind,
                symbol_id=symbol.symbol_id,
                qualified_name=symbol.qualified_name,
                line_start=symbol.line_start,
                line_end=symbol.line_end,
                content=content,
                semantic_text=semantic_text,
                lexical_text=lexical_text,
                version_hash=symbol.version_hash,
            )
        ]
    lines = content.splitlines()
    chunks = []
    current_lines: list[str] = []
    current_count = 0
    start_line = symbol.line_start
    chunk_index = 0
    for line in lines:
        word_count = len(line.split())
        if current_lines and current_count + word_count > limit:
            body = "\n".join(current_lines)
            semantic = f"# in: {symbol.signature}\n{body}".strip()
            chunks.append(
                ChunkRecord(
                    chunk_id=stable_chunk_id(symbol.repo_id, "python", anchor, "subchunk", ordinal_start + chunk_index),
                    repo_id=symbol.repo_id,
                    language="python",
                    file_path=symbol.file_path,
                    chunk_type="subchunk",
                    symbol_id=symbol.symbol_id,
                    qualified_name=symbol.qualified_name,
                    line_start=start_line,
                    line_end=start_line + len(current_lines) - 1,
                    content=body,
                    semantic_text=semantic,
                    lexical_text=lexical_text,
                    version_hash=symbol.version_hash,
                    parent_symbol_id=symbol.symbol_id,
                    subchunk_index=chunk_index,
                )
            )
            chunk_index += 1
            start_line += len(current_lines)
            current_lines = []
            current_count = 0
        current_lines.append(line)
        current_count += word_count
    if current_lines:
        body = "\n".join(current_lines)
        semantic = f"# in: {symbol.signature}\n{body}".strip()
        chunks.append(
            ChunkRecord(
                chunk_id=stable_chunk_id(symbol.repo_id, "python", anchor, "subchunk", ordinal_start + chunk_index),
                repo_id=symbol.repo_id,
                language="python",
                file_path=symbol.file_path,
                chunk_type="subchunk",
                symbol_id=symbol.symbol_id,
                qualified_name=symbol.qualified_name,
                line_start=start_line,
                line_end=start_line + len(current_lines) - 1,
                content=body,
                semantic_text=semantic,
                lexical_text=lexical_text,
                version_hash=symbol.version_hash,
                parent_symbol_id=symbol.symbol_id,
                subchunk_index=chunk_index,
            )
        )
    total = len(chunks)
    for index, chunk in enumerate(chunks):
        chunks[index] = replace(
            chunk,
            subchunk_count=total,
            prev_chunk_id=chunks[index - 1].chunk_id if index > 0 else None,
            next_chunk_id=chunks[index + 1].chunk_id if index + 1 < total else None,
        )
    return chunks


def build_python_chunks(symbols: list[SymbolRecord], imports: list[ImportSpec]) -> list[ChunkRecord]:
    chunks: list[ChunkRecord] = []
    ordinal = 0
    for symbol in symbols:
        if symbol.kind not in {"module", "class", "function", "method"}:
            continue
        current = _chunk_symbol(symbol, imports, symbol.symbol_id, ordinal)
        chunks.extend(current)
        ordinal += len(current)
    return chunks
