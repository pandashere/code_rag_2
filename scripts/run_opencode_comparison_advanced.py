#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

BIN = '/home/zhaochen/.local/opencode-ai/node_modules/.bin/opencode'
ROOT = Path(__file__).resolve().parent.parent
OUTDIR = ROOT / 'reports' / 'opencode_compare_runs_advanced'
OUTDIR.mkdir(parents=True, exist_ok=True)
TIMEOUT_SECONDS = 420
MAX_ATTEMPTS = 2

TASKS = [
    {
        'id': 'A1',
        'title': 'Runtime readiness and scope audit',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, audit the current repository readiness, query coverage, scope profile, excluded areas, and the practical consequences of not being full_repo_ready.',
        'expected': 'Should report readiness/scoped/full status accurately, list current indexed scope and excluded areas, and explain practical consequences of scoped indexing.'
    },
    {
        'id': 'A2',
        'title': 'State-derivation root cause',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, explain exactly why profile=core_source leads to scoped_ready instead of full_ready. Include the decision path, stored fields, and the functions that participate in the derivation.',
        'expected': 'Should trace state derivation through scope planning, persistence, run classification, and repo readiness assignment.'
    },
    {
        'id': 'A3',
        'title': 'Out-of-scope symbol diagnosis',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, diagnose why tests.support_virtual_embedding_api.VirtualEmbeddingAPI may be missing from the current index. Distinguish missing-vs-out-of-scope and recommend the smallest useful scope expansion.',
        'expected': 'Should identify this as likely out-of-scope under core_source and propose a minimal file or directory expansion.'
    },
    {
        'id': 'A4',
        'title': 'End-to-end query path tracing',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, trace the likely path from the API entrypoint that builds the application down to the query layer and then to graph/vector/storage backends. Return the best multi-hop path and explain any missing hops.',
        'expected': 'Should produce a multi-hop architecture path with roles, not just isolated symbols.'
    },
    {
        'id': 'A5',
        'title': 'Incremental-update impact reasoning',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, analyze what happens if storage/graph_store.py changes under the current scoped index. Explain whether the change is within current scope, what impact surface is likely, and whether a wider reindex would be advisable.',
        'expected': 'Should reason about current scope coverage, impacted files/modules/symbols, and whether full-repo reindex is safer.'
    },
    {
        'id': 'A6',
        'title': 'Feature landing zone for a new API capability',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, suggest the best landing zone for adding a new API route that explains how a code change propagates through incremental indexing. Name the primary file/symbol, secondary candidates, and expected touch points.',
        'expected': 'Should identify a plausible router + service + indexing-related landing area, with prioritized recommendations.'
    },
    {
        'id': 'A7',
        'title': 'Refactor planning for readiness logic dedup',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, propose a minimal refactor that deduplicates readiness/coverage/warning logic across repo service, query service, and the MCP task adapter. Name exact functions to change, the helper(s) to introduce, and likely risks.',
        'expected': 'Should identify all three duplication sites and propose a helper-based refactor rather than a rewrite.'
    },
    {
        'id': 'A8',
        'title': 'Higher-risk refactor impact summary',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, give a refactor impact summary for services/query_service.py. Explain likely callers, related files, architecture roles touched, candidate edges, and recommended checks before changing it.',
        'expected': 'Should provide a useful impact summary with risk level, related roles, and recommended checks.'
    },
    {
        'id': 'A9',
        'title': 'Concurrent indexing race diagnosis',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, explain how the system prevents concurrent indexing requests from leaking raw storage-level uniqueness errors. Compare synchronous start() and async create_task(), identify the lock/guard path, and name the user-visible domain error(s).',
        'expected': 'Should explain active-run exclusion, queued/running guards, lock/error translation, and surface INDEX_IN_PROGRESS rather than raw SQLite uniqueness failures.'
    },
    {
        'id': 'A10',
        'title': 'Repo delete and recreate lifecycle semantics',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, explain what should happen if a scoped_ready repository is deleted and then re-registered at the same root path. Cover which operations should fail right after delete, what state the new repo starts in, and what must be rebuilt before queries work again.',
        'expected': 'Should distinguish delete-time vs recreate-time behavior, explain readiness reset to not_indexed, and identify which metadata/index state must be rebuilt.'
    },
    {
        'id': 'A11',
        'title': 'State-dependent operation matrix',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, build a compact matrix for these repository states: not_indexed, indexing before partial_ready, partial_ready, scoped_ready, full_ready, deleting, expired. For each state, explain expected behavior for search/definition, coverage inspection, starting a new index, and cancellation.',
        'expected': 'Should produce a correct state/operation matrix, including when queries are blocked, when warnings appear, and when start/cancel are allowed or rejected.'
    },
    {
        'id': 'A12',
        'title': 'Scoped-versus-full incremental base risk assessment',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, assess whether using the latest succeeded run as the generic incremental base is semantically risky when switching between scoped and full-repo runs. Explain the exact code path, why the behavior is or is not safe today, and what edge cases remain.',
        'expected': 'Should identify the latest_succeeded_run based code path, explain scoped/full semantics, and discuss risks around mixed-scope incremental baselines.'
    },
]

