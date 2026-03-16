from __future__ import annotations

from pathlib import Path


def test_cpp_observer_source_contains_libtooling_entrypoints():
    source = Path('extractors/cpp/tooling/code_rag_cpp_observer.cpp').read_text(encoding='utf-8')
    assert 'CODE_RAG_CPP_TOOLING_WITH_LIBTOOLING' in source
    assert 'clang/Tooling/Tooling.h' in source
    assert 'runToolOnCodeWithArgs' in source
