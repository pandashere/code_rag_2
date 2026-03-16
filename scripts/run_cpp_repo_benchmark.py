#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

BIN = '/home/zhaochen/.local/opencode-ai/node_modules/.bin/opencode'
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / 'benchmarks' / 'cpp_repo_benchmark_manifest.json'
DEFAULT_OUTDIR = ROOT / 'reports' / 'cpp_repo_bench_runs'


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding='utf-8'))


def ensure_checkout(repo: dict[str, Any], workspace_root: Path) -> Path:
    target = workspace_root / repo['id']
    clone_cfg = repo.get('clone') or {}
    clone_depth = int(clone_cfg.get('depth', 1))
    if not target.exists():
        cmd = ['git', 'clone']
        if clone_depth > 0:
            cmd += ['--depth', str(clone_depth)]
        if repo.get('ref'):
            cmd += ['--branch', repo['ref']]
        cmd += [repo['repo_url'], target.as_posix()]
        subprocess.run(cmd, check=True)
    return target


def ensure_prepare(repo: dict[str, Any], repo_root: Path) -> Path | None:
    prepare = repo.get('prepare') or {}
    if prepare.get('type') != 'cmake':
        return None
    compile_commands = repo_root / prepare.get('compile_commands', 'build-bench/compile_commands.json')
    if compile_commands.exists():
        return compile_commands
    subprocess.run(prepare['configure'], cwd=repo_root.as_posix(), check=True)
    return compile_commands if compile_commands.exists() else None


def materialize_config(base_config: Path, repo_root: Path, scheme_id: str) -> Path:
    data = json.loads(base_config.read_text(encoding='utf-8'))
    state_dir = Path('/tmp') / 'code_rag_cpp_bench' / scheme_id / repo_root.name
    state_dir.mkdir(parents=True, exist_ok=True)
    for _mcp_name, mcp_cfg in (data.get('mcp') or {}).items():
        env = dict(mcp_cfg.get('environment') or {})
        command = list(mcp_cfg.get('command') or [])
        if len(command) >= 2 and command[1].startswith('./scripts/'):
            command[1] = (ROOT / command[1][2:]).as_posix()
            mcp_cfg['command'] = command
        if 'CODE_RAG_MCP_REPO_ROOT' in env:
            env['CODE_RAG_MCP_REPO_ROOT'] = repo_root.as_posix()
        if 'CODE_RAG_MCP_STATE_DIR' in env:
            env['CODE_RAG_MCP_STATE_DIR'] = (state_dir / 'mcp_state').as_posix()
        if 'CODE_RAG_TEXT_INDEX_STATE_DIR' in env:
            env['CODE_RAG_TEXT_INDEX_STATE_DIR'] = (state_dir / 'text_index').as_posix()
        if 'CODE_RAG_SEMANTIC_INDEX_STATE_DIR' in env:
            env['CODE_RAG_SEMANTIC_INDEX_STATE_DIR'] = (state_dir / 'semantic_index').as_posix()
        mcp_cfg['environment'] = env
    fd, tmp_path = tempfile.mkstemp(prefix='cpp-bench-config-', suffix='.json')
    os.close(fd)
    Path(tmp_path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return Path(tmp_path)


def run_task(config_path: Path, repo_root: Path, prompt: str, outfile: Path) -> None:
    env = os.environ.copy()
    env['OPENCODE_CONFIG'] = config_path.as_posix()
    if 'DASHSCOPE_API_KEY' not in env:
        raise SystemExit('DASHSCOPE_API_KEY is required')
    outfile.parent.mkdir(parents=True, exist_ok=True)
    with outfile.open('w', encoding='utf-8') as handle:
        subprocess.run([BIN, 'run', '--format', 'json', '--dir', repo_root.as_posix(), prompt], check=True, text=True, stdout=handle, env=env)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Run multi-scheme C/C++ repository benchmark')
    parser.add_argument('--manifest', default=DEFAULT_MANIFEST.as_posix())
    parser.add_argument('--workspace-root', default=(ROOT / 'benchmarks' / 'workspaces').as_posix())
    parser.add_argument('--outdir', default=DEFAULT_OUTDIR.as_posix())
    parser.add_argument('--repo', action='append', default=[])
    parser.add_argument('--scheme', action='append', default=[])
    parser.add_argument('--task', action='append', default=[])
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--prepare-only', action='store_true')
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    manifest = load_manifest(Path(args.manifest))
    workspace_root = Path(args.workspace_root)
    outdir = Path(args.outdir)
    workspace_root.mkdir(parents=True, exist_ok=True)
    outdir.mkdir(parents=True, exist_ok=True)

    repos = manifest['repositories']
    if args.repo:
        repos = [repo for repo in repos if repo['id'] in set(args.repo)]
    schemes = manifest['schemes']
    if args.scheme:
        schemes = [scheme for scheme in schemes if scheme['id'] in set(args.scheme)]

    if args.list:
        print(json.dumps({
            'repos': [{k: repo[k] for k in ('id', 'track', 'name', 'ref')} for repo in repos],
            'schemes': [{k: scheme[k] for k in ('id', 'label')} for scheme in schemes],
        }, ensure_ascii=False, indent=2))
        return

    runtime_manifest = {
        'manifest': Path(args.manifest).as_posix(),
        'repos': [],
        'schemes': [scheme['id'] for scheme in schemes],
    }

    for repo in repos:
        repo_root = ensure_checkout(repo, workspace_root)
        compile_db = ensure_prepare(repo, repo_root)
        runtime_manifest['repos'].append({
            'id': repo['id'],
            'track': repo['track'],
            'root': repo_root.as_posix(),
            'compile_commands': compile_db.as_posix() if compile_db else None,
            'tasks': [task['id'] for task in repo['tasks']],
        })
        if args.prepare_only:
            continue
        for scheme in schemes:
            base_config = ROOT / scheme['base_config']
            config_path = materialize_config(base_config, repo_root, scheme['id'])
            cfg = json.loads(config_path.read_text(encoding='utf-8'))
            for mcp_cfg in (cfg.get('mcp') or {}).values():
                env = dict(mcp_cfg.get('environment') or {})
                env.update(scheme.get('extra_env') or {})
                mcp_cfg['environment'] = env
            config_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
            tasks = repo['tasks']
            if args.task:
                tasks = [task for task in tasks if task['id'] in set(args.task)]
            for task in tasks:
                outfile = outdir / repo['id'] / f"{scheme['id']}_{task['id']}.jsonl"
                run_task(config_path, repo_root, task['prompt'], outfile)
            config_path.unlink(missing_ok=True)

    (outdir / 'manifest.runtime.json').write_text(json.dumps(runtime_manifest, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
