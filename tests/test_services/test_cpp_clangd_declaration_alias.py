from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'api.hpp').write_text('class Api { public: int ping(); };\n', encoding='utf-8')
    (root / 'src' / 'impl.cpp').write_text('#include "api.hpp"\nint Api::ping() { return 1; }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/impl.cpp", "command": "clang++ -Iinclude -c src/impl.cpp -o impl.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_clangd_declaration_hints_are_recorded(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_decl_alias_repo')
    repo = app.state.services['repo'].register('cpp_decl_alias_repo', repo_root)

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
            return []
        def outgoing_calls(self, item):
            return []
        def prepare_type_hierarchy(self, file_path, line, character):
            return []
        def type_hierarchy_supertypes(self, item):
            return []
        def type_hierarchy_subtypes(self, item):
            return []
        def declaration(self, file_path, line, character):
            return [{'uri': Path(repo_root, 'include', 'api.hpp').resolve().as_uri(), 'range': {'start': {'line': 0, 'character': 0}}}]
        def shutdown(self):
            return None

    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.probe', lambda self: {'status': 'clangd_ready'})
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdBackend.locate', lambda self: Path('/tmp/fake-clangd'))
    monkeypatch.setattr('extractors.cpp.clangd_derived.ClangdLspClient', _FakeClient)

    app.state.services['indexing'].start(repo['id'], mode='full')
    coverage = app.state.services['repo'].coverage(repo['id'])

    assert coverage['language_support']['cpp']['derived_graph_status'] == 'clangd_derived'
    assert any(int(item.get('declaration_hint_count') or 0) >= 1 for item in coverage['tu_observation_summary']['files'])
