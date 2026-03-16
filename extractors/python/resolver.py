from __future__ import annotations

import ast
import hashlib
from collections import defaultdict
from typing import Any

from extractors.python.bindings import compiled_module_hint, is_cffi_loader, is_ctypes_loader, literal_string
from extractors.python.effects import build_scope_summary
from extractors.python.models import BindingInfo, CallRecord, EffectEvent, ImportSpec, SymbolRecord
from extractors.python.scopes import ScopeFrame


BUILTIN_NAMES = set(dir(__builtins__))


class SemanticResolver(ast.NodeVisitor):
    def __init__(
        self,
        repo_id: str,
        repo_root: str,
        file_path: str,
        module_name: str,
        tree: ast.AST,
        definitions: dict[str, Any],
        scope_frames: dict[ast.AST, ScopeFrame],
        imports_payload: dict[str, Any],
        repo_context: dict[str, Any],
    ) -> None:
        self.repo_id = repo_id
        self.repo_root = repo_root
        self.file_path = file_path
        self.module_name = module_name
        self.tree = tree
        self.scope_frames = scope_frames
        self.imports = imports_payload["imports"]
        self.alias_map = imports_payload["alias_map"]
        self.repo_context = repo_context
        self.symbols: list[SymbolRecord] = definitions["symbols"]
        self.symbol_by_node = {id(node): self._symbol_for_id(symbol_id) for symbol_id, node in definitions["raw_nodes"].items()}
        self.symbol_by_id = {symbol.symbol_id: symbol for symbol in self.symbols}
        self.module_symbol = definitions["module_symbol"]
        self.graph_edges: list[dict[str, Any]] = []
        self.graph_nodes: dict[str, dict[str, Any]] = {}
        self.symbol_dependencies: list[dict[str, Any]] = []
        self.bindings: list[BindingInfo] = []
        self.call_records: dict[str, list[CallRecord]] = defaultdict(list)
        self.events: dict[str, list[EffectEvent]] = defaultdict(list)
        self.reads: dict[str, set[str]] = defaultdict(set)
        self.writes: dict[str, set[str]] = defaultdict(set)
        self.returns: dict[str, set[str]] = defaultdict(set)
        self.yields: dict[str, set[str]] = defaultdict(set)
        self.unresolved: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.scope_stack: list[ScopeFrame] = []
        self.symbol_stack: list[SymbolRecord] = []
        self.class_stack: list[SymbolRecord] = []
        self.native_libs_stack: list[dict[str, dict[str, str]]] = [dict()]
        self.local_types_stack: list[dict[str, str]] = [dict()]
        self.instance_attrs: dict[str, dict[str, str]] = defaultdict(dict)
        self.class_members = self.repo_context["class_members"]
        self.module_symbols = self.repo_context["modules"]
        self._binding_keys: set[tuple[str, str, str]] = set()
        self._resolve_class_bases_and_overrides()

    def _symbol_for_id(self, symbol_id: str) -> SymbolRecord | None:
        for symbol in self.symbols:
            if symbol.symbol_id == symbol_id:
                return symbol
        return None

    def _ensure_external_module_node(self, spec: ImportSpec) -> str:
        node_id = hashlib.sha1(f"{self.repo_id}:external_module:{spec.module_name}:{spec.provider_repo_id}".encode("utf-8")).hexdigest()
        self.graph_nodes.setdefault(
            node_id,
            {
                "id": node_id,
                "labels": ["ExternalModule"],
                "repo_id": self.repo_id,
                "file_path": self.file_path,
                "module_name": spec.module_name,
                "distribution": None,
                "provider_repo_id": spec.provider_repo_id,
                "provider_module_name": spec.provider_module_name or spec.module_name,
                "registry_status": spec.resolution_kind,
            },
        )
        return node_id

    def _ensure_external_symbol_node(self, display_name: str, provider_repo_id: str | None, provider_symbol_id: str | None, module_name: str | None) -> str:
        node_id = hashlib.sha1(f"{self.repo_id}:external_symbol:{display_name}:{provider_repo_id}:{provider_symbol_id}".encode("utf-8")).hexdigest()
        symbol_name = display_name.split(".")[-1]
        self.graph_nodes.setdefault(
            node_id,
            {
                "id": node_id,
                "labels": ["ExternalSymbol"],
                "repo_id": self.repo_id,
                "file_path": self.file_path,
                "module_name": module_name,
                "symbol_name": symbol_name,
                "provider_repo_id": provider_repo_id,
                "provider_symbol_id": provider_symbol_id,
                "confidence": 1.0,
            },
        )
        return node_id

    def _ensure_native_nodes(self, binding: BindingInfo) -> tuple[str, str]:
        library_id = hashlib.sha1(f"{self.repo_id}:native_lib:{binding.binding_kind}:{binding.native_library}".encode("utf-8")).hexdigest()
        symbol_id = hashlib.sha1(f"{self.repo_id}:native_symbol:{binding.binding_kind}:{binding.native_library}:{binding.native_symbol}".encode("utf-8")).hexdigest()
        self.graph_nodes.setdefault(
            library_id,
            {
                "id": library_id,
                "labels": ["NativeLibrary"],
                "repo_id": self.repo_id,
                "file_path": self.file_path,
                "library_id": library_id,
                "binding_kind": binding.binding_kind,
                "language": "native",
                "path_hint": binding.path_hint or binding.native_library,
                "library_name": binding.native_library,
            },
        )
        self.graph_nodes.setdefault(
            symbol_id,
            {
                "id": symbol_id,
                "labels": ["NativeSymbol"],
                "repo_id": self.repo_id,
                "file_path": self.file_path,
                "symbol_name": binding.native_symbol,
                "language": "native",
                "source_repo_id": binding.source_repo_id,
                "source_path": binding.source_path,
                "binding_kind": binding.binding_kind,
                "path_hint": binding.path_hint,
            },
        )
        return library_id, symbol_id

    def _resolve_class_bases_and_overrides(self) -> None:
        for symbol in self.symbols:
            if symbol.kind != "class":
                continue
            resolved_base_ids = []
            for base_text in symbol.bases:
                resolved = self._resolve_base_expression(base_text)
                if resolved and resolved.kind == "class":
                    resolved_base_ids.append(resolved.symbol_id)
                    self.graph_edges.append(
                        {
                            "type": "INHERITS",
                            "source": symbol.symbol_id,
                            "target": resolved.symbol_id,
                            "properties": {"mro_order": len(resolved_base_ids)},
                        }
                    )
            symbol.base_symbol_ids = resolved_base_ids
        for symbol in self.symbols:
            if symbol.kind != "method":
                continue
            owner = self._owner_class(symbol)
            if not owner:
                continue
            for base_id in owner.base_symbol_ids:
                base_member = self._find_class_member(base_id, symbol.name)
                if base_member and base_member.kind == "method":
                    self.graph_edges.append(
                        {
                            "type": "OVERRIDES",
                            "source": symbol.symbol_id,
                            "target": base_member.symbol_id,
                            "properties": {"confidence": 1.0},
                        }
                    )
                    self.symbol_dependencies.append(
                        {
                            "src_symbol_id": symbol.symbol_id,
                            "dst_symbol_id": base_member.symbol_id,
                            "dep_kind": "overrides",
                            "confidence": 1.0,
                        }
                    )

    def _owner_class(self, symbol: SymbolRecord) -> SymbolRecord | None:
        parent_id = symbol.parent_symbol_id
        if not parent_id:
            return None
        parent = self.repo_context["symbols_by_id"].get(parent_id)
        if parent and parent.kind == "class":
            return parent
        return None

    def _resolve_base_expression(self, text: str) -> SymbolRecord | None:
        if text in self.module_symbols.get(self.module_name, {}).get("symbols_by_name", {}):
            candidates = self.module_symbols[self.module_name]["symbols_by_name"][text]
            return candidates[0] if candidates else None
        for module_info in self.module_symbols.values():
            candidates = module_info["symbols_by_name"].get(text, [])
            if candidates:
                return candidates[0]
        alias = self.alias_map.get(text)
        if alias and alias.get("kind") == "symbol":
            return self.repo_context["symbols_by_id"].get(alias["symbol_id"])
        return None

    def resolve(self) -> dict[str, Any]:
        self._emit_import_edges()
        self.visit(self.tree)
        summaries = []
        for symbol in self.symbols:
            if symbol.kind not in {"function", "method"}:
                continue
            locals_ = set(self.repo_context["scope_locals"].get(symbol.symbol_id, []))
            summaries.append(
                build_scope_summary(
                    symbol,
                    locals_,
                    symbol.metadata.get("parameters", []),
                    self.call_records[symbol.symbol_id],
                    [item for item in self.bindings if item.symbol_id == symbol.symbol_id],
                    self.events[symbol.symbol_id],
                    self.unresolved[symbol.symbol_id],
                    self.reads[symbol.symbol_id],
                    self.writes[symbol.symbol_id],
                    self.returns[symbol.symbol_id],
                    self.yields[symbol.symbol_id],
                )
            )
        return {
            "graph_nodes": list(self.graph_nodes.values()),
            "graph_edges": self.graph_edges,
            "symbol_dependencies": self.symbol_dependencies,
            "bindings": self.bindings,
            "summaries": summaries,
        }

    def _emit_import_edges(self) -> None:
        module_id = f"module:{self.repo_id}:{self.module_name}"
        for spec in self.imports:
            if spec.resolution_kind.startswith("internal"):
                if spec.imported_name:
                    alias = self.alias_map.get(spec.alias or spec.imported_name)
                    if alias and alias.get("kind") == "symbol":
                        self.graph_edges.append(
                            {
                                "type": "IMPORTS",
                                "source": module_id,
                                "target": alias["symbol_id"],
                                "properties": {
                                    "alias": spec.alias,
                                    "condition_tag": spec.condition_tag,
                                    "confidence": spec.confidence,
                                    "resolution_kind": spec.resolution_kind,
                                },
                            }
                        )
                else:
                    target_module = spec.module_name or ""
                    self.graph_edges.append(
                        {
                            "type": "IMPORTS",
                            "source": module_id,
                            "target": f"module:{self.repo_id}:{target_module}",
                            "properties": {
                                "alias": spec.alias,
                                "condition_tag": spec.condition_tag,
                                "confidence": spec.confidence,
                                "resolution_kind": spec.resolution_kind,
                            },
                        }
                    )
            elif spec.provider_repo_id:
                external_module_id = self._ensure_external_module_node(spec)
                self.graph_edges.append(
                    {
                        "type": "IMPORTS",
                        "source": module_id,
                        "target": external_module_id,
                        "properties": {
                            "alias": spec.alias,
                            "condition_tag": spec.condition_tag,
                            "confidence": spec.confidence,
                            "resolution_kind": spec.resolution_kind,
                        },
                    }
                )
                if spec.imported_name:
                    external_symbol_id = self._ensure_external_symbol_node(
                        f"{spec.module_name}.{spec.imported_name}",
                        spec.provider_repo_id,
                        spec.provider_symbol_id,
                        spec.module_name,
                    )
                    self.graph_edges.append(
                        {
                            "type": "EXPOSES",
                            "source": external_module_id,
                            "target": external_symbol_id,
                            "properties": {"via": "import_from"},
                        }
                    )

    def _push_scope(self, node: ast.AST) -> None:
        frame = self.scope_frames.get(node)
        if frame:
            self.scope_stack.append(frame)
        self.native_libs_stack.append(dict(self.native_libs_stack[-1]))
        self.local_types_stack.append(dict(self.local_types_stack[-1]))
        symbol = self.symbol_by_node.get(id(node))
        if symbol:
            self.symbol_stack.append(symbol)
            if symbol.kind == "class":
                self.class_stack.append(symbol)
            self._seed_parameter_types(symbol)

    def _pop_scope(self, node: ast.AST) -> None:
        symbol = self.symbol_by_node.get(id(node))
        if symbol:
            popped = self.symbol_stack.pop()
            if popped.kind == "class":
                self.class_stack.pop()
        if node in self.scope_frames:
            self.scope_stack.pop()
        self.native_libs_stack.pop()
        self.local_types_stack.pop()

    def visit_Module(self, node: ast.Module) -> None:
        self._push_scope(node)
        self.generic_visit(node)
        self._pop_scope(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._push_scope(node)
        self.generic_visit(node)
        self._pop_scope(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._push_scope(node)
        self.generic_visit(node)
        self._pop_scope(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._push_scope(node)
        self.generic_visit(node)
        self._pop_scope(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._push_scope(node)
        self.generic_visit(node)
        self._pop_scope(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        self._handle_native_library_assignment(node.targets, node.value)
        self._handle_instance_attribute_assignment(node.targets, node.value, None)
        for target in node.targets:
            self._record_write(target)
        self.visit(node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._handle_native_library_assignment([node.target], node.value)
        self._handle_instance_attribute_assignment([node.target], node.value, node.annotation)
        self._record_write(node.target)
        if node.value:
            self.visit(node.value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._record_write(node.target)
        self.visit(node.value)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self._record_write(node.target)
        self.visit(node.value)

    def visit_Delete(self, node: ast.Delete) -> None:
        for target in node.targets:
            self._record_write(target, event_kind="delete")
        self.generic_visit(node)

    def visit_Return(self, node: ast.Return) -> None:
        symbol = self._current_function_symbol()
        if symbol and node.value is not None:
            text = ast.unparse(node.value)
            self.returns[symbol.symbol_id].add(text)
            self.events[symbol.symbol_id].append(EffectEvent(kind="return", target=text, span=[node.lineno, getattr(node, "end_lineno", node.lineno)]))
        self.generic_visit(node)

    def visit_Yield(self, node: ast.Yield) -> None:
        symbol = self._current_function_symbol()
        if symbol and node.value is not None:
            text = ast.unparse(node.value)
            self.yields[symbol.symbol_id].add(text)
            self.events[symbol.symbol_id].append(EffectEvent(kind="yield", target=text, span=[node.lineno, getattr(node, "end_lineno", node.lineno)]))
        self.generic_visit(node)

    def visit_YieldFrom(self, node: ast.YieldFrom) -> None:
        symbol = self._current_function_symbol()
        if symbol and node.value is not None:
            text = ast.unparse(node.value)
            self.yields[symbol.symbol_id].add(text)
            self.events[symbol.symbol_id].append(EffectEvent(kind="yield", target=text, span=[node.lineno, getattr(node, "end_lineno", node.lineno)]))
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self._record_read(node.id, node.lineno, getattr(node, "end_lineno", node.lineno))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        symbol = self._current_function_symbol()
        resolution = self._resolve_callable(node.func)
        if symbol and resolution:
            if resolution["kind"] == "internal":
                record = CallRecord(
                    src_symbol_id=symbol.symbol_id,
                    dst_symbol_id=resolution["symbol_id"],
                    display_name=resolution["display_name"],
                    site_span=[node.lineno, getattr(node, "end_lineno", node.lineno)],
                    dispatch_kind=resolution["dispatch_kind"],
                    confidence=resolution["confidence"],
                    resolution_kind="internal",
                    is_candidate=resolution.get("candidate", False),
                )
                self.call_records[symbol.symbol_id].append(record)
                self.events[symbol.symbol_id].append(EffectEvent(kind="call", target=record.display_name, span=record.site_span))
                edge_type = "MAY_CALL" if record.is_candidate else "CALLS"
                self.graph_edges.append(
                    {
                        "type": edge_type,
                        "source": symbol.symbol_id,
                        "target": record.dst_symbol_id,
                        "properties": {
                            "site_span": record.site_span,
                            "dispatch_kind": record.dispatch_kind,
                            "confidence": record.confidence,
                            "resolution_kind": record.resolution_kind,
                        },
                    }
                )
                self.symbol_dependencies.append(
                    {
                        "src_symbol_id": symbol.symbol_id,
                        "dst_symbol_id": record.dst_symbol_id,
                        "dep_kind": "calls",
                        "confidence": record.confidence,
                    }
                )
            elif resolution["kind"] == "external":
                record = CallRecord(
                    src_symbol_id=symbol.symbol_id,
                    dst_symbol_id=None,
                    display_name=resolution["display_name"],
                    site_span=[node.lineno, getattr(node, "end_lineno", node.lineno)],
                    dispatch_kind=resolution["dispatch_kind"],
                    confidence=resolution["confidence"],
                    resolution_kind="external",
                    provider_repo_id=resolution.get("provider_repo_id"),
                    provider_symbol_id=resolution.get("provider_symbol_id"),
                    provider_module_name=resolution.get("provider_module_name"),
                )
                self.call_records[symbol.symbol_id].append(record)
                self.events[symbol.symbol_id].append(EffectEvent(kind="call", target=record.display_name, span=record.site_span, confidence=record.confidence))
                external_symbol_id = self._ensure_external_symbol_node(
                    record.display_name,
                    record.provider_repo_id,
                    record.provider_symbol_id,
                    record.provider_module_name,
                )
                self.graph_edges.append(
                    {
                        "type": "REFERENCES_EXTERNAL",
                        "source": symbol.symbol_id,
                        "target": external_symbol_id,
                        "properties": {
                            "site_span": record.site_span,
                            "confidence": record.confidence,
                            "resolution_kind": record.resolution_kind,
                        },
                    }
                )
            elif resolution["kind"] == "native":
                binding = BindingInfo(
                    symbol_id=symbol.symbol_id,
                    binding_kind=resolution["binding_kind"],
                    native_library=resolution.get("native_library"),
                    native_symbol=resolution.get("native_symbol"),
                    confidence=resolution.get("confidence", 1.0),
                    path_hint=resolution.get("path_hint"),
                )
                self.bindings.append(binding)
                library_id, native_symbol_id = self._ensure_native_nodes(binding)
                self.graph_edges.append(
                    {
                        "type": "LOADS_NATIVE",
                        "source": f"module:{self.repo_id}:{self.module_name}",
                        "target": library_id,
                        "properties": {"loader_kind": binding.binding_kind, "path_hint": binding.path_hint or binding.native_library},
                    }
                )
                self.graph_edges.append(
                    {
                        "type": "BINDS_TO_NATIVE",
                        "source": symbol.symbol_id,
                        "target": native_symbol_id,
                        "properties": {"binding_kind": binding.binding_kind, "confidence": binding.confidence, "source_kind": binding.source_kind},
                    }
                )
            else:
                self.unresolved[symbol.symbol_id].append(
                    {"kind": "call", "text": ast.unparse(node), "span": [node.lineno, getattr(node, "end_lineno", node.lineno)]}
                )
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        symbol = self._current_function_symbol()
        if symbol and isinstance(node.ctx, ast.Load) and isinstance(node.value, ast.Name) and node.value.id in self.native_libs_stack[-1]:
            library = self.native_libs_stack[-1][node.value.id]
            key = (symbol.symbol_id, library["native_library"], node.attr)
            if key not in self._binding_keys:
                self._binding_keys.add(key)
                binding = BindingInfo(
                    symbol_id=symbol.symbol_id,
                    binding_kind=library["binding_kind"],
                    native_library=library["native_library"],
                    native_symbol=node.attr,
                    confidence=0.95,
                    path_hint=library["native_library"],
                )
                self.bindings.append(binding)
                library_id, native_symbol_id = self._ensure_native_nodes(binding)
                self.graph_edges.append(
                    {
                        "type": "LOADS_NATIVE",
                        "source": f"module:{self.repo_id}:{self.module_name}",
                        "target": library_id,
                        "properties": {"loader_kind": binding.binding_kind, "path_hint": binding.path_hint or binding.native_library},
                    }
                )
                self.graph_edges.append(
                    {
                        "type": "BINDS_TO_NATIVE",
                        "source": symbol.symbol_id,
                        "target": native_symbol_id,
                        "properties": {"binding_kind": binding.binding_kind, "confidence": binding.confidence, "source_kind": binding.source_kind},
                    }
                )
        self.generic_visit(node)

    def _seed_parameter_types(self, symbol: SymbolRecord) -> None:
        if symbol.kind not in {"function", "method"}:
            return
        for parameter in symbol.metadata.get("parameters", []):
            param_name = parameter.get("name")
            annotation = parameter.get("type_annotation")
            owner_id = self._resolve_type_annotation(annotation)
            if param_name and owner_id:
                self.local_types_stack[-1][param_name] = owner_id

    def _resolve_type_annotation(self, annotation: str | None) -> str | None:
        if not annotation:
            return None
        lookup = annotation.split('.')[-1]
        alias = self.alias_map.get(lookup)
        if alias and alias.get("kind") == "symbol":
            target = self.repo_context["symbols_by_id"].get(alias["symbol_id"])
            if target and target.kind == "class":
                return target.symbol_id
        direct = self.module_symbols.get(self.module_name, {}).get("symbols_by_name", {}).get(lookup, [])
        for symbol in direct:
            if symbol.kind == "class":
                return symbol.symbol_id
        for symbol in self.repo_context["symbols_by_id"].values():
            if symbol.kind == "class" and symbol.qualified_name == annotation:
                return symbol.symbol_id
        return None

    def _handle_instance_attribute_assignment(self, targets: list[ast.AST], value: ast.AST | None, annotation: ast.AST | None) -> None:
        if not self.class_stack:
            return
        current_class = self.class_stack[-1]
        owner_id = None
        if isinstance(value, ast.Name):
            owner_id = self.local_types_stack[-1].get(value.id)
        elif isinstance(value, ast.Call):
            resolved = self._resolve_callable(value.func)
            if resolved and resolved.get("kind") == "internal":
                target_symbol = self.repo_context["symbols_by_id"].get(resolved["symbol_id"])
                if target_symbol and target_symbol.kind == "class":
                    owner_id = target_symbol.symbol_id
        if owner_id is None and annotation is not None:
            try:
                owner_id = self._resolve_type_annotation(ast.unparse(annotation))
            except Exception:
                owner_id = None
        if owner_id is None:
            return
        for target in targets:
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self":
                self.instance_attrs[current_class.symbol_id][target.attr] = owner_id

    def _record_read(self, name: str, line_start: int, line_end: int) -> None:
        symbol = self._current_function_symbol()
        if not symbol:
            return
        resolution = self._resolve_name(name)
        if resolution["kind"] == "local":
            self.reads[symbol.symbol_id].add(f"local:{name}")
            self.events[symbol.symbol_id].append(EffectEvent(kind="read", target=f"local:{name}", span=[line_start, line_end]))
        elif resolution["kind"] == "internal":
            target = f"global:{resolution['display_name']}"
            self.reads[symbol.symbol_id].add(target)
            self.events[symbol.symbol_id].append(EffectEvent(kind="read", target=target, span=[line_start, line_end]))
            self.symbol_dependencies.append(
                {
                    "src_symbol_id": symbol.symbol_id,
                    "dst_symbol_id": resolution["symbol_id"],
                    "dep_kind": "reads",
                    "confidence": 1.0,
                }
            )
        elif resolution["kind"] == "builtin":
            return
        else:
            self.reads[symbol.symbol_id].add(name)

    def _record_write(self, target: ast.AST, event_kind: str = "write") -> None:
        symbol = self._current_function_symbol()
        if not symbol:
            return
        if isinstance(target, ast.Name):
            resolution = self._resolve_name(target.id)
            if resolution["kind"] == "local":
                event_target = f"local:{target.id}"
            elif resolution["kind"] == "internal":
                event_target = f"global:{resolution['display_name']}"
                self.symbol_dependencies.append(
                    {
                        "src_symbol_id": symbol.symbol_id,
                        "dst_symbol_id": resolution["symbol_id"],
                        "dep_kind": "writes",
                        "confidence": 1.0,
                    }
                )
            else:
                event_target = target.id
            self.writes[symbol.symbol_id].add(event_target)
            self.events[symbol.symbol_id].append(EffectEvent(kind=event_kind, target=event_target, span=[target.lineno, getattr(target, "end_lineno", target.lineno)]))
        elif isinstance(target, ast.Attribute):
            resolved = self._resolve_attribute(target)
            event_target = resolved.get("display_name", ast.unparse(target))
            if resolved["kind"] == "internal" and resolved.get("symbol_id"):
                self.symbol_dependencies.append(
                    {
                        "src_symbol_id": symbol.symbol_id,
                        "dst_symbol_id": resolved["symbol_id"],
                        "dep_kind": "writes",
                        "confidence": resolved.get("confidence", 1.0),
                    }
                )
            self.writes[symbol.symbol_id].add(event_target)
            self.events[symbol.symbol_id].append(EffectEvent(kind=event_kind, target=event_target, span=[target.lineno, getattr(target, "end_lineno", target.lineno)]))
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                self._record_write(item, event_kind=event_kind)

    def _handle_native_library_assignment(self, targets: list[ast.AST], value: ast.AST | None) -> None:
        if value is None or not isinstance(value, ast.Call) or not targets:
            return
        library = None
        binding_kind = None
        if is_ctypes_loader(value):
            library = literal_string(value.args[0]) if value.args else None
            binding_kind = "ctypes"
        elif is_cffi_loader(value):
            library = literal_string(value.args[0]) if value.args else None
            binding_kind = "cffi"
        call_resolution = self._resolve_callable(value.func if isinstance(value, ast.Call) else value)
        if library and binding_kind:
            for target in targets:
                if isinstance(target, ast.Name):
                    self.native_libs_stack[-1][target.id] = {
                        "binding_kind": binding_kind,
                        "native_library": library,
                    }
        if call_resolution and call_resolution.get("kind") == "internal":
            target_symbol = self.repo_context["symbols_by_id"].get(call_resolution["symbol_id"])
            if target_symbol and target_symbol.kind == "class":
                for target in targets:
                    if isinstance(target, ast.Name):
                        self.local_types_stack[-1][target.id] = target_symbol.symbol_id

    def _current_function_symbol(self) -> SymbolRecord | None:
        for symbol in reversed(self.symbol_stack):
            if symbol.kind in {"function", "method"}:
                return symbol
        return None

    def _resolve_name(self, name: str) -> dict[str, Any]:
        if name in {"self", "cls"} and self.class_stack:
            return {"kind": "local", "name": name}
        in_function_context = any(frame.kind in {"function", "lambda", "comprehension"} for frame in self.scope_stack)
        for frame in reversed(self.scope_stack):
            if name in frame.global_names:
                break
            if frame.kind == "class" and in_function_context:
                continue
            if name in frame.bound_names and frame.kind != "module":
                return {"kind": "local", "name": name}
        alias = self.alias_map.get(name)
        if alias:
            if alias.get("kind") == "symbol":
                return {
                    "kind": "internal",
                    "symbol_id": alias["symbol_id"],
                    "display_name": alias["qualified_name"],
                    "dispatch_kind": "direct_import",
                    "confidence": 1.0,
                }
            if alias.get("kind") == "module":
                return {"kind": "module", "module_name": alias["module_name"], "display_name": alias["module_name"]}
            if alias.get("kind") == "external":
                return {
                    "kind": "external",
                    "display_name": alias.get("name") or alias.get("provider_module_name"),
                    "provider_repo_id": alias.get("provider_repo_id"),
                    "provider_symbol_id": alias.get("provider_symbol_id"),
                    "provider_module_name": alias.get("provider_module_name"),
                    "dispatch_kind": "external_import",
                    "confidence": 1.0,
                }
        top_level_candidates = self.module_symbols.get(self.module_name, {}).get("top_level_symbols_by_name", {}).get(name, [])
        if len(top_level_candidates) == 1:
            symbol = top_level_candidates[0]
            return {
                "kind": "internal",
                "symbol_id": symbol.symbol_id,
                "display_name": symbol.qualified_name,
                "dispatch_kind": "direct_name",
                "confidence": 1.0,
            }
        candidates = self.module_symbols.get(self.module_name, {}).get("symbols_by_name", {}).get(name, [])
        if len(candidates) == 1:
            symbol = candidates[0]
            return {
                "kind": "internal",
                "symbol_id": symbol.symbol_id,
                "display_name": symbol.qualified_name,
                "dispatch_kind": "direct_name",
                "confidence": 1.0,
            }
        if name in BUILTIN_NAMES:
            return {"kind": "builtin", "name": name}
        return {"kind": "unresolved", "name": name}

    def _resolve_attribute(self, node: ast.Attribute) -> dict[str, Any]:
        if isinstance(node.value, ast.Name) and node.value.id in self.native_libs_stack[-1]:
            library = self.native_libs_stack[-1][node.value.id]
            return {
                "kind": "native",
                "binding_kind": library["binding_kind"],
                "native_library": library["native_library"],
                "native_symbol": node.attr,
                "path_hint": library["native_library"],
                "display_name": f"{library['native_library']}::{node.attr}",
                "confidence": 0.95,
            }
        if isinstance(node.value, ast.Name) and node.value.id in self.local_types_stack[-1]:
            owner_id = self.local_types_stack[-1][node.value.id]
            member = self._find_class_member(owner_id, node.attr)
            if member:
                return {
                    "kind": "internal",
                    "symbol_id": member.symbol_id,
                    "display_name": member.qualified_name,
                    "dispatch_kind": "instance_member",
                    "confidence": 0.9,
                }
        if isinstance(node.value, ast.Name) and node.value.id == "self" and self.class_stack:
            owner = self.class_stack[-1]
            member = self._find_class_member(owner.symbol_id, node.attr)
            if member:
                return {
                    "kind": "internal",
                    "symbol_id": member.symbol_id,
                    "display_name": member.qualified_name,
                    "dispatch_kind": "self_member",
                    "confidence": 1.0,
                }
            instance_owner = self.instance_attrs.get(owner.symbol_id, {}).get(node.attr)
            if instance_owner:
                instance_symbol = self.repo_context["symbols_by_id"].get(instance_owner)
                return {
                    "kind": "internal_instance",
                    "owner_symbol_id": instance_owner,
                    "display_name": f"{owner.qualified_name}.{node.attr}",
                    "instance_qualified_name": instance_symbol.qualified_name if instance_symbol else node.attr,
                    "dispatch_kind": "self_attr_instance",
                    "confidence": 0.85,
                }
        if isinstance(node.value, ast.Name) and node.value.id == "cls" and self.class_stack:
            owner = self.class_stack[-1]
            member = self._find_class_member(owner.symbol_id, node.attr)
            if member:
                return {
                    "kind": "internal",
                    "symbol_id": member.symbol_id,
                    "display_name": member.qualified_name,
                    "dispatch_kind": "cls_member",
                    "confidence": 1.0,
                }
        if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "super" and self.class_stack:
            owner = self.class_stack[-1]
            for base_id in owner.base_symbol_ids:
                member = self._find_class_member(base_id, node.attr)
                if member:
                    return {
                        "kind": "internal",
                        "symbol_id": member.symbol_id,
                        "display_name": member.qualified_name,
                        "dispatch_kind": "super_member",
                        "confidence": 1.0,
                    }
        base = None
        if isinstance(node.value, ast.Attribute):
            base = self._resolve_attribute(node.value)
            if base.get("kind") == "internal_instance":
                member = self._find_class_member(base["owner_symbol_id"], node.attr)
                if member:
                    return {
                        "kind": "internal",
                        "symbol_id": member.symbol_id,
                        "display_name": member.qualified_name,
                        "dispatch_kind": "instance_attr_chain",
                        "confidence": 0.9,
                    }
            elif base.get("kind") == "internal":
                base_symbol = self.repo_context["symbols_by_id"].get(base.get("symbol_id"))
                if base_symbol and base_symbol.kind == "class":
                    member = self._find_class_member(base_symbol.symbol_id, node.attr)
                    if member:
                        return {
                            "kind": "internal",
                            "symbol_id": member.symbol_id,
                            "display_name": member.qualified_name,
                            "dispatch_kind": "class_attr_chain",
                            "confidence": 0.8,
                        }
        if isinstance(node.value, ast.Name):
            base = self._resolve_name(node.value.id)
        if base and base["kind"] == "module":
            member = self._module_member(base["module_name"], node.attr)
            if member:
                return {
                    "kind": "internal",
                    "symbol_id": member.symbol_id,
                    "display_name": member.qualified_name,
                    "dispatch_kind": "module_attr",
                    "confidence": 1.0,
                }
            return {
                "kind": "unresolved",
                "display_name": f"{base['module_name']}.{node.attr}",
            }
        if base and base["kind"] == "external":
            return {
                "kind": "external",
                "display_name": f"{base.get('provider_module_name') or base['display_name']}.{node.attr}",
                "provider_repo_id": base.get("provider_repo_id"),
                "provider_symbol_id": None,
                "provider_module_name": base.get("provider_module_name"),
                "dispatch_kind": "external_attr",
                "confidence": 0.9,
            }
        return {"kind": "unresolved", "display_name": ast.unparse(node)}

    def _resolve_callable(self, node: ast.AST) -> dict[str, Any] | None:
        if isinstance(node, ast.Name):
            resolved = self._resolve_name(node.id)
            if resolved["kind"] == "internal" and self.repo_context["symbols_by_id"].get(resolved["symbol_id"], None):
                symbol = self.repo_context["symbols_by_id"][resolved["symbol_id"]]
                if symbol.kind == "class":
                    resolved["dispatch_kind"] = "constructor"
                return resolved
            if resolved["kind"] in {"external", "builtin"}:
                return resolved
            return resolved
        if isinstance(node, ast.Attribute):
            return self._resolve_attribute(node)
        return {"kind": "unresolved", "display_name": ast.unparse(node)}

    def _module_member(self, module_name: str, name: str) -> SymbolRecord | None:
        info = self.module_symbols.get(module_name)
        if not info:
            return None
        candidates = info["symbols_by_name"].get(name, [])
        return candidates[0] if len(candidates) == 1 else None

    def _find_class_member(self, class_symbol_id: str, name: str) -> SymbolRecord | None:
        direct = self.class_members.get(class_symbol_id, {}).get(name)
        if direct:
            return direct[0] if len(direct) == 1 else direct[0]
        class_symbol = self.repo_context["symbols_by_id"].get(class_symbol_id)
        if not class_symbol:
            return None
        for base_id in class_symbol.base_symbol_ids:
            member = self._find_class_member(base_id, name)
            if member:
                return member
        return None


def resolve_semantics(
    repo_id: str,
    repo_root: str,
    file_path: str,
    module_name: str,
    tree: ast.AST,
    definitions: dict[str, Any],
    scope_frames: dict[ast.AST, ScopeFrame],
    imports_payload: dict[str, Any],
    repo_context: dict[str, Any],
) -> dict[str, Any]:
    resolver = SemanticResolver(
        repo_id=repo_id,
        repo_root=repo_root,
        file_path=file_path,
        module_name=module_name,
        tree=tree,
        definitions=definitions,
        scope_frames=scope_frames,
        imports_payload=imports_payload,
        repo_context=repo_context,
    )
    return resolver.resolve()
