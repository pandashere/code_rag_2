from __future__ import annotations

import shutil
from pathlib import Path



def test_stale_xrepo_is_ignored_until_consumer_refresh(app, tmp_path):
    provider_src = Path('tests/fixtures/cross_repo_provider')
    consumer_src = Path('tests/fixtures/cross_repo_consumer')
    provider_root = tmp_path / 'provider'
    consumer_root = tmp_path / 'consumer'
    shutil.copytree(provider_src, provider_root, dirs_exist_ok=True)
    shutil.copytree(consumer_src, consumer_root, dirs_exist_ok=True)
    for git_dir in [provider_root / '.git', consumer_root / '.git']:
        if git_dir.exists():
            shutil.rmtree(git_dir)

    provider = app.state.services['repo'].register('provider', provider_root.as_posix())
    consumer = app.state.services['repo'].register('consumer', consumer_root.as_posix())
    app.state.services['indexing'].start(provider['id'])
    app.state.services['indexing'].start(consumer['id'])

    resolved = app.state.services['query'].resolve_cross_repo(consumer['id'], 'external_func')
    assert resolved['provider_repo_id'] == provider['id']
    assert resolved['target']['qualified_name'] == 'provider_pkg.api.external_func'

    provider_api = provider_root / 'provider_pkg' / 'api.py'
    provider_api.write_text('def external_func(value: int) -> int:\n    return value + 2\n', encoding='utf-8')
    provider_rerun = app.state.services['indexing'].start(provider['id'])
    assert provider_rerun['status'] == 'succeeded'

    metadata = app.state.services['repo'].metadata
    rows = metadata.fetch_all(
        'SELECT * FROM cross_repo_resolutions WHERE consumer_repo_id = ? AND provider_repo_id = ?',
        (consumer['id'], provider['id']),
    )
    assert rows and rows[0]['stale'] == 1

    stale_ignored = app.state.services['query'].resolve_cross_repo(consumer['id'], 'external_func')
    assert stale_ignored['provider_repo_id'] is None
    assert stale_ignored['target_symbol_id'] is None

    consumer_rerun = app.state.services['indexing'].start(consumer['id'])
    assert consumer_rerun['status'] == 'succeeded'

    refreshed = app.state.services['query'].resolve_cross_repo(consumer['id'], 'external_func')
    assert refreshed['provider_repo_id'] == provider['id']
    assert refreshed['target']['qualified_name'] == 'provider_pkg.api.external_func'
