from __future__ import annotations

import importlib.util
from pathlib import Path


def load_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_build_cpp_tooling_script_honors_libtooling_env(monkeypatch, tmp_path):
    module = load_module('scripts/build_cpp_tooling.py', 'build_cpp_tooling_mod')
    monkeypatch.setenv('CODE_RAG_CPP_TOOLING_BUILD_DIR', str(tmp_path / 'build'))
    monkeypatch.setenv('CODE_RAG_CPP_TOOLING_ENABLE_CLANG', '1')
    monkeypatch.setenv('CODE_RAG_CPP_TOOLING_LLVM_DIR', '/tmp/llvm')
    monkeypatch.setenv('CODE_RAG_CPP_TOOLING_CLANG_DIR', '/tmp/clang')
    monkeypatch.setattr(module.shutil, 'which', lambda cmd: '/usr/bin/cmake' if cmd == 'cmake' else None)

    calls = []

    class _Result:
        def __init__(self, returncode=0):
            self.returncode = returncode
            self.stdout = ''
            self.stderr = ''

    def fake_run(args, **kwargs):
        calls.append(args)
        if '--build' not in args:
            return _Result(0)
        Path(tmp_path / 'build' / 'code_rag_cpp_observer').parent.mkdir(parents=True, exist_ok=True)
        Path(tmp_path / 'build' / 'code_rag_cpp_observer').write_text('', encoding='utf-8')
        return _Result(0)

    monkeypatch.setattr(module.subprocess, 'run', fake_run)

    assert module.main() == 0
    configure = calls[0]
    assert '-DCODE_RAG_ENABLE_LIBTOOLING=ON' in configure
    assert '-DLLVM_DIR=/tmp/llvm' in configure
    assert '-DClang_DIR=/tmp/clang' in configure
