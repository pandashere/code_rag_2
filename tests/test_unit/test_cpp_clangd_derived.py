from __future__ import annotations

from pathlib import Path

from config import AppConfig
from extractors.cpp.clangd_derived import apply_clangd_derived_graph
from extractors.cpp.fallback import CppFallbackExtractor


class _FakeClient:
    file_uri = Path('/tmp/repo/src/math.cpp').as_uri()
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None

    def initialize(self, root_path):
        return {'result': {}}

    def initialized(self):
        return None

    def did_open(self, file_path, language_id='cpp'):
        return None

    def prepare_call_hierarchy(self, file_path, line, character):
        return [{'name': 'node'}]

    def outgoing_calls(self, item):
        return [{'to': {'name': 'helper', 'detail': 'src.math', 'uri': self.file_uri}}]

    def prepare_type_hierarchy(self, file_path, line, character):
        return []

    def type_hierarchy_supertypes(self, item):
        return []

    def type_hierarchy_subtypes(self, item):
        return []

    def declaration(self, file_path, line, character):
        return []

    def shutdown(self):
        return None


def test_apply_clangd_derived_graph_adds_call_edges(monkeypatch, tmp_path):
    repo_root = tmp_path / 'repo'
    (repo_root / 'src').mkdir(parents=True, exist_ok=True)
    source = 'int helper() { return 1; }\nint multiply() { return helper(); }\n'
    extractor = CppFallbackExtractor('repo_test')
    result = extractor.extract('src/math.cpp', source.encode('utf-8'), repo_root=repo_root.as_posix(), compile_command=type('C', (), {'command_hash': 'abc', 'arguments': ['clang++', '-c', 'src/math.cpp']})())
    result.raw['compile_db_path'] = 'compile_commands.json'

    _FakeClient.file_uri = (repo_root / 'src' / 'math.cpp').resolve().as_uri()

    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.probe', lambda self: {'status': 'clangd_ready'})
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.locate', lambda self: Path('/tmp/fake-clangd'))
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdLspClient', _FakeClient)

    enriched = apply_clangd_derived_graph(result, repo_root.as_posix(), AppConfig().cpp)

    assert enriched.raw['graph_derivation'] == 'clangd_derived'
    assert enriched.raw['tu_observation']['clangd_derived'] is True
    assert enriched.raw['tu_observation']['derived_edge_count'] >= 1
    assert any(edge['properties'].get('origin') == 'clangd_direct' for edge in enriched.graph_edges if edge['type'] == 'CALLS')
