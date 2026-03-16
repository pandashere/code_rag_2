from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from whoosh import index
from whoosh.fields import ID, NUMERIC, Schema, TEXT
from whoosh.qparser import MultifieldParser

from indexing.scope_planner import ScopePlanner


@dataclass
class BaselineConfig:
    repo_root: str
    state_dir: str
    profile: str = 'core_source'
    chunk_lines: int = 80
    overlap_lines: int = 20
    embedding_dim: int = 256


class BaselineChunker:
    def __init__(self, config: BaselineConfig) -> None:
        self.config = config

    def load_scope_files(self) -> list[str]:
        planner = ScopePlanner(__import__('config').load_config())
        resolved = planner.resolve(self.config.repo_root, {'profile': self.config.profile})
        return resolved['requested_files'] or []

    def build_chunks(self) -> list[dict[str, Any]]:
        repo_root = Path(self.config.repo_root)
        chunks: list[dict[str, Any]] = []
        for file_path in self.load_scope_files():
            path = repo_root / file_path
            if path.suffix not in {'.py', '.pyi'}:
                continue
            source = path.read_text(encoding='utf-8', errors='ignore')
            lines = source.splitlines()
            top_level_spans = self._top_level_spans(source)
            if top_level_spans:
                for item in top_level_spans:
                    start = max(1, item['line_start'])
                    end = min(len(lines), item['line_end'])
                    content = '\n'.join(lines[start - 1:end])
                    chunks.append(self._chunk_payload(file_path, start, end, item['qualified_name'], item['kind'], content))
            else:
                chunks.extend(self._window_chunks(file_path, lines))
        return chunks

    def _top_level_spans(self, source: str) -> list[dict[str, Any]]:
        try:
            tree = ast.parse(source)
        except Exception:
            return []
        spans = []
        module = ast.Module(body=tree.body, type_ignores=[])
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                spans.append({'qualified_name': node.name, 'kind': 'class', 'line_start': node.lineno, 'line_end': getattr(node, 'end_lineno', node.lineno)})
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        spans.append({'qualified_name': f'{node.name}.{child.name}', 'kind': 'method', 'line_start': child.lineno, 'line_end': getattr(child, 'end_lineno', child.lineno)})
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                spans.append({'qualified_name': node.name, 'kind': 'function', 'line_start': node.lineno, 'line_end': getattr(node, 'end_lineno', node.lineno)})
        return spans

    def _window_chunks(self, file_path: str, lines: list[str]) -> list[dict[str, Any]]:
        chunks: list[dict[str, Any]] = []
        step = max(1, self.config.chunk_lines - self.config.overlap_lines)
        for start in range(0, len(lines), step):
            end = min(len(lines), start + self.config.chunk_lines)
            content = '\n'.join(lines[start:end])
            chunks.append(self._chunk_payload(file_path, start + 1, end, None, 'window', content))
            if end == len(lines):
                break
        return chunks

    def _chunk_payload(self, file_path: str, line_start: int, line_end: int, qualified_name: str | None, chunk_type: str, content: str) -> dict[str, Any]:
        raw = f'{file_path}:{line_start}:{line_end}:{qualified_name or chunk_type}'
        chunk_id = hashlib.sha1(raw.encode('utf-8')).hexdigest()
        title = qualified_name or f'{file_path}:{line_start}-{line_end}'
        return {
            'chunk_id': chunk_id,
            'file_path': file_path,
            'line_start': line_start,
            'line_end': line_end,
            'qualified_name': qualified_name,
            'chunk_type': chunk_type,
            'title': title,
            'content': content,
        }


