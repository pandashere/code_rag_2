from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'main.cpp').write_text('int main() { return 0; }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/main.cpp", "command": "clang++ -c src/main.cpp -o main.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_repo_get_and_list_expose_cpp_mainline_summary(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_repo_summary')
    repo = app.state.services['repo'].register('cpp_repo_summary', repo_root)

    fetched = app.state.services['repo'].get(repo['id'])
    listing = app.state.services['repo'].list(offset=0, limit=20)
    listed = next(item for item in listing['items'] if item['id'] == repo['id'])

    assert fetched['cpp_mainline_summary'] is not None
    assert fetched['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
    assert listed['cpp_mainline_summary'] is not None
    assert listed['cpp_mainline_summary']['semantic_mainline'] == 'clangd'
