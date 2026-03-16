from __future__ import annotations

import json

import pytest

from scripts import manage_repos



def test_resolve_symbol_id_or_raise(app, basic_repo_path):
    repo = app.state.services['repo'].register('cli_basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    symbol_id = manage_repos.resolve_symbol_id_or_raise(app, repo['id'], qualified_name='pkg.consumer.run')
    assert symbol_id
    with pytest.raises(manage_repos.CLIError):
        manage_repos.resolve_symbol_id_or_raise(app, repo['id'])



def test_cmd_callees_outputs_json(app, basic_repo_path, capsys):
    repo = app.state.services['repo'].register('cli_calls', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    manage_repos.cmd_callees(app, repo['id'], symbol_id=None, qualified_name='pkg.consumer.run', include_candidates=True, max_results=10, depth=2)
    out = capsys.readouterr().out
    payload = json.loads(out)
    names = {item['qualified_name'] for item in payload['items']}
    assert 'pkg.core.Greeter.greet' in names



def test_cmd_context_outputs_callers(app, basic_repo_path, capsys):
    repo = app.state.services['repo'].register('cli_context', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    manage_repos.cmd_context(app, repo['id'], 'pkg.core.greet', token_budget=400, follow_cross_repo=False)
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert any(item['qualified_name'] == 'pkg.core.Greeter.greet' for item in payload['callers'])



def test_cmd_xrepo_and_native_binding(app, provider_repo_path, consumer_repo_path, basic_repo_path, capsys):
    provider = app.state.services['repo'].register('cli_provider', provider_repo_path)
    consumer = app.state.services['repo'].register('cli_consumer', consumer_repo_path)
    basic = app.state.services['repo'].register('cli_basic_bind', basic_repo_path)
    app.state.services['indexing'].start(provider['id'])
    app.state.services['indexing'].start(consumer['id'])
    app.state.services['indexing'].start(basic['id'])

    manage_repos.cmd_xrepo(app, consumer['id'], 'external_func')
    xrepo_payload = json.loads(capsys.readouterr().out)
    assert xrepo_payload['provider_repo_id'] == provider['id']
    assert xrepo_payload['target']['qualified_name'] == 'provider_pkg.api.external_func'

    manage_repos.cmd_native_binding(app, basic['id'], symbol_id=None, qualified_name='pkg.core.use_ctypes')
    native_payload = json.loads(capsys.readouterr().out)
    assert native_payload['items'][0]['binding_kind'] == 'ctypes'
