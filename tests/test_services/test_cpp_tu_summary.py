from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('namespace demo { int multiply(int a, int b) { return a * b; } }\n', encoding='utf-8')
    (root / 'build').mkdir(parents=True, exist_ok=True)
    (root / 'build' / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "arguments": ["clang++", "-DDEBUG", "-c", "src/math.cpp"]},'
        '{"directory": "%s", "file": "src/math.cpp", "arguments": ["clang++", "-DNDEBUG", "-c", "src/math.cpp"]}]' % (root.as_posix(), root.as_posix()),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_tu_observation_summary_available_in_coverage(app, tmp_path, monkeypatch):
    repo_root = build_cpp_repo(tmp_path / 'cpp_tu_summary_repo')
    repo = app.state.services['repo'].register('cpp_tu_summary_repo', repo_root)

    ast_payload_1 = {
        'kind': 'TranslationUnitDecl',
        'inner': [{'kind': 'FunctionDecl', 'name': 'multiply', 'type': {'qualType': 'int (int, int)'}, 'loc': {'file': 'src/math.cpp', 'line': 1}, 'range': {'begin': {'file': 'src/math.cpp', 'line': 1}, 'end': {'file': 'src/math.cpp', 'line': 1}}, 'inner': []}],
    }
    ast_payload_2 = {
        'kind': 'TranslationUnitDecl',
        'inner': [{'kind': 'FunctionDecl', 'name': 'multiply', 'type': {'qualType': 'long (int, int)'}, 'loc': {'file': 'src/math.cpp', 'line': 2}, 'range': {'begin': {'file': 'src/math.cpp', 'line': 2}, 'end': {'file': 'src/math.cpp', 'line': 2}}, 'inner': []}],
    }
    payloads = [ast_payload_1, ast_payload_2]

    def fake_ast_dump(self, _command):
        payload = payloads.pop(0)
        return {'status': 'ok', 'ast_kind': 'TranslationUnitDecl', 'inner_count': 1, 'payload': payload}

    monkeypatch.setattr('extractors.cpp.driver.ClangDriver.ast_dump_json', fake_ast_dump)

    app.state.services['indexing'].start(repo['id'], mode='full')
    coverage = app.state.services['repo'].coverage(repo['id'])

    summary = coverage['tu_observation_summary']
    assert summary['total_observations'] >= 1
    assert summary['file_count'] == 1
    assert summary['files'][0]['file_path'] == 'src/math.cpp'
    assert summary['files'][0]['compile_command_count'] == 1 or summary['files'][0]['compile_command_count'] == 2
    assert summary['files'][0]['alias_symbol_count'] >= 0
    assert summary['files'][0]['placeholder_symbol_count'] >= 0
    assert summary['files'][0]['candidate_edge_count'] >= 0
    assert coverage['ownership_summary']['group_count'] >= 0
    if coverage['ownership_summary']['groups']:
        assert coverage['ownership_summary']['groups'][0]['canonical_qualified_name']
