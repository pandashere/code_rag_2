from __future__ import annotations

import ast
from pathlib import Path

CTYPES_LOADERS = {
    "ctypes.CDLL",
    "ctypes.PyDLL",
    "ctypes.WinDLL",
    "ctypes.OleDLL",
    "ctypes.cdll.LoadLibrary",
    "cdll.LoadLibrary",
}


CFFI_LOADERS = {"ffi.dlopen"}


def callee_name(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:
        return ""


def literal_string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def is_ctypes_loader(call: ast.Call) -> bool:
    return callee_name(call.func) in CTYPES_LOADERS


def is_cffi_loader(call: ast.Call) -> bool:
    return callee_name(call.func) in CFFI_LOADERS


def compiled_module_hint(repo_root: str, module_name: str) -> str | None:
    path = Path(repo_root)
    relative = Path(*module_name.split("."))
    for suffix in (".so", ".pyd", ".dll", ".dylib"):
        candidate = path / f"{relative}{suffix}"
        if candidate.exists():
            return candidate.as_posix()
        package_candidate = path / relative.parent / f"{relative.name}{suffix}"
        if package_candidate.exists():
            return package_candidate.as_posix()
    return None
