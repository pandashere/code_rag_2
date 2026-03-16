from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from extractors.base import BaseExtractor
from extractors.cpp.aliases import attach_source_header_aliases
from extractors.cpp.callscan import build_call_edges
from extractors.cpp.graph_enrich import add_alias_edges, add_hierarchy_and_override_edges, add_include_module_nodes_and_edges
from extractors.cpp.include_resolver import scan_include_dependencies
from extractors.id_utils import stable_chunk_id, stable_symbol_id
from extractors.models import ExtractResult
from extractors.python.models import ChunkRecord
from indexing.chunking.treesitter_chunker import TreeSitterChunker

_INCLUDE_RE = re.compile(r'^\s*#\s*include\s+[<\"]([^>\"]+)[>\"]')
_NAMESPACE_RE = re.compile(r'^\s*namespace\s+([A-Za-z_][\w]*)\s*\{')
_TYPE_RE = re.compile(r'^\s*(class|struct|enum(?:\s+class)?)\s+([A-Za-z_][\w]*)\s*(?:\:\s*([^\{]+))?\s*\{?')
_FUNC_RE = re.compile(
    r'^(?:template\s*<[^;\{]+>\s*)?'
    r'(?:inline\s+|static\s+|virtual\s+|constexpr\s+|consteval\s+|constinit\s+|friend\s+|extern\s+)*'
    r'(?:[A-Za-z_][\w:<>,~\*&\s]*?)\s+([A-Za-z_~][\w:~]*)\s*\(([^;\{\)]*(?:\)[^;\{\)]*)?)\)'
    r'(?:\s*(?:const|noexcept|override|final))*\s*(?:\{|;).*$'
)


@dataclass
class _OpenScope:
    kind: str
    name: str
    qualpath: str
    symbol_id: str
    depth: int
    line_start: int


