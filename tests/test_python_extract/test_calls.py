from __future__ import annotations


def test_call_graph_resolves_constructor_and_method(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    run_symbol = app.state.services['query'].definition(repo['id'], qualified_name='pkg.consumer.run')['items'][0]['symbol_id']
    callees = app.state.services['query'].callees(repo['id'], run_symbol, include_candidates=True)['items']
    names = {item['qualified_name'] for item in callees}
    assert 'pkg.core.Greeter' in names
    assert 'pkg.core.Greeter.greet' in names
    method_symbol = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.Greeter.greet')['items'][0]['symbol_id']
    callers = app.state.services['query'].callers(repo['id'], method_symbol, include_candidates=True)['items']
    assert any(item['qualified_name'] == 'pkg.consumer.run' for item in callers)


def test_context_for_module_function_includes_method_caller(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic_ctx', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    greet_symbol = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.greet')['items'][0]['symbol_id']
    callers = app.state.services['query'].callers(repo['id'], greet_symbol, include_candidates=True)['items']
    assert any(item['qualified_name'] == 'pkg.core.Greeter.greet' for item in callers)
    context = app.state.services['query'].context(repo['id'], 'pkg.core.greet', token_budget=400)
    assert any(item['qualified_name'] == 'pkg.core.Greeter.greet' for item in context['callers'])
