from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if ROOT.as_posix() not in sys.path:
    sys.path.insert(0, ROOT.as_posix())


class CLIError(RuntimeError):
    pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Manage indexed repositories in local Code RAG state.')
    parser.add_argument('--state-dir', default='.demo_state', help='State directory that contains metadata.db')
    parser.add_argument('--graph-backend', default='auto', choices=['auto', 'neo4j', 'local'])
    subparsers = parser.add_subparsers(dest='command', required=True)

    subparsers.add_parser('list', help='List repositories')

    show = subparsers.add_parser('show', help='Show repository details')
    show.add_argument('repo_id')

    runs = subparsers.add_parser('runs', help='Show index runs for a repository')
    runs.add_argument('repo_id')
    runs.add_argument('--limit', type=int, default=20)

    errors = subparsers.add_parser('errors', help='Show parse/index errors for a repository')
    errors.add_argument('repo_id')
    errors.add_argument('--limit', type=int, default=20)

    reindex = subparsers.add_parser('reindex', help='Trigger reindex for a repository')
    reindex.add_argument('repo_id')
    reindex.add_argument('--mode', default='incremental', choices=['incremental', 'full'])

    delete = subparsers.add_parser('delete', help='Delete repository and related artifacts')
    delete.add_argument('repo_id')

    forks = subparsers.add_parser('forks', help='List forks; optionally filter by source repo')
    forks.add_argument('--source-repo-id')
    forks.add_argument('--limit', type=int, default=50)

    ttl = subparsers.add_parser('extend-ttl', help='Extend TTL for a fork repository')
    ttl.add_argument('repo_id')
    ttl.add_argument('--hours', type=int, default=24)

    seed = subparsers.add_parser('seed-demo', help='Seed demo repositories into current state')
    seed.add_argument('--host', default='127.0.0.1')
    seed.add_argument('--port', type=int, default=8000)
    seed.add_argument('--admin-token', default='demo-admin-token')

    search = subparsers.add_parser('search', help='Search code chunks in a repository')
    search.add_argument('repo_id')
    search.add_argument('query')
    search.add_argument('--max-results', type=int, default=10)

    definition = subparsers.add_parser('definition', help='Resolve a definition by qualified name or symbol id')
    definition.add_argument('repo_id')
    definition.add_argument('--qualified-name')
    definition.add_argument('--symbol-id')
    definition.add_argument('--follow-cross-repo', action='store_true')

    context = subparsers.add_parser('context', help='Get code context by symbol or query text')
    context.add_argument('repo_id')
    context.add_argument('symbol_or_query')
    context.add_argument('--token-budget', type=int, default=1200)
    context.add_argument('--follow-cross-repo', action='store_true')

    callers = subparsers.add_parser('callers', help='Find callers of a symbol')
    callers.add_argument('repo_id')
    add_symbol_locator_args(callers)
    callers.add_argument('--include-candidates', action='store_true')
    callers.add_argument('--max-results', type=int, default=20)
    callers.add_argument('--depth', type=int, default=2)

    callees = subparsers.add_parser('callees', help='Find callees of a symbol')
    callees.add_argument('repo_id')
    add_symbol_locator_args(callees)
    callees.add_argument('--include-candidates', action='store_true')
    callees.add_argument('--max-results', type=int, default=20)
    callees.add_argument('--depth', type=int, default=2)

    xrepo = subparsers.add_parser('xrepo', help='Resolve a cross-repository symbol or callsite')
    xrepo.add_argument('repo_id')
    xrepo.add_argument('symbol_or_callsite')

    native = subparsers.add_parser('native-binding', help='Inspect native binding information for a symbol')
    native.add_argument('repo_id')
    add_symbol_locator_args(native)

    return parser


def add_symbol_locator_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--qualified-name')
    parser.add_argument('--symbol-id')


