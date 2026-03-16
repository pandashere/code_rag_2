from __future__ import annotations

from pathlib import Path


def build_cpp_repo(root: Path) -> str:
    (root / 'src').mkdir(parents=True, exist_ok=True)
    (root / 'src' / 'math.cpp').write_text('int multiply(int a, int b) { return a * b; }\n', encoding='utf-8')
    (root / 'compile_commands.json').write_text(
        '[{"directory": "%s", "file": "src/math.cpp", "command": "clang++ -c src/math.cpp -o math.o"}]' % root.as_posix(),
        encoding='utf-8',
    )
    return root.as_posix()


def test_cpp_language_support_exposes_legacy_extractor_mode(app, tmp_path):
    repo_root = build_cpp_repo(tmp_path / 'cpp_legacy_repo')
    repo = app.state.services['repo'].register('cpp_legacy_repo', repo_root)
    fetched = app.state.services['repo'].get(repo['id'])

    assert fetched['language_support']['cpp']['legacy_extractor_mode'] == 'fallback_only'
    assert fetched['language_support']['cpp']['experimental_extractors_enabled'] is False
