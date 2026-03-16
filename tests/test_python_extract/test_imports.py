from __future__ import annotations


def test_register_and_index_basic_repo(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    run = app.state.services['indexing'].start(repo['id'])
    assert run['status'] == 'succeeded'
    definition = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.greet')
    assert definition['items']
    assert definition['items'][0]['qualified_name'] == 'pkg.core.greet'