def set_env(state_dir: Path, graph_backend: str) -> None:
    os.environ['CODE_RAG_METADATA_URL'] = f"sqlite:///{(state_dir / 'metadata.db').resolve()}"
    os.environ['CODE_RAG_GRAPH_BACKEND'] = graph_backend


def create_app_for_state(state_dir: Path, graph_backend: str):
    set_env(state_dir, graph_backend)
    from api.main import create_app
    return create_app()


def print_rows(rows: list[dict[str, Any]]) -> None:
    print(json.dumps(rows, ensure_ascii=False, indent=2))


def print_payload(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_list(app) -> None:
    repos = app.state.services['repo'].list(offset=0, limit=1000)['items']
    rows = []
    for repo in repos:
        latest = app.state.services['repo'].metadata.latest_succeeded_run(repo['id'])
        rows.append(
            {
                'id': repo['id'],
                'name': repo['name'],
                'ready': latest is not None and repo.get('lifecycle_status') == 'active',
                'lifecycle_status': repo.get('lifecycle_status'),
                'validation_status': repo.get('validation_status'),
                'is_ephemeral': bool(repo.get('is_ephemeral')),
                'fork_source_id': repo.get('fork_source_id'),
                'expires_at': repo.get('expires_at'),
                'root_path': repo.get('root_path'),
                'latest_run_id': latest['id'] if latest else None,
            }
        )
    print_rows(rows)


def cmd_show(app, repo_id: str) -> None:
    repo = app.state.services['repo'].get(repo_id)
    stats = app.state.services['dashboard'].repo_stats(repo_id, ttl_seconds=0)
    print_payload({'repo': repo, 'stats': stats})


def cmd_runs(app, repo_id: str, limit: int) -> None:
    data = app.state.services['repo'].runs(repo_id, offset=0, limit=limit)
    print_rows(data['items'])


def cmd_errors(app, repo_id: str, limit: int) -> None:
    data = app.state.services['repo'].errors(repo_id, offset=0, limit=limit)
    print_rows(data['items'])


def cmd_reindex(app, repo_id: str, mode: str) -> None:
    result = app.state.services['indexing'].start(repo_id, mode=mode)
    print_payload(result)


def cmd_delete(app, repo_id: str) -> None:
    app.state.services['repo'].delete(repo_id)
    print_payload({'deleted': repo_id})


def cmd_forks(app, source_repo_id: str | None, limit: int) -> None:
    data = app.state.services['fork'].list(source_repo_id=source_repo_id, offset=0, limit=limit)
    print_rows(data['items'])


def cmd_extend_ttl(app, repo_id: str, hours: int) -> None:
    result = app.state.services['fork'].extend_ttl(repo_id, hours)
    print_payload(result)


def cmd_seed_demo(app, host: str, port: int, admin_token: str, state_dir: Path) -> None:
    from scripts.run_demo import ensure_demo_seed, print_demo_manifest

    manifest = ensure_demo_seed(app)
    (state_dir / 'demo_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print_demo_manifest(manifest, host, port, admin_token)


def resolve_symbol_id_or_raise(app, repo_id: str, symbol_id: str | None = None, qualified_name: str | None = None) -> str:
    if symbol_id:
        return symbol_id
    if not qualified_name:
        raise CLIError('Either --symbol-id or --qualified-name is required')
    payload = app.state.services['query'].definition(repo_id, qualified_name=qualified_name)
    items = payload.get('items', [])
    if not items:
        raise CLIError(f'No symbol found for {qualified_name!r}')
    return items[0]['symbol_id']


def cmd_search(app, repo_id: str, query: str, max_results: int) -> None:
    result = app.state.services['query'].search(repo_id, query, max_results)
    print_payload(result)


def cmd_definition(app, repo_id: str, qualified_name: str | None, symbol_id: str | None, follow_cross_repo: bool) -> None:
    if not qualified_name and not symbol_id:
        raise CLIError('Provide --qualified-name or --symbol-id')
    result = app.state.services['query'].definition(repo_id, symbol_id=symbol_id, qualified_name=qualified_name, follow_cross_repo=follow_cross_repo)
    print_payload(result)


def cmd_context(app, repo_id: str, symbol_or_query: str, token_budget: int, follow_cross_repo: bool) -> None:
    result = app.state.services['query'].context(repo_id, symbol_or_query, token_budget=token_budget, follow_cross_repo=follow_cross_repo)
    print_payload(result)


def cmd_callers(app, repo_id: str, symbol_id: str | None, qualified_name: str | None, include_candidates: bool, max_results: int, depth: int) -> None:
    resolved_symbol_id = resolve_symbol_id_or_raise(app, repo_id, symbol_id=symbol_id, qualified_name=qualified_name)
    result = app.state.services['query'].callers(repo_id, resolved_symbol_id, depth=depth, include_candidates=include_candidates, limit=max_results)
    print_payload(result)


def cmd_callees(app, repo_id: str, symbol_id: str | None, qualified_name: str | None, include_candidates: bool, max_results: int, depth: int) -> None:
    resolved_symbol_id = resolve_symbol_id_or_raise(app, repo_id, symbol_id=symbol_id, qualified_name=qualified_name)
    result = app.state.services['query'].callees(repo_id, resolved_symbol_id, depth=depth, include_candidates=include_candidates, limit=max_results)
    print_payload(result)


def cmd_xrepo(app, repo_id: str, symbol_or_callsite: str) -> None:
    result = app.state.services['query'].resolve_cross_repo(repo_id, symbol_or_callsite)
    print_payload(result)


def cmd_native_binding(app, repo_id: str, symbol_id: str | None, qualified_name: str | None) -> None:
    resolved_symbol_id = resolve_symbol_id_or_raise(app, repo_id, symbol_id=symbol_id, qualified_name=qualified_name)
    result = app.state.services['query'].native_binding(repo_id, resolved_symbol_id)
    print_payload(result)


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    state_dir = Path(args.state_dir).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    app = create_app_for_state(state_dir, args.graph_backend)

    try:
        if args.command == 'list':
            cmd_list(app)
        elif args.command == 'show':
            cmd_show(app, args.repo_id)
        elif args.command == 'runs':
            cmd_runs(app, args.repo_id, args.limit)
        elif args.command == 'errors':
            cmd_errors(app, args.repo_id, args.limit)
        elif args.command == 'reindex':
            cmd_reindex(app, args.repo_id, args.mode)
        elif args.command == 'delete':
            cmd_delete(app, args.repo_id)
        elif args.command == 'forks':
            cmd_forks(app, args.source_repo_id, args.limit)
        elif args.command == 'extend-ttl':
            cmd_extend_ttl(app, args.repo_id, args.hours)
        elif args.command == 'seed-demo':
            cmd_seed_demo(app, args.host, args.port, args.admin_token, state_dir)
        elif args.command == 'search':
            cmd_search(app, args.repo_id, args.query, args.max_results)
        elif args.command == 'definition':
            cmd_definition(app, args.repo_id, args.qualified_name, args.symbol_id, args.follow_cross_repo)
        elif args.command == 'context':
            cmd_context(app, args.repo_id, args.symbol_or_query, args.token_budget, args.follow_cross_repo)
        elif args.command == 'callers':
            cmd_callers(app, args.repo_id, args.symbol_id, args.qualified_name, args.include_candidates, args.max_results, args.depth)
        elif args.command == 'callees':
            cmd_callees(app, args.repo_id, args.symbol_id, args.qualified_name, args.include_candidates, args.max_results, args.depth)
        elif args.command == 'xrepo':
            cmd_xrepo(app, args.repo_id, args.symbol_or_callsite)
        elif args.command == 'native-binding':
            cmd_native_binding(app, args.repo_id, args.symbol_id, args.qualified_name)
        else:
            parser.error(f'Unknown command: {args.command}')
    except CLIError as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        raise SystemExit(2)


if __name__ == '__main__':
    main()
