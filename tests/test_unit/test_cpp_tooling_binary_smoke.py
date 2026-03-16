from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from extractors.cpp.extractor import CppExtractor


CPP_SOURCE = b'''#include "math.hpp"\nnamespace demo {\nclass Base { public: virtual int area() const { return 0; } };\nclass Calc : public Base { public: int area() const override { return 1; } int add(int a, int b) { return a + b; } };\nint multiply(int a, int b) {\n    return a * b;\n}\n}\n'''


def test_cpp_tooling_binary_real_smoke(tmp_path, monkeypatch):
    if shutil.which('cmake') is None or shutil.which('g++') is None:
        pytest.skip('cmake/g++ unavailable')

    build = subprocess.run(['python', 'scripts/build_cpp_tooling.py'], capture_output=True, text=True, check=False)
    if build.returncode != 0:
        pytest.skip('cpp tooling binary build unavailable in this environment')

    repo = tmp_path / 'repo'
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'math.cpp').write_bytes(CPP_SOURCE)
    (repo / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % repo.as_posix(),
        encoding='utf-8',
    )

    binary = Path('extractors/cpp/tooling/build/code_rag_cpp_observer').resolve()
    monkeypatch.setenv('CODE_RAG_CPP_TOOLING_BIN', binary.as_posix())

    extractor = CppExtractor(repo_id='repo_cpp', repo_root=repo.as_posix())
    result = extractor.extract('src/math.cpp', CPP_SOURCE)

    assert result.raw['extractor_kind'] == 'cpp_tooling_binary_observe_v1'
    qualified_names = {node.get('qualified_name') for node in result.graph_nodes if node.get('qualified_name')}
    edge_types = {edge.get('type') for edge in result.graph_edges}
    assert 'src.math.demo.multiply' in qualified_names
    assert 'src.math.demo.Calc' in qualified_names
    assert 'IMPORTS' in edge_types
