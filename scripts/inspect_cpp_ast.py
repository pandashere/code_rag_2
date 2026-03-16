#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

from config import load_config
from extractors.cpp.compile_db import find_compile_commands, load_compile_commands
from extractors.cpp.driver import ClangDriver


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd().resolve()
    target_file = sys.argv[2] if len(sys.argv) > 2 else None
    cfg = load_config()
    relative = find_compile_commands(root.as_posix(), cfg.cpp)
    if not relative:
        print(json.dumps({'root': root.as_posix(), 'status': 'missing_compile_commands'}, ensure_ascii=False, indent=2))
        return 1
    commands = load_compile_commands(root.as_posix(), relative)
    if target_file:
        commands = [item for item in commands if Path(item.file).as_posix().endswith(target_file)]
    if not commands:
        print(json.dumps({'root': root.as_posix(), 'status': 'no_matching_compile_command'}, ensure_ascii=False, indent=2))
        return 2
    result = ClangDriver().ast_dump_json(commands[0])
    if result.get('status') == 'ok':
        payload = {
            'root': root.as_posix(),
            'compile_commands_path': relative,
            'ast_kind': result.get('ast_kind'),
            'inner_count': result.get('inner_count'),
            'command': result.get('command'),
        }
    else:
        payload = {'root': root.as_posix(), 'compile_commands_path': relative, 'result': result}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if result.get('status') == 'ok' else 3


if __name__ == '__main__':
    raise SystemExit(main())
