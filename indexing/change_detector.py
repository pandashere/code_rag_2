from __future__ import annotations

import fnmatch
import hashlib
import subprocess
from pathlib import Path
from typing import Any

from config import AppConfig


class ChangeDetector:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def is_git_repo(self, root_path: str) -> bool:
        try:
            result = subprocess.run(
                ["git", "-C", root_path, "rev-parse", "--is-inside-work-tree"],
                check=True,
                capture_output=True,
                text=True,
            )
            return result.stdout.strip() == "true"
        except Exception:
            return False

    def head_revision(self, root_path: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", "-C", root_path, "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            )
            return result.stdout.strip()
        except Exception:
            return None

    def discover_files(self, root_path: str, include_globs: list[str] | None = None, exclude_globs: list[str] | None = None) -> list[str]:
        root = Path(root_path)
        exclude = exclude_globs or self.config.indexing.default_exclude_globs
        include = include_globs or ["**/*"]
        files: list[str] = []
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, pattern) for pattern in exclude):
                continue
            if include and not any(fnmatch.fnmatch(rel, pattern) for pattern in include):
                continue
            files.append(rel)
        return sorted(files)

    def detect_changes(
        self,
        root_path: str,
        previous_revision: str | None,
        previous_files: dict[str, dict[str, Any]],
        requested_files: list[str] | None = None,
    ) -> dict[str, Any]:
        if requested_files is not None:
            normalized = sorted({path for path in requested_files if path})
            return {
                "changed_files": normalized,
                "deleted_files": [],
                "all_files": normalized,
                "base_revision": self.head_revision(root_path),
            }
        all_files = self.discover_files(root_path)
        if self.is_git_repo(root_path) and previous_revision:
            head = self.head_revision(root_path)
            try:
                result = subprocess.run(
                    ["git", "-C", root_path, "diff", "--name-status", f"{previous_revision}..{head}"],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                changed_files: list[str] = []
                deleted_files: list[str] = []

                def consume(output: str) -> None:
                    for line in output.splitlines():
                        if not line.strip():
                            continue
                        status, *rest = line.split("\t")
                        if status.startswith("R") and len(rest) == 2:
                            deleted_files.append(rest[0])
                            changed_files.append(rest[1])
                        elif status.startswith("D") and rest:
                            deleted_files.append(rest[0])
                        elif rest:
                            changed_files.append(rest[-1])

                consume(result.stdout)
                worktree = subprocess.run(
                    ["git", "-C", root_path, "diff", "--name-status"],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                consume(worktree.stdout)
                staged = subprocess.run(
                    ["git", "-C", root_path, "diff", "--name-status", "--cached"],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                consume(staged.stdout)
                current_paths = set(all_files)
                previous_paths = set(previous_files)
                changed_files.extend(sorted(current_paths - previous_paths))
                deleted_files.extend(sorted(previous_paths - current_paths))
                return {
                    "changed_files": sorted(set(changed_files)),
                    "deleted_files": sorted(set(deleted_files)),
                    "all_files": all_files,
                    "base_revision": head,
                }
            except Exception:
                pass
        current_hashes = {path: self._sha256(Path(root_path) / path) for path in all_files}
        changed = []
        deleted = []
        previous_paths = set(previous_files)
        for path, digest in current_hashes.items():
            previous = previous_files.get(path)
            if previous is None or previous.get("content_hash") != digest:
                changed.append(path)
        for path in previous_paths - set(current_hashes):
            deleted.append(path)
        return {
            "changed_files": sorted(set(changed)),
            "deleted_files": sorted(set(deleted)),
            "all_files": all_files,
            "base_revision": self.head_revision(root_path),
        }

    def _sha256(self, path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()
