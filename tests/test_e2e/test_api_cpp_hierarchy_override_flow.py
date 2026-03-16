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


def test_api_cpp_hierarchy_and_overrides(client, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_hierarchy_api_repo')
    registered = client.post('/repos', json={'name': 'cpp_hierarchy_api', 'root_path': repo_root}).json()
    client.post(f"/repos/{registered['id']}/index", json={'mode': 'full'})

    square = client.post(f"/repos/{registered['id']}/graph/definition", json={'qualified_name': 'include.shapes.demo.Square'}).json()
    base_method = client.post(f"/repos/{registered['id']}/graph/definition", json={'qualified_name': 'include.shapes.demo.Base.area'}).json()
    derived_method = client.post(f"/repos/{registered['id']}/graph/definition", json={'qualified_name': 'include.shapes.demo.Square.area'}).json()

    hierarchy = client.post(
        f"/repos/{registered['id']}/graph/hierarchy",
        json={'class_symbol_id': square['items'][0]['symbol_id'], 'depth': 2, 'max_results': 10},
    ).json()
    overrides = client.post(
        f"/repos/{registered['id']}/graph/overrides",
        json={'symbol_id': derived_method['items'][0]['symbol_id'], 'depth': 1, 'max_results': 10},
    ).json()

    assert any(item['qualified_name'] == 'include.shapes.demo.Base' for item in hierarchy['items'])
    assert any(item['qualified_name'] == 'include.shapes.demo.Base.area' for item in overrides['items'])
