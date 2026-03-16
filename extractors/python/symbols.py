from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import asdict
from typing import Any

from extractors.id_utils import stable_chunk_id, stable_symbol_id
from extractors.python.models import SymbolRecord
from extractors.python.parser import decorator_aware_lineno, extract_source_segment


def canonical_ast_dump(node: ast.AST | None) -> str:
    if node is None:
        return ""
    return ast.dump(node, annotate_fields=True, include_attributes=False)


def strip_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    if not body:
        return body
    first = body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return body[1:]
    return body


def version_hash_for_function(node: ast.AST) -> str:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        data = {
            "name": node.name,
            "is_async": isinstance(node, ast.AsyncFunctionDef),
            "decorators": [canonical_ast_dump(item) for item in node.decorator_list],
            "type_params": [canonical_ast_dump(item) for item in getattr(node, "type_params", [])],
            "args": canonical_ast_dump(node.args),
            "returns": canonical_ast_dump(node.returns),
            "body": [canonical_ast_dump(item) for item in strip_docstring(node.body)],
        }
    else:
        data = {"body": canonical_ast_dump(node)}
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def version_hash_for_class(node: ast.ClassDef) -> str:
    data = {
        "name": node.name,
        "decorators": [canonical_ast_dump(item) for item in node.decorator_list],
        "type_params": [canonical_ast_dump(item) for item in getattr(node, "type_params", [])],
        "bases": [canonical_ast_dump(item) for item in node.bases],
        "keywords": [canonical_ast_dump(item) for item in node.keywords],
        "body": [canonical_ast_dump(item) for item in strip_docstring(node.body)],
    }
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def version_hash_for_assignment(kind: str, target_name: str, annotation: ast.AST | None, value: ast.AST | None, assign_shape: str) -> str:
    data = {
        "kind": kind,
        "target_name": target_name,
        "annotation": canonical_ast_dump(annotation),
        "value": canonical_ast_dump(value),
        "assign_shape": assign_shape,
    }
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def render_signature(node: ast.AST) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(base) for base in node.bases) if node.bases else ""
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        args = ast.unparse(node.args)
        if node.returns is not None:
            return f"{prefix} {node.name}({args}) -> {ast.unparse(node.returns)}"
        return f"{prefix} {node.name}({args})"
    return ""


