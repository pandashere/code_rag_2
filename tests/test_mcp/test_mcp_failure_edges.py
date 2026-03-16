from __future__ import annotations



def test_mcp_cannot_delete_non_mcp_repo(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    result = app.state.mcp_server.call_tool('session-1', 'delete_forked_repo', {'repo_id': repo['id']})
    assert result['ok'] is False
    assert result['error']['code'] == 'FORK_DELETE_FORBIDDEN'



def test_mcp_list_forks_marks_active_session_fork(app, temp_git_repo):
    repo = app.state.services['repo'].register('temp', temp_git_repo)
    app.state.services['indexing'].start(repo['id'])
    result = app.state.mcp_server.call_tool('session-1', 'fork_repo', {'source_repo_id': repo['id'], 'revision': 'HEAD'})
    assert result['ok'] is True
    fork_repo_id = result['data']['fork_repo_id']
    listed = app.state.mcp_server.call_tool('session-1', 'list_forks', {'source_repo_id': repo['id']})
    assert listed['ok'] is True
    item = next(entry for entry in listed['data']['items'] if entry['repo_id'] == fork_repo_id)
    assert item['active_in_session'] is True
