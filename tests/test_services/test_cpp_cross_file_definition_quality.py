from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'math.hpp').write_text(
        '#pragma once\n'
        'namespace demo {\n'
        'int multiply(int a, int b);\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'src' / 'math.cpp').write_text(
        '#include "math.hpp"\n'
        'namespace demo {\n'
        'int multiply(int a, int b) {\n'
        '    return a * b;\n'
        '}\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -Iinclude -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_header_qualified_name_can_resolve_source_definition(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_def_quality_repo')
    repo = app.state.services['repo'].register('cpp_def_quality_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    result = app.state.services['query'].definition(repo['id'], qualified_name='include.math.demo.multiply')
    qualified_names = [item['qualified_name'] for item in result['items']]

    assert 'include.math.demo.multiply' in qualified_names
    assert 'src.math.demo.multiply' in qualified_names
    assert result['items'][0]['qualified_name'] == 'src.math.demo.multiply'


def test_source_method_symbol_can_resolve_header_base_override(app, tmp_path):
    repo_root = tmp_path / 'cpp_override_alias_repo'
    (repo_root / 'include').mkdir(parents=True, exist_ok=True)
    (repo_root / 'src').mkdir(parents=True, exist_ok=True)
    (repo_root / 'include' / 'shape.hpp').write_text(
        '#pragma once\n'
        'namespace demo {\n'
        'class Base {\n'
        'public:\n'
        '    virtual int area() const;\n'
        '};\n'
        'class Square : public Base {\n'
        'public:\n'
        '    int area() const override;\n'
        '};\n'
        '}\n',
        encoding='utf-8',
    )
    (repo_root / 'src' / 'shape.cpp').write_text(
        '#include "shape.hpp"\n'
        'namespace demo {\n'
        'int Base::area() const { return 0; }\n'
        'int Square::area() const { return 1; }\n'
        '}\n',
        encoding='utf-8',
    )
    (repo_root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/shape.cpp", "command": "clang++ -Iinclude -c src/shape.cpp -o shape.o"}]' % repo_root.as_posix(),
        encoding='utf-8',
    )

    repo = app.state.services['repo'].register('cpp_override_alias_repo', repo_root.as_posix())
    app.state.services['indexing'].start(repo['id'], mode='full')

    derived = app.state.services['query'].definition(repo['id'], qualified_name='src.shape.demo.Square.area')
    overrides = app.state.services['query'].overrides(repo['id'], derived['items'][0]['symbol_id'], depth=1, limit=10)

    assert any(item['qualified_name'] == 'include.shape.demo.Base.area' for item in overrides['items'])


def test_source_class_placeholder_can_resolve_header_hierarchy(app, tmp_path):
    repo_root = tmp_path / 'cpp_source_class_alias_repo'
    (repo_root / 'include').mkdir(parents=True, exist_ok=True)
    (repo_root / 'src').mkdir(parents=True, exist_ok=True)
    (repo_root / 'include' / 'shape.hpp').write_text(
        '#pragma once\n'
        'namespace demo {\n'
        'class Base {\n'
        'public:\n'
        '    virtual int area() const;\n'
        '};\n'
        'class Square : public Base {\n'
        'public:\n'
        '    int area() const override;\n'
        '};\n'
        '}\n',
        encoding='utf-8',
    )
    (repo_root / 'src' / 'shape.cpp').write_text(
        '#include "shape.hpp"\n'
        'namespace demo {\n'
        'int Base::area() const { return 0; }\n'
        'int Square::area() const { return 1; }\n'
        '}\n',
        encoding='utf-8',
    )
    (repo_root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/shape.cpp", "command": "clang++ -Iinclude -c src/shape.cpp -o shape.o"}]' % repo_root.as_posix(),
        encoding='utf-8',
    )

    repo = app.state.services['repo'].register('cpp_source_class_alias_repo', repo_root.as_posix())
    app.state.services['indexing'].start(repo['id'], mode='full')

    source_square = app.state.services['query'].definition(repo['id'], qualified_name='src.shape.demo.Square')
    hierarchy = app.state.services['query'].hierarchy(repo['id'], source_square['items'][0]['symbol_id'], depth=1, limit=10)

    assert any(item['qualified_name'] == 'include.shape.demo.Base' for item in hierarchy['items']) or any(item['qualified_name'] == 'src.shape.demo.Base' for item in hierarchy['items'])