class DefinitionCollector(ast.NodeVisitor):
    def __init__(self, repo_id: str, file_path: str, module_name: str, source: str) -> None:
        self.repo_id = repo_id
        self.file_path = file_path
        self.module_name = module_name
        self.source = source
        self.symbols: list[SymbolRecord] = []
        self.raw_nodes: dict[str, ast.AST] = {}
        self.parent_stack: list[SymbolRecord] = []
        self.qualpath_stack: list[str] = []
        self.class_stack: list[SymbolRecord] = []
        self.explicit_exports: list[str] = []
        self._def_counters: dict[tuple[str, str], int] = {}
        module_symbol = SymbolRecord(
            repo_id=repo_id,
            file_path=file_path,
            module_name=module_name,
            kind="module",
            name=module_name.split(".")[-1] if module_name else file_path,
            qualpath=module_name,
            qualified_name=module_name,
            symbol_id=stable_symbol_id(repo_id, module_name, module_name, "module"),
            parent_symbol_id=None,
            line_start=1,
            line_end=max(len(source.splitlines()), 1),
            signature=module_name,
            docstring=ast.get_docstring(ast.parse(source, type_comments=True)) if source else None,
            version_hash="",
            source_text=source,
        )
        self.symbols.append(module_symbol)
        self.raw_nodes[module_symbol.symbol_id] = ast.parse(source, type_comments=True)
        self.parent_stack.append(module_symbol)
        self.qualpath_stack.append(module_name)

    @property
    def module_symbol(self) -> SymbolRecord:
        return self.symbols[0]

    def _push_symbol(self, symbol: SymbolRecord, node: ast.AST) -> None:
        self.symbols.append(symbol)
        self.raw_nodes[symbol.symbol_id] = node
        self.parent_stack.append(symbol)
        self.qualpath_stack.append(symbol.qualpath)
        if symbol.kind == "class":
            self.class_stack.append(symbol)

    def _pop_symbol(self) -> None:
        popped = self.parent_stack.pop()
        self.qualpath_stack.pop()
        if popped.kind == "class":
            self.class_stack.pop()

    def _next_qualpath(self, name: str, kind: str, nested_function: bool = False) -> str:
        parent = self.parent_stack[-1]
        if parent.kind == "module":
            qualpath = name
        elif parent.kind in {"class", "method"}:
            qualpath = f"{parent.qualpath}.{name}"
        elif nested_function or parent.kind == "function":
            qualpath = f"{parent.qualpath}.<locals>.{name}"
        else:
            qualpath = f"{parent.qualpath}.{name}"
        counter_key = (qualpath, kind)
        ordinal = self._def_counters.get(counter_key, 0)
        self._def_counters[counter_key] = ordinal + 1
        if ordinal:
            qualpath = f"{qualpath}#{ordinal}"
        return qualpath

    def visit_Module(self, node: ast.Module) -> None:
        for stmt in node.body:
            self.visit(stmt)
        self.module_symbol.exports = list(dict.fromkeys(self.explicit_exports))
        child_hashes = [symbol.version_hash for symbol in self.symbols[1:] if symbol.module_name == self.module_name]
        data = {
            "exports": self.module_symbol.exports,
            "children": sorted(child_hashes),
        }
        self.module_symbol.version_hash = hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qualpath = self._next_qualpath(node.name, "class")
        symbol = SymbolRecord(
            repo_id=self.repo_id,
            file_path=self.file_path,
            module_name=self.module_name,
            kind="class",
            name=node.name,
            qualpath=qualpath,
            qualified_name=f"{self.module_name}.{qualpath}",
            symbol_id=stable_symbol_id(self.repo_id, self.module_name, qualpath, "class"),
            parent_symbol_id=self.parent_stack[-1].symbol_id,
            line_start=decorator_aware_lineno(node),
            line_end=getattr(node, "end_lineno", getattr(node, "lineno", 1)),
            signature=render_signature(node),
            decorators=[ast.unparse(item) for item in node.decorator_list],
            bases=[ast.unparse(item) for item in node.bases],
            class_keywords=[ast.unparse(item) for item in node.keywords],
            docstring=ast.get_docstring(node),
            version_hash=version_hash_for_class(node),
            source_text=extract_source_segment(self.source, node),
        )
        self._push_symbol(symbol, node)
        for stmt in node.body:
            self.visit(stmt)
        self._pop_symbol()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function_like(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function_like(node)

    def _visit_function_like(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        parent = self.parent_stack[-1]
        is_method = bool(self.class_stack)
        qualpath = self._next_qualpath(node.name, "method" if is_method else "function", nested_function=parent.kind in {"function", "method"})
        kind = "method" if is_method else "function"
        symbol = SymbolRecord(
            repo_id=self.repo_id,
            file_path=self.file_path,
            module_name=self.module_name,
            kind=kind,
            name=node.name,
            qualpath=qualpath,
            qualified_name=f"{self.module_name}.{qualpath}",
            symbol_id=stable_symbol_id(self.repo_id, self.module_name, qualpath, kind),
            parent_symbol_id=parent.symbol_id,
            line_start=decorator_aware_lineno(node),
            line_end=getattr(node, "end_lineno", getattr(node, "lineno", 1)),
            signature=render_signature(node),
            is_async=isinstance(node, ast.AsyncFunctionDef),
            is_method=is_method,
            decorators=[ast.unparse(item) for item in node.decorator_list],
            docstring=ast.get_docstring(node),
            version_hash=version_hash_for_function(node),
            source_text=extract_source_segment(self.source, node),
            metadata={
                "parameters": [self._parameter_payload(arg, node.args) for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]],
            },
        )
        self._push_symbol(symbol, node)
        for stmt in node.body:
            self.visit(stmt)
        self._pop_symbol()

    def _parameter_payload(self, arg: ast.arg, args: ast.arguments) -> dict[str, Any]:
        kind = "positional_or_keyword"
        if arg in args.posonlyargs:
            kind = "positional_only"
        elif arg in args.kwonlyargs:
            kind = "keyword_only"
        return {"name": arg.arg, "type_annotation": ast.unparse(arg.annotation) if arg.annotation else None, "kind": kind}

    def visit_Assign(self, node: ast.Assign) -> None:
        self._collect_assignment(node.targets, getattr(node, "annotation", None), node.value, "assign")
        if self._is_export_assignment(node.targets):
            self.explicit_exports = self._extract_string_collection(node.value)
        self.generic_visit(node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._collect_assignment([node.target], node.annotation, node.value, "annassign")
        if node.value:
            self.generic_visit(node.value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._collect_assignment([node.target], None, node.value, "augassign")
        self.generic_visit(node.value)

    def _collect_assignment(self, targets: list[ast.AST], annotation: ast.AST | None, value: ast.AST | None, assign_shape: str) -> None:
        current = self.parent_stack[-1]
        if current.kind not in {"module", "class"}:
            return
        for target in targets:
            for name in self._iter_assignment_names(target):
                kind = "module_var" if current.kind == "module" else "class_var"
                qualpath = self._next_qualpath(name, kind)
                symbol = SymbolRecord(
                    repo_id=self.repo_id,
                    file_path=self.file_path,
                    module_name=self.module_name,
                    kind=kind,
                    name=name,
                    qualpath=qualpath,
                    qualified_name=f"{self.module_name}.{qualpath}",
                    symbol_id=stable_symbol_id(self.repo_id, self.module_name, qualpath, kind),
                    parent_symbol_id=current.symbol_id,
                    line_start=getattr(target, "lineno", getattr(value, "lineno", 1) if value else 1),
                    line_end=getattr(target, "end_lineno", getattr(value, "end_lineno", 1) if value else 1),
                    signature=name,
                    docstring=None,
                    version_hash=version_hash_for_assignment(kind, name, annotation, value, assign_shape),
                    source_text=extract_source_segment(self.source, value) if value is not None else name,
                    metadata={"annotation": ast.unparse(annotation) if annotation is not None else None},
                )
                self.symbols.append(symbol)
                self.raw_nodes[symbol.symbol_id] = value or target

    def _is_export_assignment(self, targets: list[ast.AST]) -> bool:
        for target in targets:
            if isinstance(target, ast.Name) and target.id == "__all__":
                return True
        return False

    def _extract_string_collection(self, value: ast.AST) -> list[str]:
        if isinstance(value, (ast.List, ast.Tuple, ast.Set)):
            items = []
            for elt in value.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    items.append(elt.value)
            return items
        return []

    def _iter_assignment_names(self, target: ast.AST) -> list[str]:
        if isinstance(target, ast.Name):
            return [target.id]
        if isinstance(target, (ast.Tuple, ast.List)):
            items = []
            for elt in target.elts:
                items.extend(self._iter_assignment_names(elt))
            return items
        return []


def collect_definitions(repo_id: str, file_path: str, module_name: str, tree: ast.AST, source: str) -> dict[str, Any]:
    collector = DefinitionCollector(repo_id, file_path, module_name, source)
    collector.visit(tree)
    return {
        "symbols": collector.symbols,
        "raw_nodes": collector.raw_nodes,
        "module_symbol": collector.module_symbol,
        "explicit_exports": collector.explicit_exports,
    }


def symbol_to_graph_node(symbol: SymbolRecord) -> dict[str, Any]:
    labels = ["Symbol"]
    if symbol.kind == "class":
        labels.append("Class")
    if symbol.kind in {"function", "method"}:
        labels.append("Function")
    return {
        "id": symbol.symbol_id,
        "labels": labels,
        "repo_id": symbol.repo_id,
        "file_path": symbol.file_path,
        "module_name": symbol.module_name,
        "symbol_id": symbol.symbol_id,
        "kind": symbol.kind,
        "name": symbol.name,
        "qualpath": symbol.qualpath,
        "qualified_name": symbol.qualified_name,
        "line_start": symbol.line_start,
        "line_end": symbol.line_end,
        "signature": symbol.signature,
        "is_method": symbol.is_method,
        "is_async": symbol.is_async,
        "version_hash": symbol.version_hash,
        "metadata": symbol.metadata,
    }
