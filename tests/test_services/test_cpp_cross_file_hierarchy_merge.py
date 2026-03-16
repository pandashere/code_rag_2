from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'shape.hpp').write_text(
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
    (root / 'src' / 'shape.cpp').write_text(
        '#include "shape.hpp"\n'
        'namespace demo {\n'
        'int Base::area() const { return 0; }\n'
        'int Square::area() const { return 1; }\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/shape.cpp", "command": "clang++ -Iinclude -c src/shape.cpp -o shape.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cross_file_hierarchy_merge_connects_source_and_header_symbols(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_cross_file_hierarchy_repo')
    repo = app.state.services['repo'].register('cpp_cross_file_hierarchy_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    source_square = app.state.services['query'].definition(repo['id'], qualified_name='src.shape.demo.Square')
    source_square_id = source_square['items'][0]['symbol_id']
    hierarchy = app.state.services['query'].hierarchy(repo['id'], source_square_id, depth=2, limit=10)

    qualified_names = {item['qualified_name'] for item in hierarchy['items']}
    assert 'include.shape.demo.Base' in qualified_names or 'src.shape.demo.Base' in qualified_names

    source_method = app.state.services['query'].definition(repo['id'], qualified_name='src.shape.demo.Square.area')
    overrides = app.state.services['query'].overrides(repo['id'], source_method['items'][0]['symbol_id'], depth=2, limit=10)
    override_names = {item['qualified_name'] for item in overrides['items']}
    assert 'include.shape.demo.Base.area' in override_names or 'src.shape.demo.Base.area' in override_names
