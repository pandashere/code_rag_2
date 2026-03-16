from __future__ import annotations

import ast

from extractors.python.parser import decorator_aware_lineno, detect_and_decode, module_name_from_path



def test_module_name_from_path_supports_src_root_and_package_init():
    assert module_name_from_path('src/pkg/mod.py', ['src']) == 'pkg.mod'
    assert module_name_from_path('pkg/__init__.py') == 'pkg'



def test_detect_and_decode_supports_pep263_encoding():
    content = b"# -*- coding: latin-1 -*-\nname = 'caf\xe9'\n"
    decoded = detect_and_decode(content)
    assert 'café' in decoded



def test_decorator_aware_lineno_uses_first_decorator_line():
    tree = ast.parse('@dec1\n@dec2\ndef greet():\n    return 1\n')
    func = tree.body[0]
    assert decorator_aware_lineno(func) == 1
