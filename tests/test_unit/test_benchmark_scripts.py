from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def load_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_basic_benchmark_script_has_expected_schemes_and_tasks():
    module = load_module('scripts/run_opencode_comparison.py', 'bench_basic')
    task_ids = [item['id'] for item in module.TASKS]
    scheme_ids = [item[0] for item in module.SCHEMES]

    assert task_ids == ['T1', 'T2', 'T3', 'T4', 'T5', 'T6']
    assert scheme_ids == ['A_no_index', 'B_self_mcp', 'C_text_index', 'D_semantic_index']
    for _name, path in module.SCHEMES:
        assert Path(path).exists()


def test_advanced_benchmark_script_has_expected_schemes_and_tasks():
    module = load_module('scripts/run_opencode_comparison_advanced.py', 'bench_advanced')
    task_ids = [item['id'] for item in module.TASKS]
    scheme_ids = [item[0] for item in module.SCHEMES]

    assert task_ids == ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8', 'A9', 'A10', 'A11', 'A12']
    assert scheme_ids == ['A_no_index', 'B_self_mcp', 'C_text_index', 'D_semantic_index']
    for _name, path in module.SCHEMES:
        assert Path(path).exists()


def test_benchmark_scripts_manifest_shape(tmp_path, monkeypatch):
    module = load_module('scripts/run_opencode_comparison.py', 'bench_basic_run')
    outdir = tmp_path / 'out'
    monkeypatch.setattr(module, 'OUTDIR', outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    manifest = {'root': module.ROOT.as_posix(), 'tasks': module.TASKS, 'schemes': [name for name, _ in module.SCHEMES]}
    (outdir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    loaded = json.loads((outdir / 'manifest.json').read_text(encoding='utf-8'))

    assert loaded['root']
    assert loaded['tasks'][0]['id'] == 'T1'
    assert loaded['schemes'] == ['A_no_index', 'B_self_mcp', 'C_text_index', 'D_semantic_index']
