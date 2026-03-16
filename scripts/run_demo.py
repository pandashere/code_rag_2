from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import subprocess
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
if ROOT.as_posix() not in sys.path:
    sys.path.insert(0, ROOT.as_posix())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Run a ready-to-use Code RAG demo.')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--graph-backend', default='auto', choices=['auto', 'neo4j', 'local'])
    parser.add_argument('--state-dir', default='.demo_state')
    parser.add_argument('--admin-token', default='demo-admin-token')
    parser.add_argument('--reset', action='store_true', help='Delete demo state before seeding')
    parser.add_argument('--no-server', action='store_true', help='Seed data only, do not start uvicorn')
    return parser.parse_args()


def set_demo_env(args: argparse.Namespace, state_dir: Path) -> None:
    os.environ['CODE_RAG_METADATA_URL'] = f"sqlite:///{(state_dir / 'metadata.db').resolve()}"
    os.environ['CODE_RAG_ADMIN_TOKEN'] = args.admin_token
    os.environ['CODE_RAG_GRAPH_BACKEND'] = args.graph_backend


def reset_demo_state(state_dir: Path) -> None:
    if state_dir.exists():
        shutil.rmtree(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)


def fixture_path(*parts: str) -> Path:
    return (Path(__file__).resolve().parent.parent / 'tests' / 'fixtures' / Path(*parts)).resolve()


def find_repo_by_name(app, name: str) -> dict[str, Any] | None:
    repos = app.state.services['repo'].list(offset=0, limit=1000)['items']
    return next((repo for repo in repos if repo['name'] == name), None)


def ensure_repo(app, name: str, root_path: Path) -> dict[str, Any]:
    existing = find_repo_by_name(app, name)
    if existing:
        return existing
    return app.state.services['repo'].register(name, root_path.as_posix())


def ensure_indexed(app, repo_id: str) -> dict[str, Any]:
    latest = app.state.services['repo'].metadata.latest_succeeded_run(repo_id)
    if latest:
        return latest
    return app.state.services['indexing'].start(repo_id)


def ensure_demo_seed(app) -> dict[str, Any]:
    basic = ensure_repo(app, 'demo-basic', fixture_path('basic_repo'))
    provider = ensure_repo(app, 'demo-provider', fixture_path('cross_repo_provider'))
    consumer = ensure_repo(app, 'demo-consumer', fixture_path('cross_repo_consumer'))

    basic_run = ensure_indexed(app, basic['id'])
    provider_run = ensure_indexed(app, provider['id'])
    consumer_run = ensure_indexed(app, consumer['id'])

    head = subprocess.run(
        ['git', '-C', fixture_path('basic_repo').as_posix(), 'rev-parse', 'HEAD'],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    forks = app.state.services['fork'].list(source_repo_id=basic['id'], offset=0, limit=100)
    existing_fork = next((item for item in forks['items'] if item.get('fork_commit_sha') == head), None)
    if existing_fork:
        fork_repo_id = existing_fork['id']
        fork_payload = {'repo': existing_fork, 'commit_sha': head, 'bootstrap_mode': 'fork_bootstrap'}
    else:
        fork_payload = app.state.services['fork'].create(basic['id'], head, name='demo-basic-fork', origin='backend')
        fork_repo_id = fork_payload['repo']['id']

    query_service = app.state.services['query']
    query_service.search(basic['id'], 'greet name', 5)
    query_service.search(basic['id'], 'ctypes ssl read', 5)
    query_service.definition(basic['id'], qualified_name='pkg.consumer.run')
    query_service.resolve_cross_repo(consumer['id'], 'external_func')
    query_service.context(basic['id'], 'pkg.core.greet', token_budget=400)

    manifest = {
        'repos': {
            'basic': {'name': basic['name'], 'id': basic['id'], 'root_path': basic['root_path'], 'latest_run': basic_run['id']},
            'provider': {'name': provider['name'], 'id': provider['id'], 'root_path': provider['root_path'], 'latest_run': provider_run['id']},
            'consumer': {'name': consumer['name'], 'id': consumer['id'], 'root_path': consumer['root_path'], 'latest_run': consumer_run['id']},
            'fork': {'name': fork_payload['repo']['name'], 'id': fork_repo_id, 'source_repo_id': basic['id'], 'commit_sha': head},
        },
        'examples': {
            'search_query': 'greet name',
            'definition_symbol': 'pkg.consumer.run',
            'xrepo_symbol': 'external_func',
            'native_binding_symbol': 'pkg.core.use_ctypes',
        },
    }
    return manifest


def print_demo_manifest(manifest: dict[str, Any], host: str, port: int, admin_token: str) -> None:
    basic_id = manifest['repos']['basic']['id']
    consumer_id = manifest['repos']['consumer']['id']
    fork_id = manifest['repos']['fork']['id']
    print('\n=== Code RAG Demo Ready ===')
    print(f'API       : http://{host}:{port}')
    print(f'Docs      : http://{host}:{port}/docs')
    print(f'Dashboard : http://{host}:{port}/dashboard/?admin_token={admin_token}')
    print(f'AdminToken: {admin_token}')
    print('\nSeeded Repositories:')
    for key, repo in manifest['repos'].items():
        print(f"- {key:<8} {repo['id']}  ({repo['name']})")
    print('\nTry these:')
    print(f"- curl -X POST http://{host}:{port}/repos/{basic_id}/search -H 'Content-Type: application/json' -d '{{\"query\":\"greet name\",\"max_results\":5}}'")
    print(f"- curl -X POST http://{host}:{port}/repos/{basic_id}/graph/definition -H 'Content-Type: application/json' -d '{{\"qualified_name\":\"pkg.consumer.run\"}}'")
    print(f"- curl -X POST http://{host}:{port}/repos/{consumer_id}/graph/xrepo/resolve -H 'Content-Type: application/json' -d '{{\"symbol_or_callsite\":\"external_func\"}}'")
    print(f"- curl -X POST http://{host}:{port}/repos/{fork_id}/graph/context -H 'Content-Type: application/json' -d '{{\"symbol_or_query\":\"pkg.core.greet\",\"token_budget\":400}}'")
    print(f"- curl http://{host}:{port}/admin/dashboard/overview -H 'X-Admin-Token: {admin_token}'")
    print('===========================\n')


def main() -> None:
    args = parse_args()
    state_dir = Path(args.state_dir).resolve()
    if args.reset:
        reset_demo_state(state_dir)
    else:
        state_dir.mkdir(parents=True, exist_ok=True)
    set_demo_env(args, state_dir)

    from api.main import create_app

    app = create_app()
    manifest = ensure_demo_seed(app)
    (state_dir / 'demo_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    dashboard_dist = Path('dashboard/dist/index.html')
    if not dashboard_dist.exists():
        print('Warning: dashboard/dist not found. Run `npm --prefix dashboard install && npm --prefix dashboard run build` for the visual dashboard.')

    print_demo_manifest(manifest, args.host, args.port, args.admin_token)

    if args.no_server:
        return

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == '__main__':
    main()
