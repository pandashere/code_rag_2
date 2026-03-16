from __future__ import annotations

import subprocess
from pathlib import Path



def test_api_fork_flow(client, temp_git_repo):
    repo = client.post('/repos', json={'name': 'temp', 'root_path': temp_git_repo}).json()
    repo_id = repo['id']
    index = client.post(f'/repos/{repo_id}/index', json={'mode': 'incremental'})
    assert index.status_code == 200

    head = subprocess.run(['git', '-C', temp_git_repo, 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()
    fork_resp = client.post(f'/repos/{repo_id}/fork', json={'revision': head, 'name': 'forked'})
    assert fork_resp.status_code == 200
    fork_repo_id = fork_resp.json()['repo']['id']

    fork_meta = client.get(f'/repos/{fork_repo_id}')
    assert fork_meta.status_code == 200
    assert fork_meta.json()['ready'] is True

    ttl = client.patch(f'/repos/{fork_repo_id}/ttl', json={'hours': 4})
    assert ttl.status_code == 200
    assert ttl.json()['ttl_hours'] == 4

    forks = client.get(f'/repos/{repo_id}/forks')
    assert forks.status_code == 200
    assert any(item['id'] == fork_repo_id for item in forks.json()['items'])

    definition = client.post(f'/repos/{fork_repo_id}/graph/definition', json={'qualified_name': 'pkg.core.greet'})
    assert definition.status_code == 200
    assert definition.json()['items'][0]['qualified_name'] == 'pkg.core.greet'
