from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('int helper() { return 1; }\nint multiply() { return helper(); }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_definition_prefers_clangd_metadata_over_fallback_markers(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_query_mainline_repo')
    repo = app.state.services['repo'].register('cpp_query_mainline_repo', repo_root)

    class _FakeClient:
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
            return [{'to': {'name': 'helper', 'detail': 'src.math', 'uri': Path(repo_root, 'src', 'math.cpp').resolve().as_uri()}}]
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

    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.probe', lambda self: {'status': 'clangd_ready', 'binary': '/tmp/fake-clangd'})
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.locate', lambda self: Path('/tmp/fake-clangd'))
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdLspClient', _FakeClient)

    app.state.services['indexing'].start(repo['id'], mode='full')
    monkeypatch.setenv('CODE_RAG_CPP_BACKEND', 'graph')

    result = app.state.services['query'].definition(repo['id'], qualified_name='src.math.multiply')

    assert result['items']
    metadata = result['items'][0].get('metadata') or {}
    assert metadata.get('semantic_backend') == 'clangd'
    assert metadata.get('derived_graph_status') == 'clangd_derived'
    assert 'limitation' not in metadata