class CppFallbackExtractor(BaseExtractor):
    def __init__(self, repo_id: str) -> None:
        self.repo_id = repo_id
        self.chunker = TreeSitterChunker()

    def extract(self, file_path: str, content: bytes, **kwargs) -> ExtractResult:
        language = _language_from_suffix(file_path)
        source = content.decode('utf-8', errors='ignore')
        module_name = _module_name_from_path(file_path)
        content_hash = hashlib.sha256(content).hexdigest()
        symbols, graph_nodes, graph_edges, module_deps = self._extract_symbols(file_path, module_name, language, source, repo_root=kwargs.get('repo_root'), compile_command=kwargs.get('compile_command'))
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
            chunks=chunks,
            module_dependencies=module_deps,
            warnings=['cpp_fallback_extractor'],
            raw={'limitation': 'fallback_cpp_extractor', 'symbol_count': len(symbols)},
        )

    def _extract_symbols(
        self,
        file_path: str,
        module_name: str,
        language: str,
        source: str,
        repo_root: str | None = None,
        compile_command: Any | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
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
            {
                'type': 'DEFINES',
                'source': file_node_id,
                'target': module_symbol_id,
                'properties': {'version_hash': source_hash},
            }
        ]
        symbols: list[dict[str, Any]] = []
        module_deps: list[dict[str, Any]] = []
        scopes: list[_OpenScope] = []
        brace_depth = 0
        statement_lines: list[str] = []
        statement_start = 0
        paren_balance = 0
        symbol_by_qn: dict[str, dict[str, Any]] = {}

        def current_scope_parts() -> list[str]:
            return [scope.name for scope in scopes if scope.kind in {'namespace', 'class', 'struct'}]

        def push_scope(kind: str, name: str, qualpath: str, symbol_id: str, line_start: int, opens: int) -> None:
            scopes.append(_OpenScope(kind=kind, name=name, qualpath=qualpath, symbol_id=symbol_id, depth=brace_depth + opens, line_start=line_start))

        def add_symbol(symbol: dict[str, Any], parent_symbol_id: str) -> None:
            graph_nodes.append(symbol)
            graph_edges.append(
                {
                    'type': 'CONTAINS',
                    'source': parent_symbol_id,
                    'target': symbol['symbol_id'],
                    'properties': {'order': len(graph_edges)},
                }
            )
            symbols.append(symbol)
            symbol_by_qn[symbol['qualified_name']] = symbol

        def ensure_class_placeholder(parent_parts: list[str], line_no: int) -> str:
            parent_id = module_symbol_id
            built_parts: list[str] = []
            for part in parent_parts:
                built_parts.append(part)
                qualpath = '.'.join(built_parts)
                qualified_name = f"{module_name}.{qualpath}"
                existing = symbol_by_qn.get(qualified_name)
                if existing:
                    parent_id = existing['symbol_id']
                    continue
                placeholder_id = stable_symbol_id(self.repo_id, module_name, qualpath, 'class')
                placeholder = _symbol_node(
                    self.repo_id,
                    file_path,
                    module_name,
                    placeholder_id,
                    'class',
                    part,
                    qualpath,
                    line_no,
                    line_no,
                    f'class {part}',
                    language,
                    metadata={'language': language, 'source_kind': 'placeholder', 'generated_placeholder': True},
                )
                add_symbol(placeholder, parent_id)
                parent_id = placeholder_id
            return parent_id

        def maybe_emit_statement(statement: str, line_start: int, line_end: int) -> None:
            normalized = ' '.join(part.strip() for part in statement.splitlines() if part.strip())
            if not normalized:
                return
            include_match = _INCLUDE_RE.match(normalized)
            if include_match:
                module_deps.append(
                    {
                        'src_module': module_name,
                        'dst_module': include_match.group(1),
                        'edge_kind': 'include',
                        'confidence': 1.0,
                        'condition_tag': 'unconditional',
                    }
                )
                return

            namespace_match = _NAMESPACE_RE.match(normalized)
            if namespace_match:
                name = namespace_match.group(1)
                qualpath = '.'.join([*current_scope_parts(), name]) if current_scope_parts() else name
                symbol_id = stable_symbol_id(self.repo_id, module_name, qualpath, 'namespace')
                symbol = _symbol_node(
                    self.repo_id,
                    file_path,
                    module_name,
                    symbol_id,
                    'namespace',
                    name,
                    qualpath,
                    line_start,
                    line_end,
                    f'namespace {name}',
                    language,
                )
                add_symbol(symbol, scopes[-1].symbol_id if scopes else module_symbol_id)
                if '{' in normalized:
                    push_scope('namespace', name, qualpath, symbol_id, line_start, normalized.count('{'))
                return

            type_match = _TYPE_RE.match(normalized)
            if type_match and ';' not in normalized.split('{', 1)[0]:
                kind_raw, name, bases_raw = type_match.groups()
                kind = 'enum' if kind_raw.startswith('enum') else kind_raw
                qualpath = '.'.join([*current_scope_parts(), name]) if current_scope_parts() else name
                symbol_id = stable_symbol_id(self.repo_id, module_name, qualpath, kind)
                metadata = {'language': language, 'source_kind': 'definition' if '{' in normalized else 'declaration'}
                base_names: list[str] = []
                if bases_raw:
                    base_names = [part.strip().split()[-1] for part in bases_raw.split(',') if part.strip()]
                    metadata['bases'] = base_names
                symbol = _symbol_node(
                    self.repo_id,
                    file_path,
                    module_name,
                    symbol_id,
                    kind,
                    name,
                    qualpath,
                    line_start,
                    line_end,
                    normalized.rstrip('{').strip(),
                    language,
                    metadata=metadata,
                )
                add_symbol(symbol, scopes[-1].symbol_id if scopes else module_symbol_id)
                for base_name in base_names:
                    target = _resolve_base_symbol(module_name, current_scope_parts(), base_name, symbol_by_qn)
                    if target:
                        graph_edges.append(
                            {
                                'type': 'INHERITS',
                                'source': symbol_id,
                                'target': target['symbol_id'],
                                'properties': {'confidence': 0.8},
                            }
                        )
                if '{' in normalized:
                    push_scope(kind, name, qualpath, symbol_id, line_start, normalized.count('{'))
                return

            func_match = _FUNC_RE.match(normalized)
            if func_match:
                raw_name = func_match.group(1)
                name_parts = raw_name.split('::')
                name = name_parts[-1]
                owner_parts = name_parts[:-1]
                namespace_parts = [scope.name for scope in scopes if scope.kind == 'namespace']
                parent_parts = [*namespace_parts, *owner_parts] if owner_parts else current_scope_parts()
                qualpath = '.'.join([*parent_parts, name]) if parent_parts else name
                kind = 'method' if owner_parts or any(scope.kind in {'class', 'struct'} for scope in scopes) else 'function'
                symbol_id = stable_symbol_id(self.repo_id, module_name, qualpath, kind)
                symbol = _symbol_node(
                    self.repo_id,
                    file_path,
                    module_name,
                    symbol_id,
                    kind,
                    name,
                    qualpath,
                    line_start,
                    line_end,
                    normalized.rstrip('{').strip(),
                    language,
                    metadata={'language': language, 'limitation': 'fallback_cpp_extractor', 'source_kind': 'definition' if '{' in normalized else 'declaration'},
                )
                if kind == 'method':
                    symbol['is_method'] = True
                parent_id = module_symbol_id
                if parent_parts:
                    parent_id = ensure_class_placeholder(parent_parts, line_start)
                elif scopes:
                    parent_id = scopes[-1].symbol_id
                add_symbol(symbol, parent_id)
                if '{' in normalized:
                    push_scope(kind, name, qualpath, symbol_id, line_start, normalized.count('{'))
                return

        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith('#'):
                if stripped.startswith('#include'):
                    maybe_emit_statement(line, line_no, line_no)
                continue
            if statement_start == 0 and stripped and not stripped.startswith('}'):
                statement_start = line_no
            if statement_start:
                statement_lines.append(line)
                paren_balance += line.count('(') - line.count(')')
                ends_statement = paren_balance <= 0 and (';' in line or '{' in line)
                if ends_statement:
                    maybe_emit_statement('\n'.join(statement_lines), statement_start, line_no)
                    statement_lines = []
                    statement_start = 0
                    paren_balance = 0
            opens = line.count('{')
            closes = line.count('}')
            brace_depth += opens - closes
            while scopes and brace_depth < scopes[-1].depth:
                closing = scopes.pop()
                for node in graph_nodes:
                    if node.get('id') == closing.symbol_id and node.get('line_end', closing.line_start) <= closing.line_start:
                        node['line_end'] = line_no
                        break

        module_deps = scan_include_dependencies(repo_root, file_path, source, compile_command, src_module=module_name) if repo_root else module_deps
        add_include_module_nodes_and_edges(self.repo_id, module_name, language, graph_nodes, graph_edges, module_deps)
        graph_symbols = [node for node in graph_nodes if 'Symbol' in node.get('labels', [])]
        attach_source_header_aliases(file_path, module_name, module_deps, graph_symbols)
        add_alias_edges(self.repo_id, graph_symbols, graph_edges)
        add_hierarchy_and_override_edges(module_name, graph_symbols, graph_edges)
        graph_edges.extend(build_call_edges(module_name, source, graph_symbols))
        return symbols, graph_nodes, graph_edges, module_deps

    def _build_chunks(self, file_path: str, language: str, source: str, symbols: list[dict[str, Any]]) -> list[ChunkRecord]:
        lines = source.splitlines()
        chunks: list[ChunkRecord] = []
        ordered = [item for item in symbols if item.get('kind') != 'namespace']
        for index, symbol in enumerate(ordered):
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
                    version_hash=symbol.get('version_hash', 'fallback'),
                    extractor_kind='cpp_fallback',
                    chunk_mode='symbol',
                    parent_symbol_id=None,
                    subchunk_index=0,
                    subchunk_count=1,
                )
            )
        return chunks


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


