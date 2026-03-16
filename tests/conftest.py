from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from observability.metrics import GLOBAL_METRICS


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_RAG_METADATA_URL", f"sqlite:///{tmp_path / 'metadata.db'}")
    monkeypatch.setenv("CODE_RAG_ADMIN_TOKEN", "test-admin-token")
    app = create_app()
    app.state.config.fork.worktree_base = str(tmp_path / 'worktrees')
    Path(app.state.config.fork.worktree_base).mkdir(parents=True, exist_ok=True)
    GLOBAL_METRICS._series.clear()
    return app


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"X-Admin-Token": "test-admin-token"}


@pytest.fixture
def basic_repo_path() -> str:
    return Path("tests/fixtures/basic_repo").resolve().as_posix()


@pytest.fixture
def provider_repo_path() -> str:
    return Path("tests/fixtures/cross_repo_provider").resolve().as_posix()


@pytest.fixture
def consumer_repo_path() -> str:
    return Path("tests/fixtures/cross_repo_consumer").resolve().as_posix()


@pytest.fixture
def temp_git_repo(tmp_path) -> str:
    source = Path("tests/fixtures/basic_repo")
    target = tmp_path / "repo"
    shutil.copytree(source, target, dirs_exist_ok=True)
    git_dir = target / ".git"
    if git_dir.exists():
        shutil.rmtree(git_dir)
    subprocess.run(["git", "-C", str(target), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(target), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(target), "config", "user.name", "test"], check=True)
    subprocess.run(["git", "-C", str(target), "add", "."], check=True)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True)
    return target.as_posix()
