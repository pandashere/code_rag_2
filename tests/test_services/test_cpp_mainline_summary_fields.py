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


def test_cpp_mainline_summary_includes_route_mode_flags(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_summary_flags_repo')
    repo = app.state.services['repo'].register('cpp_summary_flags_repo', repo_root)

    app.state.services['indexing'].start(repo['id'], mode='full')
    fetched = app.state.services['repo'].get(repo['id'])
    coverage = app.state.services['repo'].coverage(repo['id'])
    query = app.state.services['query'].search(repo['id'], 'main')

    for payload in (fetched['cpp_mainline_summary'], coverage['cpp_mainline_summary'], query['cpp_mainline_summary']):
        assert payload['legacy_extractor_mode'] == 'fallback_only'
        assert payload['experimental_extractors_enabled'] is False
