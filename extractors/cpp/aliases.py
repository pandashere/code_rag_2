from __future__ import annotations

from pathlib import Path
from typing import Any


def attach_source_header_aliases(file_path: str, module_name: str, module_dependencies: list[dict[str, Any]], symbols: list[dict[str, Any]]) -> None:
    suffix = Path(file_path).suffix.lower()
    if suffix not in {'.c', '.cc', '.cpp', '.cxx', '.c++'}:
        return
    stem = Path(file_path).stem
    header_modules = []
    for dep in module_dependencies:
        if dep.get('edge_kind') != 'include':
            continue
        resolved_path = dep.get('resolved_path') or ''
        dep_stem = Path(str(resolved_path or dep.get('include_name') or dep.get('dst_module') or '')).stem
        if dep_stem == stem and dep.get('dst_module'):
            header_modules.append(str(dep['dst_module']))
    header_modules = list(dict.fromkeys(header_modules))
    if not header_modules:
        return
    for symbol in symbols:
        if symbol.get('kind') in {'module', 'namespace'}:
            continue
        qualpath = symbol.get('qualpath') or ''
        aliases = [f'{header_module}.{qualpath}' for header_module in header_modules if qualpath]
        if not aliases:
            continue
        metadata = dict(symbol.get('metadata') or {})
        existing = list(metadata.get('alias_qualified_names') or [])
        metadata['alias_qualified_names'] = sorted(set(existing + aliases))
        symbol['metadata'] = metadata
