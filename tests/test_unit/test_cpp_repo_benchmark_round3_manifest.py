from __future__ import annotations

import json
from pathlib import Path


def test_cpp_repo_benchmark_round3_manifest_shape():
    manifest = json.loads(Path('benchmarks/cpp_repo_benchmark_manifest_round3.json').read_text(encoding='utf-8'))
    assert {item['id'] for item in manifest['tracks']} == {'low_leakage_public'}
    assert [item['id'] for item in manifest['schemes']] == [
        'A_no_index',
        'B_self_mcp_clangd_mainline',
        'B2_self_mcp_graph_legacy',
        'C_text_index',
        'D_semantic_index',
    ]
    repos = {item['id']: item for item in manifest['repositories']}
    assert set(repos) == {'hiredis_low_leakage', 'pugixml_low_leakage'}
    assert [task['id'] for task in repos['hiredis_low_leakage']['tasks']] == ['HRW1', 'HRW2', 'HRW3', 'HRW4']
    assert [task['id'] for task in repos['pugixml_low_leakage']['tasks']] == ['PXW1', 'PXW2', 'PXW3', 'PXW4']
