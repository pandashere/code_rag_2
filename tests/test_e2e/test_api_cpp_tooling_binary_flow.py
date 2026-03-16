from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'math.hpp').write_text(
        '#pragma once\n'
        'namespace demo {\n'
        'class Calc {\n'
        'public:\n'
        '    int add(int a, int b);\n'
        '};\n'
        'int multiply(int a, int b);\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'src' / 'math.cpp').write_text(
        '#include "math.hpp"\n'
        'namespace demo {\n'
        'int Calc::add(int a, int b) { return a + b; }\n'
        'int multiply(int a, int b) { return a * b; }\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -Iinclude -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_api_cpp_tooling_binary_path(client, monkeypatch, tmp_path):
    if shutil.which('cmake') is None or shutil.which('g++') is None:
        pytest.skip('cmake/g++ unavailable')

    build = subprocess.run(['python', 'scripts/build_cpp_tooling.py'], capture_output=True, text=True, check=False)
    if build.returncode != 0:
        pytest.skip('cpp tooling binary build unavailable in this environment')

    binary = Path('extractors/cpp/tooling/build/code_rag_cpp_observer').resolve()
    monkeypatch.setenv('CODE_RAG_CPP_TOOLING_BIN', binary.as_posix())

    repo_root = build_cpp_repo(tmp_path / 'cpp_tooling_api_repo')
    registered = client.post('/repos', json={'name': 'cpp_tooling_api_repo', 'root_path': repo_root}).json()
    run = client.post(f"/repos/{registered['id']}/index", json={'mode': 'full'}).json()
    definition = client.post(
        f"/repos/{registered['id']}/graph/definition",
        json={'qualified_name': 'src.math.demo.multiply'},
    ).json()
    overview = client.get(f"/repos/{registered['id']}/architecture/overview", params={'max_items': 5}).json()

    assert run['status'] == 'succeeded'
    assert definition['items']
    assert any(item['qualified_name'] == 'src.math.demo.multiply' for item in definition['items'])
    assert overview['hot_modules']
