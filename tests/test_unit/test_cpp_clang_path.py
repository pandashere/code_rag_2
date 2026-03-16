from __future__ import annotations

from extractors.cpp.extractor import CppExtractor


CPP_SOURCE = b'''namespace demo {\nint multiply(int a, int b) {\n    return a * b;\n}\n}\n'''

AST_PAYLOAD = {
    'kind': 'TranslationUnitDecl',
    'inner': [
        {
            'kind': 'NamespaceDecl',
            'name': 'demo',
            'loc': {'file': 'src/math.cpp', 'line': 1},
            'range': {'begin': {'file': 'src/math.cpp', 'line': 1}, 'end': {'file': 'src/math.cpp', 'line': 4}},
            'inner': [
                {
                    'kind': 'FunctionDecl',
                    'name': 'multiply',
                    'type': {'qualType': 'int (int, int)'},
                    'loc': {'file': 'src/math.cpp', 'line': 2},
                    'range': {'begin': {'file': 'src/math.cpp', 'line': 2}, 'end': {'file': 'src/math.cpp', 'line': 4}},
                    'inner': [],
                }
            ],
        }
    ],
}


def test_cpp_extractor_prefers_clang_ast_when_available(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'math.cpp').write_bytes(CPP_SOURCE)
    (repo / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % repo.as_posix(),
        encoding='utf-8',
    )

    monkeypatch.setenv('CODE_RAG_CPP_USE_CLANG_AST', '1')
    monkeypatch.setenv('CODE_RAG_CPP_ENABLE_EXPERIMENTAL_EXTRACTORS', '1')
    monkeypatch.setenv('CODE_RAG_CPP_ENABLE_EXPERIMENTAL_EXTRACTORS', '1')
    extractor = CppExtractor(repo_id='repo_cpp', repo_root=repo.as_posix())
    monkeypatch.setattr(extractor.driver, 'ast_dump_json', lambda _command: {'status': 'ok', 'payload': AST_PAYLOAD})

    result = extractor.extract('src/math.cpp', CPP_SOURCE)

    qualified_names = {node.get('qualified_name') for node in result.graph_nodes if 'Symbol' in node.get('labels', [])}
    assert result.warnings == ['cpp_clang_ast']
    assert 'src.math.demo.multiply' in qualified_names



def test_cpp_extractor_prefers_tooling_binary_observe_v1_when_available(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    (repo / 'src').mkdir(parents=True, exist_ok=True)
    (repo / 'src' / 'math.cpp').write_bytes(CPP_SOURCE)
    (repo / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % repo.as_posix(),
        encoding='utf-8',
    )

    monkeypatch.setenv('CODE_RAG_CPP_ENABLE_EXPERIMENTAL_EXTRACTORS', '1')
    extractor = CppExtractor(repo_id='repo_cpp', repo_root=repo.as_posix())
    monkeypatch.setattr(extractor.tooling_binary, 'probe', lambda: {'status': 'tooling_binary_ready', 'binary': '/tmp/fake'})
    monkeypatch.setattr(extractor.tooling_binary, 'observe', lambda _command: {
        'status': 'ok',
        'mode': 'observe_v1',
        'result': {
            'language': 'cpp',
            'module_name': 'src.math',
            'graph_nodes': [{
                'id': 'sym1',
                'labels': ['Symbol', 'Function'],
                'repo_id': 'repo_cpp',
                'file_path': 'src/math.cpp',
                'module_name': 'src.math',
                'symbol_id': 'sym1',
                'kind': 'function',
                'name': 'multiply',
                'qualpath': 'demo.multiply',
                'qualified_name': 'src.math.demo.multiply',
                'line_start': 2,
                'line_end': 4,
                'signature': 'int multiply(int a, int b)',
                'version_hash': 'v1',
                'metadata': {'language': 'cpp'},
            }],
            'graph_edges': [],
            'chunks': [],
            'module_dependencies': [],
        },
    })

    result = extractor.extract('src/math.cpp', CPP_SOURCE)

    qualified_names = {node.get('qualified_name') for node in result.graph_nodes if 'Symbol' in node.get('labels', [])}
    assert result.raw['extractor_kind'] == 'cpp_tooling_binary_observe_v1'
    assert 'src.math.demo.multiply' in qualified_names
