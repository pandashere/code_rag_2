from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'include').mkdir(parents=True, exist_ok=True)
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'include' / 'shapes.hpp').write_text(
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
    (root / 'src' / 'shapes.cpp').write_text(
        '#include "shapes.hpp"\n'
        'namespace demo {\n'
        'int Base::area() const {\n'
        '    return 0;\n'
        '}\n'
        'int Square::area() const {\n'
        '    return 1;\n'
        '}\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "include/shapes.hpp", "command": "clang++ -Iinclude -c include/shapes.hpp -o shapes_h.o"},'
        '{"directory": "%s", "file": "src/shapes.cpp", "command": "clang++ -Iinclude -c src/shapes.cpp -o shapes.o"}]' % (root.as_posix(), root.as_posix()),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_repo_hierarchy_and_overrides_are_available(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_hierarchy_repo')
    repo = app.state.services['repo'].register('cpp_hierarchy_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    square = app.state.services['query'].definition(repo['id'], qualified_name='include.shapes.demo.Square')
    square_id = square['items'][0]['symbol_id']
    hierarchy = app.state.services['query'].hierarchy(repo['id'], square_id, depth=2, limit=10)

    base_method = app.state.services['query'].definition(repo['id'], qualified_name='include.shapes.demo.Base.area')
    derived_method = app.state.services['query'].definition(repo['id'], qualified_name='include.shapes.demo.Square.area')
    overrides = app.state.services['query'].overrides(repo['id'], derived_method['items'][0]['symbol_id'], depth=1, limit=10)

    assert any(item['qualified_name'] == 'include.shapes.demo.Base' for item in hierarchy['items'])
    assert any(item['qualified_name'] == 'include.shapes.demo.Base.area' for item in overrides['items'])
