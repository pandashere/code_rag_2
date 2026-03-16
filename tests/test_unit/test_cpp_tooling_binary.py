from __future__ import annotations

from pathlib import Path

from config import CppConfig
from extractors.cpp.compile_db import CompileCommand
from extractors.cpp.tooling_binary import CppToolingBinary


FAKE_BINARY = '''#!/usr/bin/env python3
import json, sys
if len(sys.argv) > 1 and sys.argv[1] == '--version':
    print('code_rag_cpp_observer libtooling-enabled 0.5')
    raise SystemExit(0)
if len(sys.argv) > 1 and sys.argv[1] == '--stdin-command':
    payload = json.loads(sys.stdin.read())
    print(json.dumps({'mode': 'observe_v1', 'result': {'language': 'cpp', 'graph_nodes': [], 'graph_edges': [], 'chunks': []}}))
    raise SystemExit(0)
raise SystemExit(2)
'''


def test_cpp_tooling_binary_probe_and_observe(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    binary = tmp_path / 'fake_cpp_observer.py'
    binary.write_text(FAKE_BINARY, encoding='utf-8')
    binary.chmod(0o755)
    monkeypatch.setenv('CODE_RAG_CPP_TOOLING_BIN', binary.as_posix())

    wrapper = CppToolingBinary(repo.as_posix(), CppConfig())
    probe = wrapper.probe()
    observed = wrapper.observe(CompileCommand(directory=repo.as_posix(), file='src/main.cpp', arguments=['clang++', '-c', 'src/main.cpp']))

    assert probe['status'] == 'tooling_binary_ready'
    assert probe['libtooling_enabled'] is True
    assert observed['status'] == 'ok'
    assert observed['mode'] == 'observe_v1'


def test_cpp_tooling_binary_runtime_env_includes_library_paths(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    libdir = tmp_path / 'libdir'
    libdir.mkdir(parents=True, exist_ok=True)
    cfg = CppConfig(tooling_runtime_library_candidates=[libdir.as_posix()])
    wrapper = CppToolingBinary(repo.as_posix(), cfg)

    env = wrapper._runtime_env()

    assert libdir.as_posix() in env.get('LD_LIBRARY_PATH', '')
