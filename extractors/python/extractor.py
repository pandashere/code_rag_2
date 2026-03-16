from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from extractors.base import BaseExtractor
from extractors.python.imports import collect_imports, resolve_imports
from extractors.models import ExtractResult
from extractors.python.models import SymbolRecord
from extractors.python.parser import detect_and_decode, module_name_from_path, parse_python_source, sha256_bytes
from extractors.python.resolver import resolve_semantics
from extractors.python.scopes import ScopeBuilder
from extractors.python.symbols import collect_definitions, symbol_to_graph_node
from indexing.chunking.python_chunker import build_python_chunks


class PythonExtractor(BaseExtractor):
    def __init__(self, repo_id: str, repo_root: str, package_roots: list[str] | None = None) -> None:
        self.repo_id = repo_id
        self.repo_root = repo_root
        self.package_roots = package_roots or []

    def preextract(self, file_path: str, content: bytes) -> dict[str, Any]:
        content_hash = sha256_bytes(content)
        size_bytes = len(content)
        try:
            source = detect_and_decode(content)
        except Exception as exc:
            return {
                "file_path": file_path,
                "module_name": None,
                "language": "python",
                "content_hash": content_hash,
                "size_bytes": size_bytes,
                "parse_status": "encoding_error",
                "parse_error": str(exc),
                "active_version": "",
            }
        module_name = module_name_from_path(file_path, self.package_roots)
        try:
            tree = parse_python_source(source)
        except SyntaxError as exc:
            return {
                "file_path": file_path,
                "module_name": module_name,
                "language": "python",
                "content_hash": content_hash,
                "size_bytes": size_bytes,
                "parse_status": "syntax_error",
                "parse_error": str(exc),
                "active_version": "",
                "source": source,
            }
        scope_frames = ScopeBuilder().build(tree)
        definitions = collect_definitions(self.repo_id, file_path, module_name, tree, source)
        imports = collect_imports(tree, module_name, is_package_init=file_path.endswith("__init__.py"))
        return {
            "file_path": file_path,
            "module_name": module_name,
            "language": "python",
            "content_hash": content_hash,
            "size_bytes": size_bytes,
            "parse_status": "ok",
            "parse_error": None,
            "active_version": "",
            "source": source,
            "tree": tree,
            "scope_frames": scope_frames,
            "definitions": definitions,
            "imports": imports,
        }

    def extract_from_preextract(self, pre: dict[str, Any], repo_context: dict[str, Any]) -> ExtractResult:
        if pre["parse_status"] != "ok":
            return ExtractResult(
                file_path=pre["file_path"],
                module_name=pre.get("module_name"),
                language="python",
                content_hash=pre["content_hash"],
                size_bytes=pre["size_bytes"],
                parse_status=pre["parse_status"],
                parse_error=pre.get("parse_error"),
                active_version="",
                warnings=[pre.get("parse_error") or pre["parse_status"]],
            )
        imports_payload = resolve_imports(
            pre["imports"],
            repo_context["modules"],
            repo_context["module_exports"],
            repo_context["registry_lookup"],
        )
        definitions = pre["definitions"]
        definitions["module_symbol"].exports = self._resolve_exports(definitions["symbols"], imports_payload)
        definitions["module_symbol"].version_hash = hashlib.sha1(
            json.dumps(
                {
                    "exports": definitions["module_symbol"].exports,
                    "symbols": sorted(symbol.version_hash for symbol in definitions["symbols"] if symbol.kind != "module"),
                },
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        semantics = resolve_semantics(
            repo_id=self.repo_id,
            repo_root=self.repo_root,
            file_path=pre["file_path"],
            module_name=pre["module_name"],
            tree=pre["tree"],
            definitions=definitions,
            scope_frames=pre["scope_frames"],
            imports_payload=imports_payload,
            repo_context=repo_context,
        )
        chunks = build_python_chunks(definitions["symbols"], imports_payload["imports"])
        active_version = self._compute_active_version(definitions["symbols"], definitions["module_symbol"].exports)
        file_node = {
            "id": f"file:{self.repo_id}:{pre['file_path']}",
            "labels": ["File"],
            "repo_id": self.repo_id,
            "file_path": pre["file_path"],
            "path": pre["file_path"],
            "language": "python",
            "content_hash": pre["content_hash"],
            "active_version": active_version,
        }
        module_node = {
            "id": f"module:{self.repo_id}:{pre['module_name']}",
            "labels": ["Module"],
            "repo_id": self.repo_id,
            "file_path": pre["file_path"],
            "module_name": pre["module_name"],
            "path": pre["file_path"],
            "active_version": active_version,
        }
        graph_nodes = [file_node, module_node]
        graph_nodes.extend(symbol_to_graph_node(symbol) for symbol in definitions["symbols"])
        graph_nodes.extend(semantics["graph_nodes"])
        graph_edges = [
            {
                "type": "DEFINES",
                "source": file_node["id"],
                "target": module_node["id"],
                "properties": {"version_hash": active_version},
            }
        ]
        for symbol in definitions["symbols"]:
            if symbol.kind == "module":
                continue
            if symbol.parent_symbol_id == definitions["module_symbol"].symbol_id:
                graph_edges.append(
                    {
                        "type": "DEFINES",
                        "source": file_node["id"],
                        "target": symbol.symbol_id,
                        "properties": {"version_hash": symbol.version_hash},
                    }
                )
                graph_edges.append(
                    {
                        "type": "CONTAINS",
                        "source": module_node["id"],
                        "target": symbol.symbol_id,
                        "properties": {"order": symbol.line_start},
                    }
                )
            elif symbol.parent_symbol_id:
                graph_edges.append(
                    {
                        "type": "CONTAINS",
                        "source": symbol.parent_symbol_id,
                        "target": symbol.symbol_id,
                        "properties": {"order": symbol.line_start},
                    }
                )
        for export_name in definitions["module_symbol"].exports:
            target = repo_context["modules"][pre["module_name"]]["symbols_by_name"].get(export_name, [])
            target_id = target[0].symbol_id if target else None
            if not target_id:
                alias = imports_payload["alias_map"].get(export_name)
                if alias and alias.get("kind") == "symbol":
                    target_id = alias["symbol_id"]
            if target_id:
                graph_edges.append(
                    {
                        "type": "EXPOSES",
                        "source": module_node["id"],
                        "target": target_id,
                        "properties": {"via": "explicit_all" if definitions.get("explicit_exports") else "public_name"},
                    }
                )
        graph_edges.extend(semantics["graph_edges"])
        return ExtractResult(
            file_path=pre["file_path"],
            module_name=pre["module_name"],
            language="python",
            content_hash=pre["content_hash"],
            size_bytes=pre["size_bytes"],
            parse_status="ok",
            parse_error=None,
            active_version=active_version,
            graph_nodes=graph_nodes,
            graph_edges=graph_edges,
            symbols=definitions["symbols"],
            imports=imports_payload["imports"],
            chunks=chunks,
            summaries=semantics["summaries"],
            module_dependencies=imports_payload["module_dependencies"],
            symbol_dependencies=semantics["symbol_dependencies"],
            cross_repo_resolutions=imports_payload["cross_repo"],
            bindings=semantics["bindings"],
            exports=definitions["module_symbol"].exports,
            raw={"source": pre["source"]},
        )

    def extract(self, file_path: str, content: bytes, **kwargs) -> ExtractResult:
        repo_context = kwargs.get("repo_context")
        pre = self.preextract(file_path, content)
        if repo_context is None:
            repo_context = build_repo_context([pre], lambda module_name: [])
        return self.extract_from_preextract(pre, repo_context)

    def _compute_active_version(self, symbols: list[SymbolRecord], exports: list[str]) -> str:
        raw = json.dumps(
            {
                "symbols": sorted(symbol.version_hash for symbol in symbols),
                "exports": sorted(exports),
                "parse_mode": "ast",
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _resolve_exports(self, symbols: list[SymbolRecord], imports_payload: dict[str, Any]) -> list[str]:
        top_level = [
            symbol.name
            for symbol in symbols
            if symbol.parent_symbol_id == symbols[0].symbol_id and not symbol.name.startswith("_")
        ]
        explicit = list(symbols[0].exports)
        names = explicit or top_level
        names.extend(imports_payload.get("resolved_exports", []))
        return list(dict.fromkeys(name for name in names if name))


def build_repo_context(pre_items: list[dict[str, Any]], registry_lookup) -> dict[str, Any]:
    symbols_by_id: dict[str, SymbolRecord] = {}
    modules: dict[str, dict[str, Any]] = {}
    class_members: dict[str, dict[str, list[SymbolRecord]]] = {}
    scope_locals: dict[str, list[str]] = {}
    for item in pre_items:
        if item.get("parse_status") != "ok":
            continue
        definitions = item["definitions"]
        module_name = item["module_name"]
        module_symbol = definitions["module_symbol"]
        module_symbols = definitions["symbols"]
        symbols_by_name: dict[str, list[SymbolRecord]] = {}
        top_level_symbols_by_name: dict[str, list[SymbolRecord]] = {}
        for symbol in module_symbols:
            symbols_by_id[symbol.symbol_id] = symbol
            symbols_by_name.setdefault(symbol.name, []).append(symbol)
            if symbol.parent_symbol_id == module_symbol.symbol_id and symbol.kind != 'module':
                top_level_symbols_by_name.setdefault(symbol.name, []).append(symbol)
            raw_node = definitions["raw_nodes"].get(symbol.symbol_id)
            if raw_node is not None and item["scope_frames"].get(raw_node) and symbol.kind in {"function", "method"}:
                scope_locals[symbol.symbol_id] = sorted(item["scope_frames"][raw_node].bound_names)
            if symbol.kind == "class":
                class_members.setdefault(symbol.symbol_id, {})
        modules[module_name] = {
            "module_symbol": module_symbol,
            "symbols": module_symbols,
            "symbols_by_name": symbols_by_name,
            "top_level_symbols_by_name": top_level_symbols_by_name,
        }
    for module in modules.values():
        for symbol in module["symbols"]:
            if symbol.parent_symbol_id and symbol.parent_symbol_id in class_members:
                class_members[symbol.parent_symbol_id].setdefault(symbol.name, []).append(symbol)
    module_exports: dict[str, list[dict[str, Any]]] = {}
    for module_name, info in modules.items():
        module_symbol = info["module_symbol"]
        export_names = module_symbol.exports or [
            symbol.name
            for symbol in info["symbols"]
            if symbol.parent_symbol_id == module_symbol.symbol_id and not symbol.name.startswith("_")
        ]
        exports = []
        for name in export_names:
            candidates = info["symbols_by_name"].get(name, [])
            if not candidates:
                continue
            symbol = candidates[0]
            exports.append(
                {
                    "name": name,
                    "kind": "symbol",
                    "symbol_id": symbol.symbol_id,
                    "qualified_name": symbol.qualified_name,
                }
            )
        module_exports[module_name] = exports
    return {
        "symbols_by_id": symbols_by_id,
        "modules": modules,
        "module_exports": module_exports,
        "class_members": class_members,
        "scope_locals": scope_locals,
        "registry_lookup": registry_lookup,
    }