SCHEMES = [
    ('A_no_index', ROOT / 'examples' / 'clients' / 'opencode' / 'no_mcp.example.json'),
    ('B_self_mcp', ROOT / 'examples' / 'clients' / 'opencode' / 'with_mcp.example.json'),
    ('C_text_index', ROOT / 'examples' / 'benchmarks' / 'opencode' / 'with_text_index.example.json'),
    ('D_semantic_index', ROOT / 'examples' / 'benchmarks' / 'opencode' / 'with_semantic_index.example.json'),
]


def is_complete_jsonl(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        lines = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    except json.JSONDecodeError:
        return False
    for item in reversed(lines):
        if item.get('type') == 'step_finish':
            reason = item.get('part', {}).get('reason')
            return reason == 'stop'
    return False


def run_scheme_task(config_path: Path, prompt: str, outfile: Path) -> None:
    env = os.environ.copy()
    env['OPENCODE_CONFIG'] = config_path.as_posix()
    env['DASHSCOPE_API_KEY'] = env['DASHSCOPE_API_KEY']
    for attempt in range(1, MAX_ATTEMPTS + 1):
        tmp = outfile.with_suffix('.tmp.jsonl')
        if tmp.exists():
            tmp.unlink()
        try:
            with tmp.open('w', encoding='utf-8') as handle:
                subprocess.run(
                    [BIN, 'run', '--format', 'json', '--dir', ROOT.as_posix(), prompt],
                    check=True,
                    text=True,
                    stdout=handle,
                    env=env,
                    timeout=TIMEOUT_SECONDS,
                )
            tmp.replace(outfile)
            return
        except subprocess.TimeoutExpired:
            if tmp.exists():
                tmp.unlink()
            if attempt == MAX_ATTEMPTS:
                raise
            time.sleep(2)
        except subprocess.CalledProcessError:
            if tmp.exists():
                tmp.unlink()
            if attempt == MAX_ATTEMPTS:
                raise
            time.sleep(2)


if __name__ == '__main__':
    if 'DASHSCOPE_API_KEY' not in os.environ:
        raise SystemExit('DASHSCOPE_API_KEY is required')
    manifest = {'root': ROOT.as_posix(), 'tasks': TASKS, 'schemes': [name for name, _ in SCHEMES]}
    (OUTDIR / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    for scheme, config in SCHEMES:
        for task in TASKS:
            outfile = OUTDIR / f'{scheme}_{task["id"]}.jsonl'
            if is_complete_jsonl(outfile):
                print(f'Skipping {scheme} {task["id"]}: already complete')
                continue
            print(f'Running {scheme} {task["id"]}: {task["title"]}')
            run_scheme_task(config, task['prompt'], outfile)
