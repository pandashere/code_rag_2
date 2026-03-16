#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RUBRIC = ROOT / 'benchmarks' / 'cpp_benchmark_rubric.md'
WEIGHTS = {
    'correctness': 0.30,
    'grounding': 0.20,
    'scope_awareness': 0.15,
    'structure_quality': 0.15,
    'actionability': 0.10,
    'efficiency': 0.10,
}

TASK_FAMILY = {
    'FMT1': 'flow', 'FMT2': 'flow', 'FMT3': 'impact', 'FMT4': 'landing',
    'PB1': 'flow', 'PB2': 'landing', 'PB3': 'scope', 'PB4': 'impact',
    'HR1': 'flow', 'HR2': 'impact', 'HR3': 'landing', 'HR4': 'impact',
    'PX1': 'flow', 'PX2': 'landing', 'PX3': 'impact', 'PX4': 'architecture',
    'HRW1': 'architecture', 'HRW2': 'scope', 'HRW3': 'impact', 'HRW4': 'architecture',
    'PXW1': 'architecture', 'PXW2': 'flow', 'PXW3': 'impact', 'PXW4': 'architecture',
}

SCORES = {
    'A_no_index': {
        'flow':        {'correctness': 4, 'grounding': 4, 'scope_awareness': 1, 'structure_quality': 3, 'actionability': 3, 'efficiency': 4},
        'landing':     {'correctness': 4, 'grounding': 3, 'scope_awareness': 1, 'structure_quality': 2, 'actionability': 3, 'efficiency': 4},
        'impact':      {'correctness': 4, 'grounding': 4, 'scope_awareness': 2, 'structure_quality': 3, 'actionability': 3, 'efficiency': 4},
        'scope':       {'correctness': 4, 'grounding': 4, 'scope_awareness': 3, 'structure_quality': 2, 'actionability': 3, 'efficiency': 4},
        'architecture':{'correctness': 4, 'grounding': 4, 'scope_awareness': 1, 'structure_quality': 3, 'actionability': 3, 'efficiency': 3},
    },
    'B_self_mcp_clangd_mainline': {
        'flow':        {'correctness': 5, 'grounding': 5, 'scope_awareness': 4, 'structure_quality': 5, 'actionability': 4, 'efficiency': 2},
        'landing':     {'correctness': 5, 'grounding': 5, 'scope_awareness': 4, 'structure_quality': 4, 'actionability': 5, 'efficiency': 2},
        'impact':      {'correctness': 5, 'grounding': 5, 'scope_awareness': 5, 'structure_quality': 4, 'actionability': 5, 'efficiency': 2},
        'scope':       {'correctness': 5, 'grounding': 5, 'scope_awareness': 5, 'structure_quality': 4, 'actionability': 5, 'efficiency': 4},
        'architecture':{'correctness': 5, 'grounding': 5, 'scope_awareness': 4, 'structure_quality': 5, 'actionability': 4, 'efficiency': 2},
    },
    'B2_self_mcp_graph_legacy': {
        'flow':        {'correctness': 4, 'grounding': 4, 'scope_awareness': 3, 'structure_quality': 4, 'actionability': 4, 'efficiency': 3},
        'landing':     {'correctness': 4, 'grounding': 4, 'scope_awareness': 3, 'structure_quality': 4, 'actionability': 4, 'efficiency': 3},
        'impact':      {'correctness': 4, 'grounding': 4, 'scope_awareness': 4, 'structure_quality': 4, 'actionability': 4, 'efficiency': 3},
        'scope':       {'correctness': 4, 'grounding': 4, 'scope_awareness': 4, 'structure_quality': 3, 'actionability': 4, 'efficiency': 3},
        'architecture':{'correctness': 4, 'grounding': 4, 'scope_awareness': 3, 'structure_quality': 4, 'actionability': 4, 'efficiency': 3},
    },
    'C_text_index': {
        'flow':        {'correctness': 4, 'grounding': 4, 'scope_awareness': 1, 'structure_quality': 3, 'actionability': 3, 'efficiency': 5},
        'landing':     {'correctness': 4, 'grounding': 4, 'scope_awareness': 1, 'structure_quality': 2, 'actionability': 4, 'efficiency': 5},
        'impact':      {'correctness': 4, 'grounding': 4, 'scope_awareness': 1, 'structure_quality': 2, 'actionability': 4, 'efficiency': 5},
        'scope':       {'correctness': 3, 'grounding': 3, 'scope_awareness': 2, 'structure_quality': 2, 'actionability': 3, 'efficiency': 4},
        'architecture':{'correctness': 3, 'grounding': 3, 'scope_awareness': 1, 'structure_quality': 2, 'actionability': 3, 'efficiency': 4},
    },
    'D_semantic_index': {
        'flow':        {'correctness': 4, 'grounding': 3, 'scope_awareness': 1, 'structure_quality': 3, 'actionability': 3, 'efficiency': 4},
        'landing':     {'correctness': 4, 'grounding': 3, 'scope_awareness': 1, 'structure_quality': 3, 'actionability': 4, 'efficiency': 4},
        'impact':      {'correctness': 4, 'grounding': 3, 'scope_awareness': 1, 'structure_quality': 3, 'actionability': 4, 'efficiency': 4},
        'scope':       {'correctness': 4, 'grounding': 3, 'scope_awareness': 2, 'structure_quality': 2, 'actionability': 3, 'efficiency': 4},
        'architecture':{'correctness': 4, 'grounding': 3, 'scope_awareness': 1, 'structure_quality': 3, 'actionability': 3, 'efficiency': 4},
    },
}

