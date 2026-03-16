from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from extractors.cpp.aliases import attach_source_header_aliases
from extractors.cpp.callscan import build_call_edges
from extractors.cpp.graph_enrich import add_alias_edges, add_hierarchy_and_override_edges, add_include_module_nodes_and_edges
from extractors.cpp.include_resolver import scan_include_dependencies
from extractors.id_utils import stable_chunk_id, stable_symbol_id
from extractors.models import ExtractResult
from extractors.python.models import ChunkRecord
from indexing.chunking.treesitter_chunker import TreeSitterChunker

_SYMBOL_KINDS = {
    'NamespaceDecl': 'namespace',
    'CXXRecordDecl': 'class',
    'RecordDecl': 'struct',
    'EnumDecl': 'enum',
    'FunctionDecl': 'function',
    'CXXMethodDecl': 'method',
    'CXXConstructorDecl': 'method',
    'CXXDestructorDecl': 'method',
    'FieldDecl': 'field',
}


class ClangAstExtractor:
    def __init__(self, repo_id: str) -> None:
        self.repo_id = repo_id
        self.chunker = TreeSitterChunker()

    def extract(self, file_path: str, content: bytes, ast_payload: dict[str, Any], *, repo_root: str | None = None, compile_command: Any | None = None) -> ExtractResult:
        language = _language_from_suffix(file_path)
        source = content.decode('utf-8', errors='ignore')
        module_name = _module_name_from_path(file_path)
        content_hash = hashlib.sha256(content).hexdigest()
        symbols, graph_nodes, graph_edges = self._walk(file_path, module_name, language, source, ast_payload)
        module_deps = scan_include_dependencies(repo_root, file_path, source, compile_command, src_module=module_name) if repo_root else []
        add_include_module_nodes_and_edges(self.repo_id, module_name, language, graph_nodes, graph_edges, module_deps)
        attach_source_header_aliases(file_path, module_name, module_deps, symbols)
        chunks = self._build_chunks(file_path, language, source, symbols)
        if not chunks:
            chunks = self.chunker.chunk(self.repo_id, file_path, language, source)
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
            module_dependencies=module_deps,
            chunks=chunks,
            warnings=['cpp_clang_ast'],
            raw={'extractor_kind': 'cpp_clang_ast', 'symbol_count': len(symbols)},
        )

    def _walk(self, file_path: str, module_name: str, language: str, source: str, ast_payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        lines = source.splitlines()
        file_node_id = f'file:{self.repo_id}:{file_path}'
        module_symbol_id = stable_symbol_id(self.repo_id, module_name, module_name, 'module')
        source_hash = hashlib.sha1(source.encode('utf-8')).hexdigest()
        graph_nodes: list[dict[str, Any]] = [
            {
                'id': file_node_id,
                'labels': ['File'],
                'repo_id': self.repo_id,
                'file_path': file_path,
                'module_name': module_name,
                'language': language,
            },
            {
                'id': module_symbol_id,
                'labels': ['Symbol'],
                'repo_id': self.repo_id,
                'file_path': file_path,
                'module_name': module_name,
                'symbol_id': module_symbol_id,
                'kind': 'module',
                'name': module_name.split('.')[-1],
                'qualpath': module_name,
                'qualified_name': module_name,
                'line_start': 1,
                'line_end': max(len(lines), 1),
                'signature': module_name,
                'version_hash': source_hash,
                'metadata': {'language': language},
            },
        ]
        graph_edges: list[dict[str, Any]] = [
            {'type': 'DEFINES', 'source': file_node_id, 'target': module_symbol_id, 'properties': {'version_hash': source_hash}},
        ]
        symbols: list[dict[str, Any]] = []

        def visit(node: dict[str, Any], scope_parts: list[str], parent_symbol_id: str) -> None:
            kind = _SYMBOL_KINDS.get(node.get('kind'))
            symbol_id = None
            current_parts = list(scope_parts)
            next_parent = parent_symbol_id
            if kind:
                if node.get('isImplicit'):
                    pass
                else:
                    name = node.get('name') or ''
                    if name:
                        if kind == 'method' and name in {'operator=', 'operator()', 'operator[]'}:
                            display_name = name
                        else:
                            display_name = name
                        qualpath = '.'.join([*scope_parts, display_name]) if scope_parts else display_name
                        line_start, line_end = _node_lines(node)
                        signature = name
                        if node.get('type') and isinstance(node['type'], dict):
                            signature = node['type'].get('qualType') or name
                        symbol_id = stable_symbol_id(self.repo_id, module_name, qualpath, kind)
                        source_kind = 'definition' if node.get('isThisDeclarationADefinition', False) or node.get('storageClass') == 'extern' or node.get('tagUsed') in {'class', 'struct'} else 'declaration'
                        symbol = {
                            'id': symbol_id,
                            'labels': ['Symbol'],
                            'repo_id': self.repo_id,
                            'file_path': file_path,
                            'module_name': module_name,
                            'symbol_id': symbol_id,
                            'kind': kind,
                            'name': display_name,
                            'qualpath': qualpath,
                            'qualified_name': f'{module_name}.{qualpath}',
                            'line_start': line_start,
                            'line_end': line_end,
                            'signature': signature,
                            'version_hash': hashlib.sha1(f"{kind}:{qualpath}:{signature}".encode('utf-8')).hexdigest(),
                            'metadata': {'language': language, 'extractor': 'clang_ast', 'source_kind': source_kind},
                        }
                        if kind in {'class', 'struct'}:
                            symbol['labels'].append('Class')
                        if kind in {'function', 'method'}:
                            symbol['labels'].append('Function')
                        if kind == 'method':
                            symbol['is_method'] = True
                        graph_nodes.append(symbol)
                        graph_edges.append({'type': 'CONTAINS', 'source': parent_symbol_id, 'target': symbol_id, 'properties': {'order': len(graph_edges)}})
                        symbols.append(symbol)
                        next_parent = symbol_id
                        if kind in {'namespace', 'class', 'struct'}:
                            current_parts = [*scope_parts, display_name]
            for child in node.get('inner', []) or []:
                if isinstance(child, dict) and _node_file(child) in {None, file_path, Path(file_path).name}:
                    visit(child, current_parts, next_parent)

        for child in ast_payload.get('inner', []) or []:
            if isinstance(child, dict) and _node_file(child) in {None, file_path, Path(file_path).name}:
                visit(child, [], module_symbol_id)
        # include graph is added at extract() level from source + compile command
        add_hierarchy_and_override_edges(module_name, symbols, graph_edges)
        graph_edges.extend(build_call_edges(module_name, source, symbols))
        return symbols, graph_nodes, graph_edges

    def _build_chunks(self, file_path: str, language: str, source: str, symbols: list[dict[str, Any]]) -> list[ChunkRecord]:
        lines = source.splitlines()
        chunks: list[ChunkRecord] = []
        for index, symbol in enumerate(symbols):
            start = max(int(symbol.get('line_start', 1)), 1)
            end = max(int(symbol.get('line_end', start)), start)
            content = '\n'.join(lines[start - 1:end]).strip() or symbol.get('signature') or symbol.get('qualified_name') or ''
            if not content:
                continue
            combined = f"{symbol['qualified_name']}\n{content}"
            chunks.append(
                ChunkRecord(
                    chunk_id=stable_chunk_id(self.repo_id, language, symbol['qualified_name'], symbol['kind'], index),
                    repo_id=self.repo_id,
                    language=language,
                    file_path=file_path,
                    chunk_type=symbol['kind'],
                    symbol_id=symbol['symbol_id'],
                    qualified_name=symbol['qualified_name'],
                    line_start=start,
                    line_end=end,
                    content=content,
                    semantic_text=combined,
                    lexical_text=combined,
                    version_hash=symbol.get('version_hash', 'clang'),
                    extractor_kind='cpp_clang_ast',
                    chunk_mode='symbol',
                    parent_symbol_id=None,
                    subchunk_index=0,
                    subchunk_count=1,
                )
            )
        return chunks


def _node_file(node: dict[str, Any]) -> str | None:
    for key in ('loc', 'range'):
        payload = node.get(key)
        if isinstance(payload, dict):
            if key == 'range':
                begin = payload.get('begin')
                if isinstance(begin, dict) and begin.get('file'):
                    return str(begin.get('file'))
            if payload.get('file'):
                return str(payload.get('file'))
    return None


def _node_lines(node: dict[str, Any]) -> tuple[int, int]:
    line = None
    end_line = None
    loc = node.get('loc')
    if isinstance(loc, dict):
        line = loc.get('line')
    range_payload = node.get('range')
    if isinstance(range_payload, dict):
        begin = range_payload.get('begin')
        end = range_payload.get('end')
        if isinstance(begin, dict):
            line = begin.get('line', line)
        if isinstance(end, dict):
            end_line = end.get('line')
    start = int(line or 1)
    finish = int(end_line or start)
    return start, max(start, finish)


def _language_from_suffix(file_path: str) -> str:
    suffix = Path(file_path).suffix.lower()
    if suffix in {'.c', '.h'}:
        return 'c'
    return 'cpp'


def _module_name_from_path(file_path: str) -> str:
    path = Path(file_path)
    without_suffix = path.as_posix()
    if path.suffix:
        without_suffix = without_suffix[: -len(path.suffix)]
    return without_suffix.replace('/', '.')
