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


def test_cpp_context_exposes_related_override_symbols(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_context_related_repo')
    repo = app.state.services['repo'].register('cpp_context_related_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    result = app.state.services['query'].context(repo['id'], 'src.shape.demo.Square.area', token_budget=400)

    assert result['items']
    related = {item['qualified_name'] for item in result.get('related_symbols', [])}
    assert 'include.shape.demo.Base.area' in related or 'src.shape.demo.Base.area' in related
