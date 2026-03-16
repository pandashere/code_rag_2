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


def test_cpp_coverage_reports_clangd_derived_graph(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_derived_repo')
    repo = app.state.services['repo'].register('cpp_derived_repo', repo_root)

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

    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.probe', lambda self: {'status': 'clangd_ready'})
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.locate', lambda self: Path('/tmp/fake-clangd'))
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdLspClient', _FakeClient)

    app.state.services['indexing'].start(repo['id'], mode='full')
    coverage = app.state.services['repo'].coverage(repo['id'])

    assert coverage['language_support']['cpp']['derived_graph_status'] == 'clangd_derived'
    assert coverage['tu_observation_summary']['clangd_derived_files'] >= 1
    file_entries = coverage['tu_observation_summary']['files']
    assert any(int(item.get('declaration_hint_count') or 0) >= 1 for item in file_entries) or coverage['tu_observation_summary']['total_derived_edges'] >= 1
