from __future__ import annotations

from pathlib import Path

from config import AppConfig
from indexing.change_detector import ChangeDetector


def test_git_change_detector_marks_untracked_files_as_changed(temp_git_repo):
    detector = ChangeDetector(AppConfig())
    previous_revision = detector.head_revision(temp_git_repo)
    previous_files = {path: {"content_hash": "old"} for path in detector.discover_files(temp_git_repo)}

    new_file = Path(temp_git_repo) / "pkg" / "new_untracked.py"
    new_file.write_text("def new_untracked():\n    return 1\n", encoding="utf-8")

    detection = detector.detect_changes(temp_git_repo, previous_revision, previous_files)

    assert "pkg/new_untracked.py" in detection["changed_files"]


def test_git_change_detector_marks_previous_missing_files_as_deleted(temp_git_repo):
    detector = ChangeDetector(AppConfig())
    previous_revision = detector.head_revision(temp_git_repo)
    previous_files = {path: {"content_hash": "old"} for path in detector.discover_files(temp_git_repo)}
    previous_files["pkg/missing_from_disk.py"] = {"content_hash": "stale"}

    detection = detector.detect_changes(temp_git_repo, previous_revision, previous_files)

    assert "pkg/missing_from_disk.py" in detection["deleted_files"]
