from __future__ import annotations

from pathlib import Path


def test_cpp_tooling_scaffold_files_exist():
    assert Path('extractors/cpp/tooling/CMakeLists.txt').exists()
    assert Path('extractors/cpp/tooling/code_rag_cpp_observer.cpp').exists()
    assert Path('scripts/build_cpp_tooling.py').exists()
    assert Path('scripts/inspect_cpp_ast.py').exists()
