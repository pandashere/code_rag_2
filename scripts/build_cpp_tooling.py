#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'extractors' / 'cpp' / 'tooling'


def main() -> int:
    build_dir = Path(os.getenv('CODE_RAG_CPP_TOOLING_BUILD_DIR', (ROOT / 'extractors' / 'cpp' / 'tooling' / 'build').as_posix())).resolve()
    cmake = shutil.which('cmake')
    if not cmake:
        print(json.dumps({'status': 'cmake_missing', 'build_dir': build_dir.as_posix()}, ensure_ascii=False, indent=2))
        return 1
    build_dir.mkdir(parents=True, exist_ok=True)
    configure = [cmake, '-S', SRC.as_posix(), '-B', build_dir.as_posix()]
    if os.getenv('CODE_RAG_CPP_TOOLING_ENABLE_CLANG', '').lower() in {'1', 'true', 'yes', 'on'}:
        configure.append('-DCODE_RAG_ENABLE_LIBTOOLING=ON')
    llvm_dir = os.getenv('CODE_RAG_CPP_TOOLING_LLVM_DIR')
    clang_dir = os.getenv('CODE_RAG_CPP_TOOLING_CLANG_DIR')
    if llvm_dir:
        configure.append(f'-DLLVM_DIR={llvm_dir}')
    if clang_dir:
        configure.append(f'-DClang_DIR={clang_dir}')
    build = [cmake, '--build', build_dir.as_posix(), '-j', '2']
    print(json.dumps({'status': 'running', 'configure': configure, 'build': build}, ensure_ascii=False, indent=2))
    conf = subprocess.run(configure, text=True, capture_output=True, check=False)
    if conf.returncode != 0:
        print(json.dumps({'status': 'configure_failed', 'stdout': conf.stdout[-2000:], 'stderr': conf.stderr[-2000:]}, ensure_ascii=False, indent=2))
        return 2
    built = subprocess.run(build, text=True, capture_output=True, check=False)
    if built.returncode != 0:
        print(json.dumps({'status': 'build_failed', 'stdout': built.stdout[-2000:], 'stderr': built.stderr[-2000:]}, ensure_ascii=False, indent=2))
        return 3
    binary = build_dir / 'code_rag_cpp_observer'
    if not binary.exists():
        print(json.dumps({'status': 'binary_missing_after_build', 'build_dir': build_dir.as_posix()}, ensure_ascii=False, indent=2))
        return 4
    print(json.dumps({'status': 'ok', 'binary': binary.as_posix()}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
