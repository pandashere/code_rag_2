from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone

UTC = timezone.utc



def test_api_expired_fork_rejects_query_and_ttl_extension(client, app, temp_git_repo):
    repo = client.post('/repos', json={'name': 'temp', 'root_path': temp_git_repo}).json()
    repo_id = repo['id']
    assert client.post(f'/repos/{repo_id}/index', json={'mode': 'incremental'}).status_code == 200
    head = subprocess.run(['git', '-C', temp_git_repo, 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()
    fork_resp = client.post(f'/repos/{repo_id}/fork', json={'revision': head, 'name': 'forked'})
    assert fork_resp.status_code == 200
    fork_repo_id = fork_resp.json()['repo']['id']

    app.state.services['repo'].metadata.update_repository(
        fork_repo_id,
        expires_at=(datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
    )

    repo_meta = client.get(f'/repos/{fork_repo_id}')
    assert repo_meta.status_code == 200
    assert repo_meta.json()['expired'] is True
    assert repo_meta.json()['ready'] is False

    ttl = client.patch(f'/repos/{fork_repo_id}/ttl', json={'hours': 4})
    assert ttl.status_code == 409
    assert ttl.json()['error']['code'] == 'FORK_EXPIRED'

    query = client.post(f'/repos/{fork_repo_id}/graph/definition', json={'qualified_name': 'pkg.core.greet'})
    assert query.status_code == 409
    assert query.json()['error']['code'] == 'FORK_EXPIRED'



def test_dashboard_requires_admin_token(client):
    response = client.get('/admin/dashboard/overview')
    assert response.status_code == 401
    assert response.json()['error']['code'] == 'UNAUTHORIZED'
