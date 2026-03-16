from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from extractors.cpp.compile_db import CompileCommand

_INCLUDE_RE = re.compile(r'^\s*#\s*include\s+([<\"])([^>\"]+)[>\"]')
_INCLUDE_FLAG_WITH_VALUE = {'-I', '-isystem', '-iquote'}


def scan_include_dependencies(
    repo_root: str,
    file_path: str,
    source: str,
    command: CompileCommand | None = None,
    src_module: str | None = None,
) -> list[dict[str, Any]]:
    root = Path(repo_root).resolve()
    file_abs = (root / file_path).resolve()
    include_dirs = _include_dirs(root, file_abs, command)
    src_module = src_module or _module_name_from_path(file_path)
    deps: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_line in source.splitlines():
        match = _INCLUDE_RE.match(raw_line.strip())
        if not match:
            continue
        bracket, include_name = match.groups()
        resolved = _resolve_include(root, include_dirs, include_name, prefer_local=(bracket == '"'))
        dst_module = _module_name_from_path(resolved) if resolved else _module_name_from_include(include_name)
        key = f'{src_module}->{dst_module}'
        if key in seen:
            continue
        seen.add(key)
        deps.append(
            {
                'src_module': src_module,
                'dst_module': dst_module,
                'edge_kind': 'include',
                'confidence': 1.0 if resolved else 0.4,
                'condition_tag': 'unconditional',
                'include_name': include_name,
                'resolved_path': resolved,
            }
        )
    return deps


def _include_dirs(root: Path, file_abs: Path, command: CompileCommand | None) -> list[Path]:
    dirs = [file_abs.parent, root]
    if not command:
        return dirs
    args = list(command.arguments)
    if args:
        args = args[1:] if not Path(args[0]).name in {'ccache', 'sccache', 'distcc'} else args[2:]
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in _INCLUDE_FLAG_WITH_VALUE and index + 1 < len(args):
            dirs.append((Path(command.directory) / args[index + 1]).resolve())
            index += 2
            continue
        if arg.startswith('-I') and len(arg) > 2:
            dirs.append((Path(command.directory) / arg[2:]).resolve())
        elif arg.startswith('-isystem') and len(arg) > len('-isystem'):
            dirs.append((Path(command.directory) / arg[len('-isystem'):]).resolve())
        elif arg.startswith('-iquote') and len(arg) > len('-iquote'):
            dirs.append((Path(command.directory) / arg[len('-iquote'):]).resolve())
        index += 1
    unique: list[Path] = []
    seen = set()
    for item in dirs:
        key = item.as_posix()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _resolve_include(root: Path, include_dirs: list[Path], include_name: str, prefer_local: bool) -> str | None:
    search_dirs = include_dirs if prefer_local else include_dirs[1:]
    for base in search_dirs:
        candidate = (base / include_name).resolve()
        if candidate.exists() and candidate.is_file():
            try:
                return candidate.relative_to(root).as_posix()
            except ValueError:
                return None
    return None


def _module_name_from_include(include_name: str) -> str:
    path = Path(include_name)
    without_suffix = include_name[:-len(path.suffix)] if path.suffix else include_name
    return without_suffix.replace('/', '.').replace('\\', '.')


def _module_name_from_path(file_path: str) -> str:
    path = Path(file_path)
    without_suffix = file_path[:-len(path.suffix)] if path.suffix else file_path
    return without_suffix.replace('/', '.').replace('\\', '.')