def _symbol_node(
    repo_id: str,
    file_path: str,
    module_name: str,
    symbol_id: str,
    kind: str,
    name: str,
    qualpath: str,
    line_start: int,
    line_end: int,
    signature: str,
    language: str,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    labels = ['Symbol']
    if kind in {'class', 'struct'}:
        labels.append('Class')
    if kind in {'function', 'method'}:
        labels.append('Function')
    return {
        'id': symbol_id,
        'labels': labels,
        'repo_id': repo_id,
        'file_path': file_path,
        'module_name': module_name,
        'symbol_id': symbol_id,
        'kind': kind,
        'name': name,
        'qualpath': qualpath,
        'qualified_name': f'{module_name}.{qualpath}',
        'line_start': line_start,
        'line_end': line_end,
        'signature': signature,
        'version_hash': hashlib.sha1(f'{kind}:{module_name}:{qualpath}:{signature}'.encode('utf-8')).hexdigest(),
        'metadata': metadata or {'language': language},
    }


def _resolve_base_symbol(
    module_name: str,
    scope_parts: list[str],
    base_name: str,
    symbol_by_qn: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    candidates = []
    if '::' in base_name:
        candidates.append(f"{module_name}.{base_name.replace('::', '.')}")
    if scope_parts:
        for idx in range(len(scope_parts), -1, -1):
            prefix = '.'.join(scope_parts[:idx])
            if prefix:
                candidates.append(f"{module_name}.{prefix}.{base_name}")
    candidates.append(f"{module_name}.{base_name}")
    for candidate in candidates:
        if candidate in symbol_by_qn:
            return symbol_by_qn[candidate]
    return None
