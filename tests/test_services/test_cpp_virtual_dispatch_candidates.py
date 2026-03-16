from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'dispatch.cpp').write_text(
        'namespace demo {\n'
        'class Base {\n'
        'public:\n'
        '    virtual int area() const { return 0; }\n'
        '};\n'
        'class Square : public Base {\n'
        'public:\n'
        '    int area() const override { return 1; }\n'
        '};\n'
        'int run(Base* shape) {\n'
        '    return shape->area();\n'
        '}\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/dispatch.cpp", "command": "clang++ -c src/dispatch.cpp -o dispatch.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_virtual_dispatch_produces_candidate_callees(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_virtual_dispatch_repo')
    repo = app.state.services['repo'].register('cpp_virtual_dispatch_repo', repo_root)
    app.state.services['indexing'].start(repo['id'], mode='full')

    run_def = app.state.services['query'].definition(repo['id'], qualified_name='src.dispatch.demo.run')
    run_symbol_id = run_def['items'][0]['symbol_id']
    callees = app.state.services['query'].callees(repo['id'], run_symbol_id, depth=1, include_candidates=True, limit=10)

    qualified_names = {item['qualified_name'] for item in callees['items']}
    assert 'src.dispatch.demo.Base.area' in qualified_names
    assert 'src.dispatch.demo.Square.area' in qualified_names
