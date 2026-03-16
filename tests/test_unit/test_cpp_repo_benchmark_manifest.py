from __future__ import annotations

import json
from pathlib import Path


def test_cpp_repo_benchmark_manifest_shape():
    manifest = json.loads(Path('benchmarks/cpp_repo_benchmark_manifest.json').read_text(encoding='utf-8'))
    tracks = {item['id'] for item in manifest['tracks']}
    schemes = [item['id'] for item in manifest['schemes']]
    repos = {item['id'] for item in manifest['repositories']}

    assert tracks == {'public_known', 'low_leakage_public'}
    assert schemes == ['A_no_index', 'B_self_mcp_clangd_mainline', 'B2_self_mcp_graph_legacy', 'C_text_index', 'D_semantic_index']
    assert {'fmt_public', 'protobuf_public', 'hiredis_low_leakage', 'pugixml_low_leakage'} <= repos
    for repo in manifest['repositories']:
        assert repo['tasks']
        assert repo['prepare']['type'] == 'cmake'