class TextIndexBaseline:
    def __init__(self, config: BaselineConfig) -> None:
        self.config = config
        self.chunker = BaselineChunker(config)
        self.index_dir = Path(config.state_dir) / 'whoosh'
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.meta_path = Path(config.state_dir) / 'whoosh_meta.json'

    def ensure_index(self) -> dict[str, Any]:
        chunks = self.chunker.build_chunks()
        schema = Schema(
            chunk_id=ID(stored=True, unique=True),
            file_path=TEXT(stored=True),
            qualified_name=TEXT(stored=True),
            title=TEXT(stored=True),
            content=TEXT(stored=True),
            chunk_type=ID(stored=True),
            line_start=NUMERIC(stored=True),
            line_end=NUMERIC(stored=True),
        )
        if index.exists_in(self.index_dir):
            for item in self.index_dir.iterdir():
                item.unlink()
        idx = index.create_in(self.index_dir, schema)
        writer = idx.writer()
        for chunk in chunks:
            writer.update_document(**chunk)
        writer.commit(optimize=True)
        meta = {'profile': self.config.profile, 'chunk_count': len(chunks), 'file_count': len({item['file_path'] for item in chunks})}
        self.meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
        return meta

    def info(self) -> dict[str, Any]:
        if not self.meta_path.exists():
            return self.ensure_index()
        return json.loads(self.meta_path.read_text(encoding='utf-8'))

    def search(self, query: str, max_results: int = 5) -> dict[str, Any]:
        self.ensure_index()
        idx = index.open_dir(self.index_dir)
        parser = MultifieldParser(['qualified_name', 'title', 'file_path', 'content'], schema=idx.schema)
        q = parser.parse(query)
        items = []
        with idx.searcher() as searcher:
            results = searcher.search(q, limit=max_results)
            for hit in results:
                items.append({
                    'qualified_name': hit.get('qualified_name') or hit['title'],
                    'file_path': hit['file_path'],
                    'line_start': hit['line_start'],
                    'line_end': hit['line_end'],
                    'snippet': hit['content'][:400],
                    'score': float(hit.score),
                })
        return {'items': items, 'query': query, 'index_type': 'whoosh_text'}


class SemanticIndexBaseline:
    def __init__(self, config: BaselineConfig) -> None:
        self.config = config
        self.chunker = BaselineChunker(config)
        self.state_path = Path(config.state_dir)
        self.state_path.mkdir(parents=True, exist_ok=True)
        self.index_path = self.state_path / 'faiss.index'
        self.meta_path = self.state_path / 'faiss_meta.json'

    def ensure_index(self) -> dict[str, Any]:
        chunks = self.chunker.build_chunks()
        vectors = np.array([self._embed(chunk['title'] + '\n' + chunk['content']) for chunk in chunks], dtype='float32')
        faiss.normalize_L2(vectors)
        idx = faiss.IndexFlatIP(self.config.embedding_dim)
        idx.add(vectors)
        faiss.write_index(idx, str(self.index_path))
        self.meta_path.write_text(json.dumps({'profile': self.config.profile, 'chunks': chunks}, ensure_ascii=False), encoding='utf-8')
        return {'profile': self.config.profile, 'chunk_count': len(chunks), 'file_count': len({item['file_path'] for item in chunks})}

    def info(self) -> dict[str, Any]:
        if not self.meta_path.exists() or not self.index_path.exists():
            return self.ensure_index()
        payload = json.loads(self.meta_path.read_text(encoding='utf-8'))
        chunks = payload.get('chunks', [])
        return {'profile': payload.get('profile', self.config.profile), 'chunk_count': len(chunks), 'file_count': len({item['file_path'] for item in chunks})}

    def search(self, query: str, max_results: int = 5) -> dict[str, Any]:
        self.ensure_index()
        idx = faiss.read_index(str(self.index_path))
        payload = json.loads(self.meta_path.read_text(encoding='utf-8'))
        chunks = payload['chunks']
        vector = np.array([self._embed(query)], dtype='float32')
        faiss.normalize_L2(vector)
        scores, indices = idx.search(vector, max_results)
        items = []
        for score, index_id in zip(scores[0], indices[0]):
            if index_id < 0:
                continue
            chunk = chunks[index_id]
            items.append({
                'qualified_name': chunk.get('qualified_name') or chunk['title'],
                'file_path': chunk['file_path'],
                'line_start': chunk['line_start'],
                'line_end': chunk['line_end'],
                'snippet': chunk['content'][:400],
                'score': float(score),
            })
        return {'items': items, 'query': query, 'index_type': 'faiss_semantic'}

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.config.embedding_dim
        for token in text.split():
            index = abs(hash(token)) % self.config.embedding_dim
            vector[index] += 1.0
        norm = sum(item * item for item in vector) ** 0.5
        if norm:
            vector = [item / norm for item in vector]
        return vector
