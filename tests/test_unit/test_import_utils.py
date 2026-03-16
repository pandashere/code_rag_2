from __future__ import annotations

import ast

from extractors.python.imports import collect_imports, normalize_relative_import



def test_normalize_relative_import_handles_regular_and_package_init_cases():
    assert normalize_relative_import('pkg.sub.mod', 'util', 1) == 'pkg.sub.util'
    assert normalize_relative_import('pkg.sub.mod', 'api', 2) == 'pkg.api'
    assert normalize_relative_import('pkg.sub', 'api', 1, is_package_init=True) == 'pkg.sub.api'
    assert normalize_relative_import('pkg.mod', 'oops', 5) is None



def test_collect_imports_marks_conditions_and_dynamic_imports():
    source = '''
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    import foo as bar
try:
    from .mod import baz
except ImportError:
    pass
mod = importlib.import_module("json")
other = __import__(name)
'''
    imports = collect_imports(ast.parse(source), 'pkg.sample')
    assert any(item.condition_tag == 'TYPE_CHECKING' and item.alias == 'bar' for item in imports)
    assert any(item.condition_tag == 'try_except' and item.imported_name == 'baz' for item in imports)
    assert any(item.is_dynamic and item.resolution_kind == 'dynamic_literal' and item.module_name == 'json' for item in imports)
    assert any(item.is_dynamic and item.resolution_kind == 'dynamic_unknown' for item in imports)
