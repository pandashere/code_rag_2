from __future__ import annotations


def test_cross_repo_resolution(app, provider_repo_path, consumer_repo_path):
    provider = app.state.services['repo'].register('provider', provider_repo_path)
    app.state.services['indexing'].start(provider['id'])
    consumer = app.state.services['repo'].register('consumer', consumer_repo_path)
    app.state.services['indexing'].start(consumer['id'])
    resolved = app.state.services['query'].resolve_cross_repo(consumer['id'], 'external_func')
    assert resolved['provider_repo_id'] == provider['id']
    assert resolved['target'] is not None
    assert resolved['target']['qualified_name'] == 'provider_pkg.api.external_func'
