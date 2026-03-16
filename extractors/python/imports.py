from __future__ import annotations

import ast
from typing import Any

from extractors.python.models import ImportSpec


def normalize_relative_import(current_module: str, module: str | None, level: int, is_package_init: bool = False) -> str | None:
    if level == 0:
        return module
    current_parts = current_module.split(".") if current_module else []
    if is_package_init:
        current_package = current_parts
    else:
        current_package = current_parts[:-1]
    strip_count = level - 1
    if strip_count > len(current_package):
        return None
    base_parts = current_package[: len(current_package) - strip_count]
    if module:
        base_parts.extend(module.split("."))
    return ".".join(part for part in base_parts if part)


class ImportCollector(ast.NodeVisitor):
    def __init__(self, module_name: str, is_package_init: bool = False) -> None:
        self.module_name = module_name
        self.is_package_init = is_package_init
        self.condition_stack: list[str] = []
        self.imports: list[ImportSpec] = []

    def current_condition(self) -> str:
        return self.condition_stack[-1] if self.condition_stack else "unconditional"

    def visit_If(self, node: ast.If) -> None:
        is_type_checking = False
        if isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
            is_type_checking = True
        if isinstance(node.test, ast.Attribute) and ast.unparse(node.test) == "typing.TYPE_CHECKING":
            is_type_checking = True
        if is_type_checking:
            self.condition_stack.append("TYPE_CHECKING")
            for stmt in node.body:
                self.visit(stmt)
            self.condition_stack.pop()
            for stmt in node.orelse:
                self.visit(stmt)
            return
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        import_error = any(
            isinstance(handler.type, ast.Name) and handler.type.id == "ImportError"
            for handler in node.handlers
            if handler.type is not None
        )
        if import_error:
            self.condition_stack.append("try_except")
            for stmt in node.body + node.handlers + node.orelse + node.finalbody:
                self.visit(stmt)
            self.condition_stack.pop()
            return
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(
                ImportSpec(
                    src_module=self.module_name,
                    raw_module=alias.name,
                    module_name=alias.name,
                    alias=alias.asname or alias.name.split(".")[0],
                    condition_tag=self.current_condition(),
                    resolution_kind="pending",
                    line_start=getattr(node, "lineno", 0),
                    line_end=getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        normalized = normalize_relative_import(self.module_name, node.module, node.level, self.is_package_init)
        for alias in node.names:
            self.imports.append(
                ImportSpec(
                    src_module=self.module_name,
                    raw_module=node.module,
                    module_name=normalized,
                    imported_name=None if alias.name == "*" else alias.name,
                    alias=None if alias.name == "*" else (alias.asname or alias.name),
                    level=node.level,
                    is_star=alias.name == "*",
                    condition_tag=self.current_condition(),
                    resolution_kind="pending",
                    line_start=getattr(node, "lineno", 0),
                    line_end=getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                )
            )

    def visit_Call(self, node: ast.Call) -> None:
        callee = ast.unparse(node.func)
        if callee in {"importlib.import_module", "__import__"} and node.args:
            literal = node.args[0]
            if isinstance(literal, ast.Constant) and isinstance(literal.value, str):
                self.imports.append(
                    ImportSpec(
                        src_module=self.module_name,
                        raw_module=literal.value,
                        module_name=literal.value,
                        is_dynamic=True,
                        resolution_kind="dynamic_literal",
                        condition_tag=self.current_condition(),
                        line_start=getattr(node, "lineno", 0),
                        line_end=getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                    )
                )
            else:
                self.imports.append(
                    ImportSpec(
                        src_module=self.module_name,
                        raw_module=None,
                        module_name=None,
                        is_dynamic=True,
                        resolution_kind="dynamic_unknown",
                        condition_tag=self.current_condition(),
                        confidence=0.1,
                        line_start=getattr(node, "lineno", 0),
                        line_end=getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                    )
                )
        self.generic_visit(node)


def collect_imports(tree: ast.AST, module_name: str, is_package_init: bool = False) -> list[ImportSpec]:
    collector = ImportCollector(module_name, is_package_init=is_package_init)
    collector.visit(tree)
    return collector.imports


def resolve_imports(
    imports: list[ImportSpec],
    repo_modules: dict[str, Any],
    module_exports: dict[str, list[dict[str, Any]]],
    registry_lookup,
) -> dict[str, Any]:
    alias_map: dict[str, dict[str, Any]] = {}
    module_dependencies: list[dict[str, Any]] = []
    cross_repo: list[dict[str, Any]] = []
    resolved_exports: list[str] = []
    updated_imports: list[ImportSpec] = []
    for spec in imports:
        resolved = spec
        module_name = spec.module_name
        if not module_name:
            resolved.resolution_kind = "unresolved_relative_import"
            updated_imports.append(resolved)
            continue
        dep = {
            "src_module": spec.src_module,
            "dst_module": module_name,
            "edge_kind": "star_import" if spec.is_star else ("import_from" if spec.imported_name else "import"),
            "condition_tag": spec.condition_tag,
            "confidence": spec.confidence,
        }
        module_dependencies.append(dep)
        if module_name in repo_modules:
            resolved.resolution_kind = "internal_module"
            if spec.imported_name:
                submodule_name = f"{module_name}.{spec.imported_name}"
                if submodule_name in repo_modules:
                    alias_map[spec.alias or spec.imported_name] = {
                        "kind": "module",
                        "module_name": submodule_name,
                    }
                    resolved.resolution_kind = "internal_submodule"
                else:
                    exports = module_exports.get(module_name, [])
                    target = next((item for item in exports if item.get("name") == spec.imported_name), None)
                    if target:
                        alias_map[spec.alias or spec.imported_name] = target
                        resolved.resolution_kind = "internal_symbol"
                        resolved_exports.append(spec.alias or spec.imported_name)
                    else:
                        alias_map[spec.alias or spec.imported_name] = {
                            "kind": "unresolved",
                            "name": spec.imported_name,
                            "module_name": module_name,
                        }
                        resolved.resolution_kind = "unresolved_symbol"
            elif spec.is_star:
                exports = module_exports.get(module_name, [])
                if exports:
                    for item in exports:
                        name = item.get("name")
                        if name:
                            alias_map[name] = item
                            resolved_exports.append(name)
                    resolved.resolution_kind = "star_expanded"
                else:
                    resolved.resolution_kind = "unresolved_star_import"
            else:
                alias_map[spec.alias or module_name.split(".")[0]] = {
                    "kind": "module",
                    "module_name": module_name,
                }
        else:
            matches = registry_lookup(module_name)
            if len(matches) == 1:
                match = matches[0]
                resolved.provider_repo_id = match["repo_id"]
                resolved.provider_module_name = module_name
                resolved.provider_version = match.get("last_index_run_id") or "unknown"
                if spec.imported_name:
                    resolved.provider_symbol_id = None
                    resolved.resolution_kind = "external_symbol"
                else:
                    resolved.resolution_kind = "external_module"
                alias_map[spec.alias or spec.imported_name or module_name.split(".")[0]] = {
                    "kind": "external",
                    "provider_repo_id": match["repo_id"],
                    "provider_module_name": module_name,
                    "provider_symbol_id": None,
                    "name": spec.imported_name or module_name,
                }
                cross_repo.append(
                    {
                        "provider_repo_id": match["repo_id"],
                        "src_module": spec.src_module,
                        "imported_module": module_name,
                        "imported_name": spec.imported_name,
                        "target_symbol_id": None,
                        "relation_kind": "symbol_ref" if spec.imported_name else "module_ref",
                        "provider_version": match.get("last_index_run_id") or "unknown",
                        "confidence": spec.confidence,
                        "stale": 0,
                    }
                )
            elif len(matches) > 1:
                resolved.resolution_kind = "registry_ambiguous"
            else:
                resolved.resolution_kind = "external_unregistered"
        updated_imports.append(resolved)
    return {
        "imports": updated_imports,
        "alias_map": alias_map,
        "module_dependencies": module_dependencies,
        "cross_repo": cross_repo,
        "resolved_exports": list(dict.fromkeys(resolved_exports)),
    }
