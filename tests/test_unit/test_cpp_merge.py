from __future__ import annotations

from extractors.cpp.merge import merge_cpp_extract_results
from extractors.models import ExtractResult


def _result(signature: str, line_start: int):
    return ExtractResult(
        file_path='src/math.cpp',
        module_name='src.math',
        language='cpp',
        content_hash='hash',
        size_bytes=10,
        parse_status='ok',
        parse_error=None,
        active_version='v1',
        graph_nodes=[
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
                'line_start': line_start,
                'line_end': line_start + 1,
                'signature': signature,
                'version_hash': 'vh',
                'metadata': {'language': 'cpp'},
            }
        ],
        graph_edges=[],
        chunks=[],
        warnings=['cpp_clang_ast'],
        raw={'extractor_kind': 'cpp_clang_ast'},
    )


class _Cmd:
    def __init__(self, h: str):
        self.command_hash = h


def test_merge_cpp_extract_results_records_conflict_metadata():
    merged = merge_cpp_extract_results(
        [
            {'command': _Cmd('hash1'), 'ast_result': {'ast_kind': 'TranslationUnitDecl'}, 'result': _result('int (int, int)', 2)},
            {'command': _Cmd('hash2'), 'ast_result': {'ast_kind': 'TranslationUnitDecl'}, 'result': _result('long (int, int)', 5)},
        ]
    )

    assert 'cpp_tu_merge_conflict' in merged.warnings
    assert merged.raw['tu_observation']['merge_conflict'] is True
    assert 'signature_mismatch' in merged.raw['tu_observation']['conflict_kinds']
    assert merged.raw['tu_observation']['observation_count'] == 2
