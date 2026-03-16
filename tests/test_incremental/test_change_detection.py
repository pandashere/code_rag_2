from __future__ import annotations

from pathlib import Path


def test_incremental_reindex_after_change(app, temp_git_repo):
    repo = app.state.services['repo'].register('temp', temp_git_repo)
    first = app.state.services['indexing'].start(repo['id'])
    assert first['status'] == 'succeeded'
    consumer = Path(temp_git_repo) / 'pkg' / 'consumer.py'
    consumer.write_text(consumer.read_text(encoding='utf-8') + '\n# comment\n', encoding='utf-8')
    second = app.state.services['indexing'].start(repo['id'])
    assert second['status'] == 'succeeded'
    assert second['stats_json']['files_processed'] >= 1