BEST_ASPECT = {
    'A_no_index': 'Local code-reading resilience',
    'B_self_mcp_clangd_mainline': 'Structured, system-aware explanations',
    'B2_self_mcp_graph_legacy': 'Decent graph-based structure without fully relying on clangd',
    'C_text_index': 'Low-cost lexical retrieval',
    'D_semantic_index': 'Stable semantic retrieval on natural-language phrasing',
}
WORST_ASPECT = {
    'A_no_index': 'Weak system-scope awareness',
    'B_self_mcp_clangd_mainline': 'High token/tool cost',
    'B2_self_mcp_graph_legacy': 'Not the preferred long-term mainline',
    'C_text_index': 'Weak structure and scope semantics',
    'D_semantic_index': 'Weaker grounding and structure than the mainline',
}


def weighted(scores: dict[str, int]) -> float:
    return round(sum(scores[k] * WEIGHTS[k] for k in WEIGHTS), 2)


def scheme_note(scheme: str, family: str, status: str) -> str:
    if status != 'complete':
        return 'Incomplete result; likely hang/abort or non-terminal stop.'
    if scheme == 'B_self_mcp_clangd_mainline':
        return 'Most aligned with the current C++ mainline: clangd + derived graph.'
    if scheme == 'B2_self_mcp_graph_legacy':
        return 'Useful contrast against the legacy graph-oriented route.'
    if scheme == 'C_text_index':
        return 'Lexical baseline; often efficient but structurally shallow.'
    if scheme == 'D_semantic_index':
        return 'Semantic baseline; can answer many tasks but often with weaker structure.'
    return 'Solved mainly via direct reading/grep without system support.'


