#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

BIN = '/home/zhaochen/.local/opencode-ai/node_modules/.bin/opencode'
ROOT = Path(__file__).resolve().parent.parent
OUTDIR = ROOT / 'reports' / 'opencode_compare_runs'
OUTDIR.mkdir(parents=True, exist_ok=True)

TASKS = [
    {
        'id': 'T1',
        'title': 'Readiness and coverage',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, tell me the current readiness level and indexed scope of the repo.',
        'expected': 'Should correctly report readiness, scope/profile, and whether the index is full/scoped/partial.'
    },
    {
        'id': 'T2',
        'title': 'Debug state derivation',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, investigate why a repository indexed with profile=core_source ends up scoped_ready instead of full_ready. Explain the exact state derivation path, naming the responsible functions and stored fields.',
        'expected': 'Should explain the derivation using the actual readiness and coverage pipeline.'
    },
    {
        'id': 'T3',
        'title': 'Scope miss diagnosis',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, explain why the symbol tests.support_virtual_embedding_api.VirtualEmbeddingAPI may not be found in the current repo index, and recommend the smallest useful scope expansion.',
        'expected': 'Should distinguish out-of-scope from truly missing and recommend a minimal scope expansion.'
    },
    {
        'id': 'T4',
        'title': 'Refactor planning',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, propose a minimal refactor that reduces duplicated coverage and warning logic across repo coverage/readiness and query responses. Name the exact functions to change, the helper(s) to introduce, and the expected behavior.',
        'expected': 'Should propose a minimal helper-based refactor and identify the exact functions to touch.'
    },
    {
        'id': 'T5',
        'title': 'Entry to backend path',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, explain the likely path from the API entrypoint to the graph/vector/storage backend for handling repository queries.',
        'expected': 'Should return a multi-hop path or explain which hops are missing.'
    },
    {
        'id': 'T6',
        'title': 'Feature landing zone',
        'prompt': 'If MCP tools are available, use them first and only fall back to read/grep if needed. Without modifying files, suggest the best landing zone for adding a small feature that explains repository readiness through an API route.',
        'expected': 'Should name the primary file/symbol to change and the expected touch points.'
    },
]

SCHEMES = [
    ('A_no_index', ROOT / 'examples' / 'clients' / 'opencode' / 'no_mcp.example.json'),
    ('B_self_mcp', ROOT / 'examples' / 'clients' / 'opencode' / 'with_mcp.example.json'),
    ('C_text_index', ROOT / 'examples' / 'benchmarks' / 'opencode' / 'with_text_index.example.json'),
    ('D_semantic_index', ROOT / 'examples' / 'benchmarks' / 'opencode' / 'with_semantic_index.example.json'),
]


def run_scheme_task(config_path: Path, prompt: str, outfile: Path) -> None:
    env = os.environ.copy()
    env['OPENCODE_CONFIG'] = config_path.as_posix()
    env['DASHSCOPE_API_KEY'] = env['DASHSCOPE_API_KEY']
    with outfile.open('w', encoding='utf-8') as handle:
        subprocess.run([BIN, 'run', '--format', 'json', '--dir', ROOT.as_posix(), prompt], check=True, text=True, stdout=handle, env=env)


if __name__ == '__main__':
    if 'DASHSCOPE_API_KEY' not in os.environ:
        raise SystemExit('DASHSCOPE_API_KEY is required')
    manifest = {'root': ROOT.as_posix(), 'tasks': TASKS, 'schemes': [name for name, _ in SCHEMES]}
    (OUTDIR / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    for scheme, config in SCHEMES:
        for task in TASKS:
            out = OUTDIR / f'{scheme}_{task["id"]}.jsonl'
            run_scheme_task(config, task['prompt'], out)
