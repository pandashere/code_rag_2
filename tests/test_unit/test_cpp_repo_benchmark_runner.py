from __future__ import annotations

import importlib.util
from pathlib import Path


def load_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_cpp_repo_benchmark_runner_defaults_exist():
    module = load_module('scripts/run_cpp_repo_benchmark.py', 'cpp_repo_bench')
    assert Path(module.DEFAULT_MANIFEST).exists()
    assert module.DEFAULT_OUTDIR
