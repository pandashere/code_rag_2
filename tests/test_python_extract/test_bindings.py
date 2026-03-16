from __future__ import annotations


def test_native_binding_detection(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    symbol = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.use_ctypes')['items'][0]['symbol_id']
    bindings = app.state.services['query'].native_binding(repo['id'], symbol)['items']
    assert bindings
    assert bindings[0]['binding_kind'] == 'ctypes'
    assert bindings[0]['native_symbol_hint'] == 'SSL_read'