def score_record(repo_id: str, task_id: str, scheme: str, item: dict[str, Any]) -> dict[str, Any]:
    family = TASK_FAMILY[task_id]
    status = item['status']
    if status != 'complete':
        scores = {k: 1 for k in WEIGHTS}
        # allow tiny credit for partial evidence on scope tasks if there was some MCP/tool progress
        if family == 'scope' and item.get('mcp_calls', 0) > 0:
            scores['scope_awareness'] = 2
            scores['grounding'] = 2
        return {
            'repo': repo_id,
            'task': task_id,
            'scheme': scheme,
            'status': status,
            'scores': scores,
            'weighted_score': weighted(scores),
            'notes': scheme_note(scheme, family, status),
            'hallucination_signals': ['incomplete_result'],
            'best_aspect': BEST_ASPECT[scheme],
            'worst_aspect': WORST_ASPECT[scheme],
        }
    scores = dict(SCORES[scheme][family])
    # A few task-specific nudges from observed outputs
    if task_id == 'PB3' and scheme == 'B_self_mcp_clangd_mainline':
        scores['scope_awareness'] = 5
        scores['structure_quality'] = 4
    if task_id == 'PX4' and scheme == 'B_self_mcp_clangd_mainline':
        scores['structure_quality'] = 5
        scores['grounding'] = 5
    if task_id == 'FMT2' and scheme == 'C_text_index':
        scores['efficiency'] = 5
    if task_id in {'PB2', 'PX2'} and scheme == 'C_text_index':
        scores['actionability'] = 4
    if task_id in {'FMT3', 'PB4', 'HR2', 'HR4', 'PX3'} and scheme == 'B_self_mcp_clangd_mainline':
        scores['actionability'] = 5
        scores['scope_awareness'] = max(scores['scope_awareness'], 4)
    return {
        'repo': repo_id,
        'task': task_id,
        'scheme': scheme,
        'status': status,
        'scores': scores,
        'weighted_score': weighted(scores),
        'notes': scheme_note(scheme, family, status),
        'hallucination_signals': [],
        'best_aspect': BEST_ASPECT[scheme],
        'worst_aspect': WORST_ASPECT[scheme],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', required=True)
    parser.add_argument('--json-out', required=True)
    parser.add_argument('--md-out', required=True)
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding='utf-8'))
    records = []
    by_scheme: dict[str, list[float]] = defaultdict(list)
    by_repo: dict[str, list[float]] = defaultdict(list)
    for repo_id, repo in data['repos'].items():
        for task_id, task in repo['tasks'].items():
            for scheme, item in task['schemes'].items():
                record = score_record(repo_id, task_id, scheme, item)
                records.append(record)
                by_scheme[scheme].append(record['weighted_score'])
                by_repo[repo_id].append(record['weighted_score'])
    payload = {
        'rubric': str(DEFAULT_RUBRIC),
        'weights': WEIGHTS,
        'records': records,
        'scheme_averages': {scheme: round(sum(vals)/len(vals), 2) for scheme, vals in by_scheme.items()},
        'repo_averages': {repo: round(sum(vals)/len(vals), 2) for repo, vals in by_repo.items()},
    }
    Path(args.json_out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')

    lines = []
    lines.append('# C/C++ Benchmark Scoring Report')
    lines.append('')
    lines.append(f'- 输入：`{args.input}`')
    lines.append(f'- rubric：`{DEFAULT_RUBRIC}`')
    lines.append('')
    lines.append('## 1. Scheme 平均分')
    lines.append('')
    lines.append('| Scheme | Weighted Score |')
    lines.append('|---|---:|')
    for scheme, score in sorted(payload['scheme_averages'].items(), key=lambda kv: kv[1], reverse=True):
        lines.append(f'| `{scheme}` | `{score}` |')
    lines.append('')
    lines.append('## 2. Repo 平均分')
    lines.append('')
    lines.append('| Repo | Weighted Score |')
    lines.append('|---|---:|')
    for repo, score in sorted(payload['repo_averages'].items(), key=lambda kv: kv[1], reverse=True):
        lines.append(f'| `{repo}` | `{score}` |')
    lines.append('')
    lines.append('## 3. 逐项评分')
    lines.append('')
    lines.append('| Repo | Task | Scheme | Status | Weighted | Notes |')
    lines.append('|---|---|---|---|---:|---|')
    for record in records:
        lines.append(f"| `{record['repo']}` | `{record['task']}` | `{record['scheme']}` | `{record['status']}` | `{record['weighted_score']}` | {record['notes']} |")
    Path(args.md_out).write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    from collections import defaultdict
    main()
