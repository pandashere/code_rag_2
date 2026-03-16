from __future__ import annotations

import ast
import hashlib
import io
import tokenize
from pathlib import Path


def sha1_text(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def normalize_path(path: str) -> str:
    return Path(path).as_posix()


def detect_and_decode(content: bytes) -> str:
    encoding, _ = tokenize.detect_encoding(io.BytesIO(content).readline)
    return content.decode(encoding)


def parse_python_source(source: str) -> ast.AST:
    return ast.parse(source, type_comments=True)


def module_name_from_path(file_path: str, package_roots: list[str] | None = None) -> str:
    path = normalize_path(file_path)
    parts = Path(path).parts
    if package_roots:
        normalized_roots = [normalize_path(root).strip("/") for root in package_roots]
        for root in normalized_roots:
            if path.startswith(root.rstrip("/") + "/"):
                trimmed = path[len(root.rstrip("/") + "/") :]
                parts = Path(trimmed).parts
                break
    if parts and parts[-1] == "__init__.py":
        parts = parts[:-1]
    else:
        parts = (*parts[:-1], Path(parts[-1]).stem)
    return ".".join(part for part in parts if part and part != ".")


def decorator_aware_lineno(node: ast.AST) -> int:
    decorators = getattr(node, "decorator_list", None) or []
    if decorators:
        return min(getattr(item, "lineno", getattr(node, "lineno", 1)) for item in decorators)
    return getattr(node, "lineno", 1)


def extract_source_segment(source: str, node: ast.AST) -> str:
    segment = ast.get_source_segment(source, node, padded=True)
    if segment is not None:
        return segment
    line_start = decorator_aware_lineno(node)
    line_end = getattr(node, "end_lineno", line_start)
    lines = source.splitlines()
    return "\n".join(lines[line_start - 1 : line_end])
