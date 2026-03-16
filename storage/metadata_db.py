from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from config import AppConfig


UTC = timezone.utc


class MetadataDB:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.db_path = Path(config.metadata_db.url.replace("sqlite:///", "")).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        conn = self.connect()
        try:
            row = conn.execute(sql, params).fetchone()
        finally:
            conn.close()
        return dict(row) if row else None

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows]

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        with self.transaction() as conn:
            conn.execute(sql, params)

    def executemany(self, sql: str, params: list[tuple[Any, ...]]) -> None:
        if not params:
            return
        with self.transaction() as conn:
            conn.executemany(sql, params)

    def init_schema(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS repositories (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            root_path TEXT NOT NULL,
            default_branch TEXT,
            python_version TEXT DEFAULT '3.13',
            config_json TEXT NOT NULL DEFAULT '{}',
            validation_status TEXT NOT NULL DEFAULT 'unknown',
            validation_message TEXT,
            validation_checked_at TEXT,
            lifecycle_status TEXT NOT NULL DEFAULT 'active',
            origin TEXT NOT NULL DEFAULT 'backend',
            fork_source_id TEXT REFERENCES repositories(id) ON DELETE SET NULL,
            fork_revision TEXT,
            fork_commit_sha TEXT,
            fork_snapshot_run_id TEXT REFERENCES index_runs(id),
            is_ephemeral INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS index_runs (
            id TEXT PRIMARY KEY,
            repo_id TEXT NOT NULL REFERENCES repositories(id),
            mode TEXT NOT NULL,
            base_revision TEXT,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            deadline_at TEXT,
            cancel_requested_at TEXT,
            error_code TEXT,
            error_message TEXT,
            stats_json TEXT
        );

        CREATE TABLE IF NOT EXISTS index_run_scopes (
            run_id TEXT PRIMARY KEY REFERENCES index_runs(id) ON DELETE CASCADE,
            repo_id TEXT NOT NULL REFERENCES repositories(id),
            scope_request_json TEXT NOT NULL DEFAULT '{}',
            resolved_scope_json TEXT NOT NULL DEFAULT '{}',
            expansion_plan_json TEXT NOT NULL DEFAULT '{}',
            requested_scope_complete INTEGER NOT NULL DEFAULT 1,
            full_repo_scope INTEGER NOT NULL DEFAULT 1,
            coverage_kind TEXT NOT NULL DEFAULT 'full_repo_complete',
            scope_complete INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS index_run_progress (
            run_id TEXT PRIMARY KEY REFERENCES index_runs(id) ON DELETE CASCADE,
            repo_id TEXT NOT NULL REFERENCES repositories(id),
            state TEXT NOT NULL,
            stage TEXT NOT NULL,
            stage_message TEXT,
            total_files INTEGER NOT NULL DEFAULT 0,
            processed_files INTEGER NOT NULL DEFAULT 0,
            failed_files INTEGER NOT NULL DEFAULT 0,
            skipped_files INTEGER NOT NULL DEFAULT 0,
            current_file TEXT,
            last_completed_file TEXT,
            partial_ready INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS files (
            repo_id TEXT NOT NULL REFERENCES repositories(id),
            file_path TEXT NOT NULL,
            language TEXT NOT NULL,
            module_name TEXT,
            content_hash TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            mtime_ns INTEGER,
            parse_status TEXT NOT NULL,
            parse_error TEXT,
            active_version TEXT NOT NULL,
            last_index_run_id TEXT NOT NULL,
            PRIMARY KEY (repo_id, file_path)
        );

        CREATE TABLE IF NOT EXISTS module_dependencies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repo_id TEXT NOT NULL,
            src_module TEXT NOT NULL,
            dst_module TEXT NOT NULL,
            edge_kind TEXT NOT NULL,
            condition_tag TEXT NOT NULL DEFAULT 'unconditional',
            confidence REAL NOT NULL DEFAULT 1.0,
            last_index_run_id TEXT NOT NULL,
            UNIQUE (repo_id, src_module, dst_module, edge_kind, condition_tag)
        );

        CREATE TABLE IF NOT EXISTS symbol_dependencies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repo_id TEXT NOT NULL,
            src_symbol_id TEXT NOT NULL,
            dst_symbol_id TEXT NOT NULL,
            dep_kind TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 1.0,
            last_index_run_id TEXT NOT NULL,
            UNIQUE (repo_id, src_symbol_id, dst_symbol_id, dep_kind)
        );

        CREATE TABLE IF NOT EXISTS function_summaries (
            repo_id TEXT NOT NULL,
            symbol_id TEXT NOT NULL,
            file_path TEXT NOT NULL,
            version_hash TEXT NOT NULL,
            summary_json TEXT NOT NULL,
            PRIMARY KEY (repo_id, symbol_id)
        );

        CREATE TABLE IF NOT EXISTS repo_packages (
            repo_id TEXT NOT NULL REFERENCES repositories(id),
            package_name TEXT NOT NULL,
            module_prefix TEXT NOT NULL,
            distribution TEXT,
            is_namespace INTEGER NOT NULL DEFAULT 0,
            priority INTEGER NOT NULL DEFAULT 100,
            last_index_run_id TEXT NOT NULL,
            PRIMARY KEY (repo_id, module_prefix)
        );

        CREATE TABLE IF NOT EXISTS cross_repo_resolutions (
            consumer_repo_id TEXT NOT NULL REFERENCES repositories(id),
            provider_repo_id TEXT NOT NULL REFERENCES repositories(id),
            src_module TEXT NOT NULL,
            imported_module TEXT NOT NULL,
            imported_name TEXT,
            target_symbol_id TEXT,
            relation_kind TEXT NOT NULL,
            provider_version TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 1.0,
            stale INTEGER NOT NULL DEFAULT 0,
            last_index_run_id TEXT NOT NULL,
            PRIMARY KEY (consumer_repo_id, src_module, imported_module, imported_name, relation_kind)
        );

        CREATE TABLE IF NOT EXISTS tu_observations (
            run_id TEXT NOT NULL REFERENCES index_runs(id),
            repo_id TEXT NOT NULL REFERENCES repositories(id),
            file_path TEXT NOT NULL,
            language TEXT NOT NULL,
            extractor_kind TEXT NOT NULL,
            compile_db_path TEXT,
            compile_command_hash TEXT,
            observation_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, repo_id, file_path, extractor_kind)
        );

        CREATE TABLE IF NOT EXISTS file_index_states (
            run_id TEXT NOT NULL REFERENCES index_runs(id),
            repo_id TEXT NOT NULL,
            file_path TEXT NOT NULL,
            produced_version TEXT NOT NULL,
            graph_written INTEGER NOT NULL DEFAULT 0,
            vector_written INTEGER NOT NULL DEFAULT 0,
            metadata_committed INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (run_id, repo_id, file_path)
        );

        CREATE TABLE IF NOT EXISTS repo_stats_current (
            repo_id TEXT PRIMARY KEY REFERENCES repositories(id),
            symbol_count INTEGER NOT NULL DEFAULT 0,
            chunk_count INTEGER NOT NULL DEFAULT 0,
            file_count INTEGER NOT NULL DEFAULT 0,
            neo4j_node_count INTEGER NOT NULL DEFAULT 0,
            neo4j_rel_count INTEGER NOT NULL DEFAULT 0,
            qdrant_point_count INTEGER NOT NULL DEFAULT 0,
            metadata_row_count INTEGER NOT NULL DEFAULT 0,
            symbol_stats_by_kind TEXT,
            neo4j_estimated_size_mb REAL,
            qdrant_estimated_size_mb REAL,
            metadata_estimated_size_mb REAL,
            is_size_estimated BOOLEAN NOT NULL DEFAULT TRUE,
            stats_generation INTEGER NOT NULL DEFAULT 0,
            last_success_run_id TEXT,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS repo_stats_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repo_id TEXT NOT NULL REFERENCES repositories(id),
            symbol_count INTEGER NOT NULL,
            chunk_count INTEGER NOT NULL,
            neo4j_node_count INTEGER NOT NULL,
            neo4j_rel_count INTEGER NOT NULL,
            qdrant_point_count INTEGER NOT NULL,
            metadata_row_count INTEGER NOT NULL,
            neo4j_estimated_size_mb REAL,
            qdrant_estimated_size_mb REAL,
            metadata_estimated_size_mb REAL,
            snapshot_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_files_repo_module ON files(repo_id, module_name);
        CREATE INDEX IF NOT EXISTS idx_module_deps_dst ON module_dependencies(repo_id, dst_module);
        CREATE INDEX IF NOT EXISTS idx_symbol_deps_dst ON symbol_dependencies(repo_id, dst_symbol_id);
        CREATE INDEX IF NOT EXISTS idx_tu_obs_repo_file ON tu_observations(repo_id, file_path);
        CREATE INDEX IF NOT EXISTS idx_stats_snap_repo_time ON repo_stats_snapshots(repo_id, snapshot_at);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_index_runs_active_repo ON index_runs(repo_id) WHERE status IN ('queued', 'running', 'cancelling');
        """
        with self.connect() as conn:
            conn.executescript(schema)
        self._migrate_schema()

    def now(self) -> str:
        return datetime.now(UTC).isoformat()


    def _migrate_schema(self) -> None:
        self._ensure_column("index_run_scopes", "requested_scope_complete", "INTEGER NOT NULL DEFAULT 1")
        self._ensure_column("index_run_scopes", "full_repo_scope", "INTEGER NOT NULL DEFAULT 1")
        self._ensure_column("index_run_scopes", "coverage_kind", "TEXT NOT NULL DEFAULT 'full_repo_complete'")
        self._ensure_column("index_run_progress", "stage_message", "TEXT")
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE index_run_scopes
                SET requested_scope_complete = COALESCE(requested_scope_complete, scope_complete, 1),
                    full_repo_scope = COALESCE(full_repo_scope, CASE WHEN COALESCE(scope_complete, 1) = 1 THEN 1 ELSE 0 END),
                    coverage_kind = COALESCE(coverage_kind, CASE WHEN COALESCE(scope_complete, 1) = 1 THEN 'full_repo_complete' ELSE 'scoped_complete' END)
                """
            )

    def _ensure_column(self, table: str, column: str, definition: str) -> None:
        with self.connect() as conn:
            columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            with self.transaction() as conn:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def create_repository(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = self.now()
        row = {
            "id": payload["id"],
            "name": payload["name"],
            "root_path": payload["root_path"],
            "default_branch": payload.get("default_branch"),
            "python_version": payload.get("python_version", "3.13"),
            "config_json": json.dumps(payload.get("config_json", {}), ensure_ascii=False, sort_keys=True),
            "validation_status": payload.get("validation_status", "unknown"),
            "validation_message": payload.get("validation_message"),
            "validation_checked_at": payload.get("validation_checked_at"),
            "lifecycle_status": payload.get("lifecycle_status", "active"),
            "origin": payload.get("origin", "backend"),
            "fork_source_id": payload.get("fork_source_id"),
            "fork_revision": payload.get("fork_revision"),
            "fork_commit_sha": payload.get("fork_commit_sha"),
            "fork_snapshot_run_id": payload.get("fork_snapshot_run_id"),
            "is_ephemeral": int(payload.get("is_ephemeral", 0)),
            "expires_at": payload.get("expires_at"),
            "created_at": payload.get("created_at", now),
            "updated_at": payload.get("updated_at", now),
        }
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO repositories (
                    id, name, root_path, default_branch, python_version, config_json,
                    validation_status, validation_message, validation_checked_at, lifecycle_status,
                    origin, fork_source_id, fork_revision, fork_commit_sha, fork_snapshot_run_id,
                    is_ephemeral, expires_at, created_at, updated_at
                ) VALUES (
                    :id, :name, :root_path, :default_branch, :python_version, :config_json,
                    :validation_status, :validation_message, :validation_checked_at, :lifecycle_status,
                    :origin, :fork_source_id, :fork_revision, :fork_commit_sha, :fork_snapshot_run_id,
                    :is_ephemeral, :expires_at, :created_at, :updated_at
                )
                """,
                row,
            )
        return self.get_repository(payload["id"]) or row

    def update_repository(self, repo_id: str, **updates: Any) -> dict[str, Any] | None:
        if not updates:
            return self.get_repository(repo_id)
        updates = dict(updates)
        if "config_json" in updates and not isinstance(updates["config_json"], str):
            updates["config_json"] = json.dumps(updates["config_json"], ensure_ascii=False, sort_keys=True)
        updates["updated_at"] = self.now()
        columns = ", ".join(f"{key} = :{key}" for key in updates)
        updates["repo_id"] = repo_id
        with self.transaction() as conn:
            conn.execute(f"UPDATE repositories SET {columns} WHERE id = :repo_id", updates)
        return self.get_repository(repo_id)

    def get_repository(self, repo_id: str) -> dict[str, Any] | None:
        row = self.fetch_one("SELECT * FROM repositories WHERE id = ?", (repo_id,))
        if row and row.get("config_json"):
            row["config_json"] = json.loads(row["config_json"])
        return row

    def list_repositories(self, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        items = self.fetch_all(
            "SELECT * FROM repositories ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        total = self.fetch_one("SELECT COUNT(*) AS c FROM repositories") or {"c": 0}
        for item in items:
            if item.get("config_json"):
                item["config_json"] = json.loads(item["config_json"])
        return {
            "items": items,
            "total": total["c"],
            "offset": offset,
            "limit": limit,
            "has_more": offset + limit < total["c"],
        }

    def create_index_run(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = self.now()
        deadline = datetime.now(UTC) + timedelta(seconds=self.config.indexing.run_timeout_seconds)
        row = {
            "id": payload["id"],
            "repo_id": payload["repo_id"],
            "mode": payload["mode"],
            "base_revision": payload.get("base_revision"),
            "status": payload.get("status", "queued"),
            "created_at": payload.get("created_at", now),
            "started_at": payload.get("started_at"),
            "finished_at": payload.get("finished_at"),
            "deadline_at": payload.get("deadline_at", deadline.isoformat()),
            "cancel_requested_at": payload.get("cancel_requested_at"),
            "error_code": payload.get("error_code"),
            "error_message": payload.get("error_message"),
            "stats_json": json.dumps(payload.get("stats_json", {}), ensure_ascii=False, sort_keys=True),
        }
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO index_runs (
                    id, repo_id, mode, base_revision, status, created_at, started_at, finished_at,
                    deadline_at, cancel_requested_at, error_code, error_message, stats_json
                ) VALUES (
                    :id, :repo_id, :mode, :base_revision, :status, :created_at, :started_at, :finished_at,
                    :deadline_at, :cancel_requested_at, :error_code, :error_message, :stats_json
                )
                """,
                row,
            )
        return self.get_index_run(payload["repo_id"], payload["id"]) or row

    def update_index_run(self, repo_id: str, run_id: str, **updates: Any) -> dict[str, Any] | None:
        if not updates:
            return self.get_index_run(repo_id, run_id)
        if "stats_json" in updates and not isinstance(updates["stats_json"], str):
            updates["stats_json"] = json.dumps(updates["stats_json"], ensure_ascii=False, sort_keys=True)
        cols = ", ".join(f"{key} = :{key}" for key in updates)
        updates.update({"repo_id": repo_id, "run_id": run_id})
        with self.transaction() as conn:
            conn.execute(
                f"UPDATE index_runs SET {cols} WHERE repo_id = :repo_id AND id = :run_id",
                updates,
            )
        return self.get_index_run(repo_id, run_id)

    def get_index_run(self, repo_id: str, run_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM index_runs WHERE repo_id = ? AND id = ?",
            (repo_id, run_id),
        )
        if row and row.get("stats_json"):
            row["stats_json"] = json.loads(row["stats_json"])
        return row

    def list_index_runs(self, repo_id: str, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        items = self.fetch_all(
            "SELECT * FROM index_runs WHERE repo_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (repo_id, limit, offset),
        )
        total = self.fetch_one("SELECT COUNT(*) AS c FROM index_runs WHERE repo_id = ?", (repo_id,)) or {"c": 0}
        for item in items:
            if item.get("stats_json"):
                item["stats_json"] = json.loads(item["stats_json"])
        return {
            "items": items,
            "total": total["c"],
            "offset": offset,
            "limit": limit,
            "has_more": offset + limit < total["c"],
        }

    def get_active_run(self, repo_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM index_runs WHERE repo_id = ? AND status IN ('queued', 'running', 'cancelling') ORDER BY created_at DESC LIMIT 1",
            (repo_id,),
        )
        if row and row.get("stats_json"):
            row["stats_json"] = json.loads(row["stats_json"])
        return row

    def latest_succeeded_run(self, repo_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM index_runs WHERE repo_id = ? AND status = 'succeeded' ORDER BY finished_at DESC, created_at DESC LIMIT 1",
            (repo_id,),
        )
        if row and row.get("stats_json"):
            row["stats_json"] = json.loads(row["stats_json"])
        return row

    def latest_full_succeeded_run(self, repo_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            """
            SELECT r.*
            FROM index_runs r
            LEFT JOIN index_run_scopes s ON s.run_id = r.id
            WHERE r.repo_id = ?
              AND r.status = 'succeeded'
              AND COALESCE(s.full_repo_scope, 1) = 1
              AND COALESCE(s.requested_scope_complete, COALESCE(s.scope_complete, 1)) = 1
            ORDER BY r.finished_at DESC, r.created_at DESC
            LIMIT 1
            """,
            (repo_id,),
        )
        if row and row.get("stats_json"):
            row["stats_json"] = json.loads(row["stats_json"])
        return row

    def latest_scoped_succeeded_run(self, repo_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            """
            SELECT r.*
            FROM index_runs r
            LEFT JOIN index_run_scopes s ON s.run_id = r.id
            WHERE r.repo_id = ?
              AND r.status = 'succeeded'
              AND COALESCE(s.full_repo_scope, 1) = 0
              AND COALESCE(s.requested_scope_complete, COALESCE(s.scope_complete, 1)) = 1
            ORDER BY r.finished_at DESC, r.created_at DESC
            LIMIT 1
            """,
            (repo_id,),
        )
        if row and row.get("stats_json"):
            row["stats_json"] = json.loads(row["stats_json"])
        return row

    def latest_partial_run(self, repo_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            """
            SELECT r.*
            FROM index_runs r
            WHERE r.repo_id = ? AND r.status = 'partial'
            ORDER BY COALESCE(r.finished_at, r.created_at) DESC, r.created_at DESC
            LIMIT 1
            """,
            (repo_id,),
        )
        if row and row.get("stats_json"):
            row["stats_json"] = json.loads(row["stats_json"])
        return row

    def latest_queryable_run(self, repo_id: str) -> dict[str, Any] | None:
        return self.latest_full_succeeded_run(repo_id) or self.latest_scoped_succeeded_run(repo_id) or self.latest_partial_run(repo_id)

    def save_index_scope(
        self,
        repo_id: str,
        run_id: str,
        scope_request: dict[str, Any],
        resolved_scope: dict[str, Any],
        expansion_plan: dict[str, Any] | None = None,
        requested_scope_complete: bool = True,
        full_repo_scope: bool = True,
        coverage_kind: str = 'full_repo_complete',
    ) -> dict[str, Any] | None:
        row = {
            "run_id": run_id,
            "repo_id": repo_id,
            "scope_request_json": json.dumps(scope_request or {}, ensure_ascii=False, sort_keys=True),
            "resolved_scope_json": json.dumps(resolved_scope or {}, ensure_ascii=False, sort_keys=True),
            "expansion_plan_json": json.dumps(expansion_plan or {}, ensure_ascii=False, sort_keys=True),
            "requested_scope_complete": int(requested_scope_complete),
            "full_repo_scope": int(full_repo_scope),
            "coverage_kind": coverage_kind,
            "scope_complete": int(requested_scope_complete),
            "created_at": self.now(),
        }
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO index_run_scopes (
                    run_id, repo_id, scope_request_json, resolved_scope_json,
                    expansion_plan_json, requested_scope_complete, full_repo_scope,
                    coverage_kind, scope_complete, created_at
                ) VALUES (
                    :run_id, :repo_id, :scope_request_json, :resolved_scope_json,
                    :expansion_plan_json, :requested_scope_complete, :full_repo_scope,
                    :coverage_kind, :scope_complete, :created_at
                )
                """,
                row,
            )
        return self.get_index_scope(repo_id, run_id)

    def get_index_scope(self, repo_id: str, run_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM index_run_scopes WHERE repo_id = ? AND run_id = ?",
            (repo_id, run_id),
        )
        if not row:
            return None
        row["scope_request"] = json.loads(row.pop("scope_request_json"))
        row["resolved_scope"] = json.loads(row.pop("resolved_scope_json"))
        row["expansion_plan"] = json.loads(row.pop("expansion_plan_json"))
        requested_scope_complete = bool(row.get("requested_scope_complete", row.get("scope_complete", 1)))
        full_repo_scope = bool(row.get("full_repo_scope", requested_scope_complete))
        coverage_kind = row.get("coverage_kind") or ('full_repo_complete' if full_repo_scope and requested_scope_complete else 'scoped_complete')
        row["requested_scope_complete"] = requested_scope_complete
        row["full_repo_scope"] = full_repo_scope
        row["coverage_kind"] = coverage_kind
        row["scope_complete"] = requested_scope_complete
        return row

    def update_index_progress(self, repo_id: str, run_id: str, **updates: Any) -> dict[str, Any] | None:
        current = self.get_index_progress(repo_id, run_id) or {
            "run_id": run_id,
            "repo_id": repo_id,
            "state": "queued",
            "stage": "queued",
            "stage_message": "queued",
            "total_files": 0,
            "processed_files": 0,
            "failed_files": 0,
            "skipped_files": 0,
            "current_file": None,
            "last_completed_file": None,
            "partial_ready": False,
            "updated_at": self.now(),
        }
        merged = {**current, **updates}
        merged["partial_ready"] = int(bool(merged.get("partial_ready")))
        merged["updated_at"] = updates.get("updated_at", self.now())
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO index_run_progress (
                    run_id, repo_id, state, stage, stage_message, total_files, processed_files,
                    failed_files, skipped_files, current_file, last_completed_file,
                    partial_ready, updated_at
                ) VALUES (
                    :run_id, :repo_id, :state, :stage, :stage_message, :total_files, :processed_files,
                    :failed_files, :skipped_files, :current_file, :last_completed_file,
                    :partial_ready, :updated_at
                )
                """,
                merged,
            )
        return self.get_index_progress(repo_id, run_id)

    def get_index_progress(self, repo_id: str, run_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM index_run_progress WHERE repo_id = ? AND run_id = ?",
            (repo_id, run_id),
        )
        if row:
            row["partial_ready"] = bool(row["partial_ready"])
        return row

    def save_tu_observation(
        self,
        repo_id: str,
        run_id: str,
        file_path: str,
        language: str,
        extractor_kind: str,
        observation: dict[str, Any],
        compile_db_path: str | None = None,
        compile_command_hash: str | None = None,
    ) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO tu_observations (
                    run_id, repo_id, file_path, language, extractor_kind, compile_db_path, compile_command_hash, observation_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    repo_id,
                    file_path,
                    language,
                    extractor_kind,
                    compile_db_path,
                    compile_command_hash,
                    json.dumps(observation or {}, ensure_ascii=False, sort_keys=True),
                    self.now(),
                ),
            )

    def list_tu_observations(self, repo_id: str, file_path: str | None = None) -> list[dict[str, Any]]:
        if file_path:
            rows = self.fetch_all(
                "SELECT * FROM tu_observations WHERE repo_id = ? AND file_path = ? ORDER BY created_at DESC",
                (repo_id, file_path),
            )
        else:
            rows = self.fetch_all(
                "SELECT * FROM tu_observations WHERE repo_id = ? ORDER BY created_at DESC",
                (repo_id,),
            )
        for row in rows:
            if row.get('observation_json'):
                row['observation_json'] = json.loads(row['observation_json'])
        return rows

    def summarize_tu_observations(self, repo_id: str) -> dict[str, Any]:
        rows = self.list_tu_observations(repo_id)
        by_file: dict[str, dict[str, Any]] = {}
        extractor_counts: dict[str, int] = {}
        semantic_counts: dict[str, int] = {}
        for row in rows:
            extractor = row.get('extractor_kind') or 'unknown'
            extractor_counts[extractor] = extractor_counts.get(extractor, 0) + 1
            semantic_key = 'legacy_graph'
            if extractor.startswith('cpp_clangd_derived'):
                semantic_key = 'clangd_mainline'
            elif extractor.startswith('cpp_tooling_binary'):
                semantic_key = 'experimental_tooling'
            elif extractor.startswith('cpp_clang_ast'):
                semantic_key = 'experimental_clang_ast'
            semantic_counts[semantic_key] = semantic_counts.get(semantic_key, 0) + 1
            observation = row.get('observation_json') or {}
            item = by_file.setdefault(
                row['file_path'],
                {
                    'file_path': row['file_path'],
                    'observation_count': 0,
                    'merge_conflict': False,
                    'conflict_kinds': set(),
                    'extractor_kinds': set(),
                    'compile_command_hashes': set(),
                    'alias_symbol_count': 0,
                    'placeholder_symbol_count': 0,
                    'candidate_edge_count': 0,
                    'clangd_derived': False,
                    'derived_edge_count': 0,
                    'declaration_hint_count': 0,
                },
            )
            item['observation_count'] += 1
            item['merge_conflict'] = item['merge_conflict'] or bool(observation.get('merge_conflict'))
            item['extractor_kinds'].add(extractor)
            if row.get('compile_command_hash'):
                item['compile_command_hashes'].add(row['compile_command_hash'])
            item['alias_symbol_count'] = max(item['alias_symbol_count'], int(observation.get('alias_symbol_count') or 0))
            item['placeholder_symbol_count'] = max(item['placeholder_symbol_count'], int(observation.get('placeholder_symbol_count') or 0))
            item['candidate_edge_count'] = max(item['candidate_edge_count'], int(observation.get('candidate_edge_count') or 0))
            item['clangd_derived'] = item['clangd_derived'] or bool(observation.get('clangd_derived'))
            item['derived_edge_count'] = max(item['derived_edge_count'], int(observation.get('derived_edge_count') or 0))
            item['declaration_hint_count'] = max(item['declaration_hint_count'], int(observation.get('declaration_hint_count') or 0))
            for kind in observation.get('conflict_kinds') or []:
                item['conflict_kinds'].add(kind)
        files = []
        files_with_merge_conflict = 0
        clangd_derived_files = 0
        total_derived_edges = 0
        for item in sorted(by_file.values(), key=lambda entry: entry['file_path']):
            if item['merge_conflict']:
                files_with_merge_conflict += 1
            if item.get('clangd_derived'):
                clangd_derived_files += 1
            total_derived_edges += int(item.get('derived_edge_count') or 0)
            files.append(
                {
                    'file_path': item['file_path'],
                    'observation_count': item['observation_count'],
                    'merge_conflict': item['merge_conflict'],
                    'conflict_kinds': sorted(item['conflict_kinds']),
                    'extractor_kinds': sorted(item['extractor_kinds']),
                    'compile_command_count': len(item['compile_command_hashes']),
                    'alias_symbol_count': item['alias_symbol_count'],
                    'placeholder_symbol_count': item['placeholder_symbol_count'],
                    'candidate_edge_count': item['candidate_edge_count'],
                    'clangd_derived': bool(item.get('clangd_derived')),
                    'derived_edge_count': int(item.get('derived_edge_count') or 0),
                    'declaration_hint_count': int(item.get('declaration_hint_count') or 0),
                }
            )
        return {
            'total_observations': len(rows),
            'file_count': len(files),
            'files_with_merge_conflict': files_with_merge_conflict,
            'clangd_derived_files': clangd_derived_files,
            'total_derived_edges': total_derived_edges,
            'extractor_counts': extractor_counts,
            'semantic_counts': semantic_counts,
            'files': files,
        }

    def replace_file_state(
        self,
        repo_id: str,
        run_id: str,
        file_record: dict[str, Any],
        module_deps: list[dict[str, Any]],
        symbol_deps: list[dict[str, Any]],
        summaries: list[dict[str, Any]],
        cross_repo: list[dict[str, Any]],
    ) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO files (
                    repo_id, file_path, language, module_name, content_hash, size_bytes, mtime_ns,
                    parse_status, parse_error, active_version, last_index_run_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(repo_id, file_path) DO UPDATE SET
                    language = excluded.language,
                    module_name = excluded.module_name,
                    content_hash = excluded.content_hash,
                    size_bytes = excluded.size_bytes,
                    mtime_ns = excluded.mtime_ns,
                    parse_status = excluded.parse_status,
                    parse_error = excluded.parse_error,
                    active_version = excluded.active_version,
                    last_index_run_id = excluded.last_index_run_id
                """,
                (
                    repo_id,
                    file_record["file_path"],
                    file_record["language"],
                    file_record.get("module_name"),
                    file_record["content_hash"],
                    file_record["size_bytes"],
                    file_record.get("mtime_ns"),
                    file_record["parse_status"],
                    file_record.get("parse_error"),
                    file_record["active_version"],
                    run_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO file_index_states (run_id, repo_id, file_path, produced_version, graph_written, vector_written, metadata_committed)
                VALUES (?, ?, ?, ?, 1, 1, 1)
                ON CONFLICT(run_id, repo_id, file_path) DO UPDATE SET
                    produced_version = excluded.produced_version,
                    graph_written = excluded.graph_written,
                    vector_written = excluded.vector_written,
                    metadata_committed = excluded.metadata_committed
                """,
                (run_id, repo_id, file_record["file_path"], file_record["active_version"]),
            )
            module_name = file_record.get("module_name")
            if module_name:
                conn.execute(
                    "DELETE FROM module_dependencies WHERE repo_id = ? AND src_module = ?",
                    (repo_id, module_name),
                )
                for dep in module_deps:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO module_dependencies (
                            repo_id, src_module, dst_module, edge_kind, condition_tag, confidence, last_index_run_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            repo_id,
                            dep["src_module"],
                            dep["dst_module"],
                            dep["edge_kind"],
                            dep.get("condition_tag", "unconditional"),
                            dep.get("confidence", 1.0),
                            run_id,
                        ),
                    )
                conn.execute(
                    "DELETE FROM cross_repo_resolutions WHERE consumer_repo_id = ? AND src_module = ?",
                    (repo_id, module_name),
                )
                for res in cross_repo:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO cross_repo_resolutions (
                            consumer_repo_id, provider_repo_id, src_module, imported_module, imported_name,
                            target_symbol_id, relation_kind, provider_version, confidence, stale, last_index_run_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            repo_id,
                            res["provider_repo_id"],
                            res["src_module"],
                            res["imported_module"],
                            res.get("imported_name"),
                            res.get("target_symbol_id"),
                            res["relation_kind"],
                            res["provider_version"],
                            res.get("confidence", 1.0),
                            int(res.get("stale", 0)),
                            run_id,
                        ),
                    )
            symbol_ids = {summary["symbol_id"] for summary in summaries}
            if symbol_ids:
                placeholders = ",".join("?" for _ in symbol_ids)
                conn.execute(
                    f"DELETE FROM symbol_dependencies WHERE repo_id = ? AND src_symbol_id IN ({placeholders})",
                    (repo_id, *symbol_ids),
                )
                conn.execute(
                    f"DELETE FROM function_summaries WHERE repo_id = ? AND symbol_id IN ({placeholders})",
                    (repo_id, *symbol_ids),
                )
            for dep in symbol_deps:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO symbol_dependencies (
                        repo_id, src_symbol_id, dst_symbol_id, dep_kind, confidence, last_index_run_id
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        repo_id,
                        dep["src_symbol_id"],
                        dep["dst_symbol_id"],
                        dep["dep_kind"],
                        dep.get("confidence", 1.0),
                        run_id,
                    ),
                )
            for summary in summaries:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO function_summaries (
                        repo_id, symbol_id, file_path, version_hash, summary_json
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        repo_id,
                        summary["symbol_id"],
                        file_record["file_path"],
                        summary["version_hash"],
                        json.dumps(summary["summary_json"], ensure_ascii=False, sort_keys=True),
                    ),
                )

    def mark_file_deleted(self, repo_id: str, run_id: str, file_path: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO files (
                    repo_id, file_path, language, module_name, content_hash, size_bytes, mtime_ns,
                    parse_status, parse_error, active_version, last_index_run_id
                ) VALUES (?, ?, 'unknown', NULL, '', 0, NULL, 'deleted', NULL, 'deleted', ?)
                ON CONFLICT(repo_id, file_path) DO UPDATE SET
                    parse_status = 'deleted',
                    parse_error = NULL,
                    active_version = 'deleted',
                    last_index_run_id = excluded.last_index_run_id
                """,
                (repo_id, file_path, run_id),
            )

    def list_parse_errors(self, repo_id: str, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        items = self.fetch_all(
            """
            SELECT file_path, parse_status, parse_error, last_index_run_id
            FROM files
            WHERE repo_id = ? AND parse_status IN ('syntax_error', 'encoding_error', 'skipped')
            ORDER BY file_path ASC, last_index_run_id DESC
            LIMIT ? OFFSET ?
            """,
            (repo_id, limit, offset),
        )
        total = self.fetch_one(
            "SELECT COUNT(*) AS c FROM files WHERE repo_id = ? AND parse_status IN ('syntax_error', 'encoding_error', 'skipped')",
            (repo_id,),
        ) or {"c": 0}
        return {
            "items": items,
            "total": total["c"],
            "offset": offset,
            "limit": limit,
            "has_more": offset + limit < total["c"],
        }

    def get_file_records(self, repo_id: str) -> list[dict[str, Any]]:
        return self.fetch_all("SELECT * FROM files WHERE repo_id = ?", (repo_id,))

    def get_file_record(self, repo_id: str, file_path: str) -> dict[str, Any] | None:
        return self.fetch_one("SELECT * FROM files WHERE repo_id = ? AND file_path = ?", (repo_id, file_path))

    def replace_repo_packages(self, repo_id: str, run_id: str, packages: list[dict[str, Any]]) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM repo_packages WHERE repo_id = ?", (repo_id,))
            for pkg in packages:
                conn.execute(
                    """
                    INSERT INTO repo_packages (
                        repo_id, package_name, module_prefix, distribution, is_namespace, priority, last_index_run_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        repo_id,
                        pkg["package_name"],
                        pkg["module_prefix"],
                        pkg.get("distribution"),
                        int(pkg.get("is_namespace", 0)),
                        int(pkg.get("priority", 100)),
                        run_id,
                    ),
                )

    def list_repo_packages(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT rp.*, r.name AS repo_name
            FROM repo_packages rp
            JOIN repositories r ON r.id = rp.repo_id
            WHERE r.is_ephemeral = 0
            ORDER BY module_prefix ASC, priority ASC
            """
        )

    def mark_cross_repo_stale(self, provider_repo_id: str) -> int:
        with self.transaction() as conn:
            cursor = conn.execute(
                "UPDATE cross_repo_resolutions SET stale = 1 WHERE provider_repo_id = ?",
                (provider_repo_id,),
            )
            return cursor.rowcount

    def lookup_repo_packages(self, module_name: str) -> list[dict[str, Any]]:
        candidates = self.list_repo_packages()
        matches = [row for row in candidates if module_name == row["module_prefix"] or module_name.startswith(f"{row['module_prefix']}.")]
        matches.sort(key=lambda item: (-len(item["module_prefix"]), item["priority"], item["repo_id"]))
        return matches

    def get_function_summary(self, repo_id: str, symbol_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM function_summaries WHERE repo_id = ? AND symbol_id = ?",
            (repo_id, symbol_id),
        )
        if row:
            row["summary_json"] = json.loads(row["summary_json"])
        return row

    def list_function_summaries(self, repo_id: str) -> list[dict[str, Any]]:
        rows = self.fetch_all("SELECT * FROM function_summaries WHERE repo_id = ?", (repo_id,))
        for row in rows:
            row["summary_json"] = json.loads(row["summary_json"])
        return rows

    def delete_repo_metadata(self, repo_id: str) -> None:
        tables = [
            "repo_stats_snapshots",
            "repo_stats_current",
            "index_run_progress",
            "index_run_scopes",
            "file_index_states",
            "cross_repo_resolutions",
            "repo_packages",
            "function_summaries",
            "symbol_dependencies",
            "module_dependencies",
            "files",
            "index_runs",
            "repositories",
        ]
        with self.transaction() as conn:
            for table in tables:
                if table == "cross_repo_resolutions":
                    conn.execute(
                        "DELETE FROM cross_repo_resolutions WHERE consumer_repo_id = ? OR provider_repo_id = ?",
                        (repo_id, repo_id),
                    )
                elif table == "repo_packages":
                    conn.execute("DELETE FROM repo_packages WHERE repo_id = ?", (repo_id,))
                else:
                    conn.execute(f"DELETE FROM {table} WHERE repo_id = ?" if table != "repositories" else "DELETE FROM repositories WHERE id = ?", (repo_id,))

    def copy_repo_metadata(self, source_repo_id: str, target_repo_id: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO files (
                    repo_id, file_path, language, module_name, content_hash, size_bytes, mtime_ns,
                    parse_status, parse_error, active_version, last_index_run_id
                )
                SELECT ?, file_path, language, module_name, content_hash, size_bytes, mtime_ns,
                       parse_status, parse_error, active_version, last_index_run_id
                FROM files WHERE repo_id = ?
                """,
                (target_repo_id, source_repo_id),
            )
            conn.execute(
                """
                INSERT INTO module_dependencies (
                    repo_id, src_module, dst_module, edge_kind, condition_tag, confidence, last_index_run_id
                )
                SELECT ?, src_module, dst_module, edge_kind, condition_tag, confidence, last_index_run_id
                FROM module_dependencies WHERE repo_id = ?
                """,
                (target_repo_id, source_repo_id),
            )
            conn.execute(
                """
                INSERT INTO symbol_dependencies (
                    repo_id, src_symbol_id, dst_symbol_id, dep_kind, confidence, last_index_run_id
                )
                SELECT ?, src_symbol_id, dst_symbol_id, dep_kind, confidence, last_index_run_id
                FROM symbol_dependencies WHERE repo_id = ?
                """,
                (target_repo_id, source_repo_id),
            )
            conn.execute(
                """
                INSERT INTO function_summaries (
                    repo_id, symbol_id, file_path, version_hash, summary_json
                )
                SELECT ?, symbol_id, file_path, version_hash, summary_json
                FROM function_summaries WHERE repo_id = ?
                """,
                (target_repo_id, source_repo_id),
            )
            conn.execute(
                """
                INSERT INTO cross_repo_resolutions (
                    consumer_repo_id, provider_repo_id, src_module, imported_module, imported_name,
                    target_symbol_id, relation_kind, provider_version, confidence, stale, last_index_run_id
                )
                SELECT ?, provider_repo_id, src_module, imported_module, imported_name,
                       target_symbol_id, relation_kind, provider_version, confidence, stale, last_index_run_id
                FROM cross_repo_resolutions WHERE consumer_repo_id = ?
                """,
                (target_repo_id, source_repo_id),
            )
            stats = self.fetch_one("SELECT * FROM repo_stats_current WHERE repo_id = ?", (source_repo_id,))
            if stats:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO repo_stats_current (
                        repo_id, symbol_count, chunk_count, file_count, neo4j_node_count, neo4j_rel_count,
                        qdrant_point_count, metadata_row_count, symbol_stats_by_kind,
                        neo4j_estimated_size_mb, qdrant_estimated_size_mb, metadata_estimated_size_mb,
                        is_size_estimated, stats_generation, last_success_run_id, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        target_repo_id,
                        stats["symbol_count"],
                        stats["chunk_count"],
                        stats["file_count"],
                        stats["neo4j_node_count"],
                        stats["neo4j_rel_count"],
                        stats["qdrant_point_count"],
                        stats["metadata_row_count"],
                        stats["symbol_stats_by_kind"],
                        stats["neo4j_estimated_size_mb"],
                        stats["qdrant_estimated_size_mb"],
                        stats["metadata_estimated_size_mb"],
                        stats["is_size_estimated"],
                        stats["stats_generation"],
                        stats["last_success_run_id"],
                        self.now(),
                    ),
                )

    def update_repo_stats(self, repo_id: str, stats: dict[str, Any], last_success_run_id: str | None = None) -> None:
        current = self.fetch_one("SELECT stats_generation FROM repo_stats_current WHERE repo_id = ?", (repo_id,)) or {"stats_generation": 0}
        generation = int(current["stats_generation"]) + 1
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO repo_stats_current (
                    repo_id, symbol_count, chunk_count, file_count, neo4j_node_count, neo4j_rel_count,
                    qdrant_point_count, metadata_row_count, symbol_stats_by_kind,
                    neo4j_estimated_size_mb, qdrant_estimated_size_mb, metadata_estimated_size_mb,
                    is_size_estimated, stats_generation, last_success_run_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(repo_id) DO UPDATE SET
                    symbol_count = excluded.symbol_count,
                    chunk_count = excluded.chunk_count,
                    file_count = excluded.file_count,
                    neo4j_node_count = excluded.neo4j_node_count,
                    neo4j_rel_count = excluded.neo4j_rel_count,
                    qdrant_point_count = excluded.qdrant_point_count,
                    metadata_row_count = excluded.metadata_row_count,
                    symbol_stats_by_kind = excluded.symbol_stats_by_kind,
                    neo4j_estimated_size_mb = excluded.neo4j_estimated_size_mb,
                    qdrant_estimated_size_mb = excluded.qdrant_estimated_size_mb,
                    metadata_estimated_size_mb = excluded.metadata_estimated_size_mb,
                    is_size_estimated = excluded.is_size_estimated,
                    stats_generation = excluded.stats_generation,
                    last_success_run_id = excluded.last_success_run_id,
                    updated_at = excluded.updated_at
                """,
                (
                    repo_id,
                    int(stats.get("symbol_count", 0)),
                    int(stats.get("chunk_count", 0)),
                    int(stats.get("file_count", 0)),
                    int(stats.get("neo4j_node_count", 0)),
                    int(stats.get("neo4j_rel_count", 0)),
                    int(stats.get("qdrant_point_count", 0)),
                    int(stats.get("metadata_row_count", 0)),
                    json.dumps(stats.get("symbol_stats_by_kind", {}), ensure_ascii=False, sort_keys=True),
                    stats.get("neo4j_estimated_size_mb"),
                    stats.get("qdrant_estimated_size_mb"),
                    stats.get("metadata_estimated_size_mb"),
                    int(stats.get("is_size_estimated", 1)),
                    generation,
                    last_success_run_id,
                    self.now(),
                ),
            )
            conn.execute(
                """
                INSERT INTO repo_stats_snapshots (
                    repo_id, symbol_count, chunk_count, neo4j_node_count, neo4j_rel_count,
                    qdrant_point_count, metadata_row_count, neo4j_estimated_size_mb,
                    qdrant_estimated_size_mb, metadata_estimated_size_mb, snapshot_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    repo_id,
                    int(stats.get("symbol_count", 0)),
                    int(stats.get("chunk_count", 0)),
                    int(stats.get("neo4j_node_count", 0)),
                    int(stats.get("neo4j_rel_count", 0)),
                    int(stats.get("qdrant_point_count", 0)),
                    int(stats.get("metadata_row_count", 0)),
                    stats.get("neo4j_estimated_size_mb"),
                    stats.get("qdrant_estimated_size_mb"),
                    stats.get("metadata_estimated_size_mb"),
                    self.now(),
                ),
            )

    def list_active_forks(self, source_repo_id: str | None = None, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        where = ["is_ephemeral = 1", "lifecycle_status = 'active'"]
        params: list[Any] = []
        now = self.now()
        where.append("(expires_at IS NULL OR expires_at > ?)")
        params.append(now)
        if source_repo_id:
            where.append("fork_source_id = ?")
            params.append(source_repo_id)
        where_sql = " AND ".join(where)
        query = f"SELECT * FROM repositories WHERE {where_sql} ORDER BY created_at DESC LIMIT ? OFFSET ?"
        count_query = f"SELECT COUNT(*) AS c FROM repositories WHERE {where_sql}"
        params_with_page = [*params, limit, offset]
        items = self.fetch_all(query, tuple(params_with_page))
        total = self.fetch_one(count_query, tuple(params)) or {"c": 0}
        return {
            "items": items,
            "total": total["c"],
            "offset": offset,
            "limit": limit,
            "has_more": offset + limit < total["c"],
        }

    def extend_fork_ttl(self, repo_id: str, hours: int) -> dict[str, Any] | None:
        repo = self.get_repository(repo_id)
        if not repo:
            return None
        expires_at = datetime.fromisoformat(repo["expires_at"]) if repo.get("expires_at") else datetime.now(UTC)
        max_expiry = datetime.fromisoformat(repo["created_at"]) + timedelta(hours=self.config.fork.max_ttl_hours)
        new_expiry = min(expires_at + timedelta(hours=hours), max_expiry)
        return self.update_repository(repo_id, expires_at=new_expiry.isoformat())

    def dashboard_recent_runs(self, limit: int) -> list[dict[str, Any]]:
        rows = self.fetch_all(
            "SELECT * FROM index_runs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        for row in rows:
            if row.get("stats_json"):
                row["stats_json"] = json.loads(row["stats_json"])
        return rows

    def dashboard_storage_rows(self) -> list[dict[str, Any]]:
        rows = self.fetch_all(
            """
            SELECT s.*, r.name AS repo_name
            FROM repo_stats_current s
            JOIN repositories r ON r.id = s.repo_id
            ORDER BY r.name ASC
            """
        )
        for row in rows:
            row["symbol_stats_by_kind"] = json.loads(row["symbol_stats_by_kind"] or "{}")
        return rows

    def dashboard_repo_stats(self, repo_id: str) -> dict[str, Any] | None:
        row = self.fetch_one(
            "SELECT * FROM repo_stats_current WHERE repo_id = ?",
            (repo_id,),
        )
        if row:
            row["symbol_stats_by_kind"] = json.loads(row["symbol_stats_by_kind"] or "{}")
        return row

    def dashboard_snapshots(self, repo_id: str | None = None, limit: int = 1000) -> list[dict[str, Any]]:
        if repo_id:
            return self.fetch_all(
                "SELECT * FROM repo_stats_snapshots WHERE repo_id = ? ORDER BY snapshot_at ASC LIMIT ?",
                (repo_id, limit),
            )
        return self.fetch_all(
            "SELECT * FROM repo_stats_snapshots ORDER BY snapshot_at ASC LIMIT ?",
            (limit,),
        )
