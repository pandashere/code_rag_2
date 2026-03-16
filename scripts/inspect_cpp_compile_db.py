#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

from config import load_config
from extractors.cpp.compile_db import find_compile_commands, load_compile_commands, summarize_compile_commands
from extractors.cpp.driver import ClangDriver


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd().resolve()
    cfg = load_config()
    relative = find_compile_commands(root.as_posix(), cfg.cpp)
    if not relative:
        print(json.dumps({'root': root.as_posix(), 'status': 'missing_compile_commands'}, ensure_ascii=False, indent=2))
        return 1
    commands = load_compile_commands(root.as_posix(), relative)
    summary = summarize_compile_commands(root.as_posix(), relative)
    probe = ClangDriver(timeout_seconds=cfg.cpp.validation_smoke_enabled and 20 or 1).probe(commands[0]) if commands else {'status': 'invalid', 'reason': 'empty_compile_db'}
    print(
        json.dumps(
            {
                'root': root.as_posix(),
                'compile_commands_path': relative,
                'summary': summary,
                'sample_probe': probe,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if probe.get('status') in {'tooling_ready', 'structural_only'} else 2


if __name__ == '__main__':
    raise SystemExit(main())
