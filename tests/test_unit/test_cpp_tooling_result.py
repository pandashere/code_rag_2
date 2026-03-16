from __future__ import annotations

from extractors.cpp.tooling_result import extract_result_from_observe_v1


def test_extract_result_from_observe_v1_builds_result_and_chunks():
    payload = {
        'language': 'cpp',
        'module_name': 'src.math',
        'graph_nodes': [
            {
                'id': 'sym1',
                'labels': ['Symbol', 'Function'],
                'repo_id': 'repo',
                'file_path': 'src/math.cpp',
                'module_name': 'src.math',
                'symbol_id': 'sym1',
                'kind': 'function',
                'name': 'multiply',
                'qualpath': 'demo.multiply',
                'qualified_name': 'src.math.demo.multiply',
                'line_start': 1,
                'line_end': 2,
                'signature': 'int multiply(int a, int b)',
                'version_hash': 'v1',
                'metadata': {'language': 'cpp'},
            }
        ],
        'graph_edges': [],
        'chunks': [
            {
                'symbol_id': 'sym1',
                'qualified_name': 'src.math.demo.multiply',
                'chunk_type': 'function',
                'line_start': 1,
                'line_end': 2,
                'content': 'int multiply(int a, int b) { return a * b; }',
            }
        ],
    }

    result = extract_result_from_observe_v1('repo', 'src/math.cpp', b'int multiply(int a, int b) { return a * b; }\n', payload)

    assert result.language == 'cpp'
    assert result.graph_nodes[0]['qualified_name'] == 'src.math.demo.multiply'
    assert result.chunks[0].qualified_name == 'src.math.demo.multiply'
