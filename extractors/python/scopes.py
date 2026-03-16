from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any


_SCOPE_NODES = (
    ast.Module,
    ast.ClassDef,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


@dataclass
class ScopeFrame:
    node: ast.AST
    kind: str
    name: str
    parent: ScopeFrame | None = None
    bound_names: set[str] = field(default_factory=set)
    global_names: set[str] = field(default_factory=set)
    nonlocal_names: set[str] = field(default_factory=set)
    imports: dict[str, dict[str, Any]] = field(default_factory=dict)
    class_owner: str | None = None


class ScopeBuilder:
    def __init__(self) -> None:
        self.frames: dict[ast.AST, ScopeFrame] = {}

    def build(self, tree: ast.AST) -> dict[ast.AST, ScopeFrame]:
        self._build_scope(tree, None)
        return self.frames

    def _build_scope(self, node: ast.AST, parent: ScopeFrame | None) -> None:
        kind = self._kind(node)
        name = getattr(node, "name", kind)
        class_owner = parent.class_owner if parent else None
        if isinstance(node, ast.ClassDef):
            class_owner = name
        frame = ScopeFrame(
            node=node,
            kind=kind,
            name=name,
            parent=parent,
            bound_names=collect_bound_names(node),
            global_names=collect_directives(node, ast.Global),
            nonlocal_names=collect_directives(node, ast.Nonlocal),
            class_owner=class_owner,
        )
        self.frames[node] = frame
        for child in iter_child_scopes(node):
            self._build_scope(child, frame)

    def _kind(self, node: ast.AST) -> str:
        if isinstance(node, ast.Module):
            return "module"
        if isinstance(node, ast.ClassDef):
            return "class"
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return "function"
        if isinstance(node, ast.Lambda):
            return "lambda"
        return "comprehension"


def iter_child_scopes(node: ast.AST) -> list[ast.AST]:
    children = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _SCOPE_NODES) and child is not node:
            children.append(child)
        elif isinstance(child, ast.comprehension):
            continue
        else:
            children.extend(iter_child_scopes(child))
    return children


def collect_directives(scope_node: ast.AST, directive_cls: type[ast.AST]) -> set[str]:
    names: set[str] = set()

    class Visitor(ast.NodeVisitor):
        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            if node is scope_node:
                self.generic_visit(node)

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            if node is scope_node:
                self.generic_visit(node)

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            if node is scope_node:
                self.generic_visit(node)

        def visit_Lambda(self, node: ast.Lambda) -> None:
            if node is scope_node:
                self.generic_visit(node)

        def generic_visit(self, node: ast.AST) -> None:
            if node is not scope_node and isinstance(node, _SCOPE_NODES):
                return
            if isinstance(node, directive_cls):
                names.update(getattr(node, "names", []))
            super().generic_visit(node)

    Visitor().visit(scope_node)
    return names


def collect_bound_names(scope_node: ast.AST) -> set[str]:
    bound: set[str] = set()

    class Visitor(ast.NodeVisitor):
        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            if node is not scope_node:
                bound.add(node.name)
                return
            self._bind_function_args(node.args)
            self.generic_visit(node)

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            if node is not scope_node:
                bound.add(node.name)
                return
            self._bind_function_args(node.args)
            self.generic_visit(node)

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            if node is not scope_node:
                bound.add(node.name)
                return
            self.generic_visit(node)

        def visit_Lambda(self, node: ast.Lambda) -> None:
            if node is not scope_node:
                return
            self._bind_function_args(node.args)
            self.generic_visit(node)

        def visit_Import(self, node: ast.Import) -> None:
            for alias in node.names:
                bound.add(alias.asname or alias.name.split(".")[0])

        def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound.add(alias.asname or alias.name)

        def visit_Assign(self, node: ast.Assign) -> None:
            for target in node.targets:
                bound.update(extract_target_names(target))
            self.visit(node.value)

        def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
            bound.update(extract_target_names(node.target))
            if node.value:
                self.visit(node.value)

        def visit_AugAssign(self, node: ast.AugAssign) -> None:
            bound.update(extract_target_names(node.target))
            self.visit(node.value)

        def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
            bound.update(extract_target_names(node.target))
            self.visit(node.value)

        def visit_For(self, node: ast.For) -> None:
            bound.update(extract_target_names(node.target))
            self.visit(node.iter)
            for stmt in node.body + node.orelse:
                self.visit(stmt)

        def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
            bound.update(extract_target_names(node.target))
            self.visit(node.iter)
            for stmt in node.body + node.orelse:
                self.visit(stmt)

        def visit_With(self, node: ast.With) -> None:
            for item in node.items:
                if item.optional_vars:
                    bound.update(extract_target_names(item.optional_vars))
            for stmt in node.body:
                self.visit(stmt)

        def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
            for item in node.items:
                if item.optional_vars:
                    bound.update(extract_target_names(item.optional_vars))
            for stmt in node.body:
                self.visit(stmt)

        def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
            if node.name:
                bound.add(node.name)
            for stmt in node.body:
                self.visit(stmt)

        def visit_ListComp(self, node: ast.ListComp) -> None:
            if node is not scope_node:
                return
            self.generic_visit(node)

        visit_SetComp = visit_ListComp
        visit_DictComp = visit_ListComp
        visit_GeneratorExp = visit_ListComp

        def visit_comprehension(self, node: ast.comprehension) -> None:
            bound.update(extract_target_names(node.target))
            self.visit(node.iter)

        def visit_MatchAs(self, node: ast.MatchAs) -> None:
            if node.name:
                bound.add(node.name)
            self.generic_visit(node.pattern)

        def visit_MatchStar(self, node: ast.MatchStar) -> None:
            if node.name:
                bound.add(node.name)

        def visit_Delete(self, node: ast.Delete) -> None:
            for target in node.targets:
                bound.update(extract_target_names(target))

        def _bind_function_args(self, args: ast.arguments) -> None:
            for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                bound.add(arg.arg)
            if args.vararg:
                bound.add(args.vararg.arg)
            if args.kwarg:
                bound.add(args.kwarg.arg)

    Visitor().visit(scope_node)
    return bound


def extract_target_names(node: ast.AST | None) -> set[str]:
    names: set[str] = set()
    if node is None:
        return names
    if isinstance(node, ast.Name):
        names.add(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            names.update(extract_target_names(elt))
    elif isinstance(node, ast.Starred):
        names.update(extract_target_names(node.value))
    elif isinstance(node, ast.Attribute):
        return names
    elif isinstance(node, ast.MatchAs):
        if node.name:
            names.add(node.name)
    elif isinstance(node, ast.MatchStar):
        if node.name:
            names.add(node.name)
    elif isinstance(node, ast.arg):
        names.add(node.arg)
    return names
