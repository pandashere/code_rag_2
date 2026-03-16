from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from api.errors import DomainError
from config import AppConfig
from embedding.embedder import Embedder
from indexing.concurrency import ConcurrencyController, IndexLockError
from indexing.pipeline import IndexingPipeline
from indexing.scope_planner import ScopePlanner
from indexing.validation import RepositoryValidator
from observability.metrics import GLOBAL_METRICS
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB
from storage.repositories import RepositoryStore
from storage.registry_store import RegistryStore
from storage.vector_store import LocalVectorStore


class IndexingService:
    def __init__(
        self,
        repositories: RepositoryStore,
        metadata: MetadataDB,
        graph_store: LocalGraphStore,
        vector_store: LocalVectorStore,
        registry_store: RegistryStore,
        embedder: Embedder,
        config: AppConfig,
    ) -> None:
        self.repositories = repositories
        self.metadata = metadata
        self.pipeline = IndexingPipeline(metadata, graph_store, vector_store, registry_store, embedder, config)
        self.concurrency = ConcurrencyController(metadata)
        self.scope_planner = ScopePlanner(config)
        self.validator = RepositoryValidator(metadata, config)
        self._executor = ThreadPoolExecutor(max_workers=max(1, min(config.indexing.workers, 4)))
        self._futures: dict[str, Future[Any]] = {}
        self._start_locks: dict[str, threading.Lock] = {}

    def _get_repo_or_error(self, repo_id: str) -> dict[str, Any]:
        repo = self.repositories.get(repo_id)
        if not repo:
            raise DomainError('REPO_NOT_FOUND', f"Repository '{repo_id}' not found")
        if repo.get('lifecycle_status') == 'deleting':
            raise DomainError('REPO_DELETING', f"Repository '{repo_id}' is deleting")
        if repo.get('validation_status') == 'error':
            raise DomainError('VALIDATION_FAILED', repo.get('validation_message') or 'Repository validation failed')
        return repo

    def _resolve_scope(self, repo: dict[str, Any], scope_request: dict[str, Any] | None = None) -> dict[str, Any]:
        resolved = self.scope_planner.resolve(repo['root_path'], scope_request)
        if resolved['explicit_scope'] and not resolved['requested_files']:
            raise DomainError('INVALID_REQUEST', 'Scope preview resolved to 0 files', {'scope': resolved})
        return resolved

    def _index_in_progress_error(self, repo_id: str, run_id: str | None = None) -> DomainError:
        active = self.metadata.get_active_run(repo_id)
        chosen = run_id or (active['id'] if active else None)
        details = {'run_id': chosen} if chosen else {}
        return DomainError('INDEX_IN_PROGRESS', f"Index run already active for repo '{repo_id}'", details)

    def _acquire_start_lock(self, repo_id: str) -> threading.Lock:
        lock = self._start_locks.setdefault(repo_id, threading.Lock())
        if not lock.acquire(blocking=False):
            raise self._index_in_progress_error(repo_id)
        return lock

    def _refresh_validation(self, repo: dict[str, Any]) -> dict[str, Any]:
        validation = self.validator.inspect(repo['root_path'], repo.get('config_json'))
        payload_config = dict(repo.get('config_json') or {})
        system_meta = dict(payload_config.get('_system') or {})
        system_meta['language_support'] = validation.get('language_support', {})
        payload_config['_system'] = system_meta
        updated = self.repositories.update(
            repo['id'],
            config_json=payload_config,
            validation_status=validation['status'],
            validation_message=validation['message'],
            validation_checked_at=self.metadata.now(),
        )
        return updated or {**repo, 'config_json': payload_config, 'validation_status': validation['status'], 'validation_message': validation['message']}

    def _effective_mode(self, repo: dict[str, Any], requested_mode: str) -> tuple[str, dict[str, Any], list[str]]:
        refreshed = self._refresh_validation(repo)
        cpp = ((refreshed.get('config_json') or {}).get('_system') or {}).get('language_support', {}).get('cpp') or {}
        previous_cpp = ((repo.get('config_json') or {}).get('_system') or {}).get('language_support', {}).get('cpp') or {}
        changed_files: list[str] = []
        if requested_mode != 'full' and cpp.get('compile_db_hash') and cpp.get('compile_db_hash') != previous_cpp.get('compile_db_hash'):
            current_map = cpp.get('compile_command_file_hashes') or {}
            previous_map = previous_cpp.get('compile_command_file_hashes') or {}
            changed_files = sorted({key for key in {*current_map.keys(), *previous_map.keys()} if current_map.get(key) != previous_map.get(key)})
            if changed_files and len(changed_files) <= 8:
                return requested_mode, refreshed, changed_files
            return 'full', refreshed, []
        return requested_mode, refreshed, changed_files

    def preview(self, repo_id: str, scope_request: dict[str, Any] | None = None) -> dict[str, Any]:
        repo = self._get_repo_or_error(repo_id)
        resolved = self._resolve_scope(repo, scope_request)
        return {
            'repo_id': repo_id,
            'candidate_file_count': resolved['candidate_file_count'],
            'included_file_count': resolved['included_file_count'],
            'language_breakdown': resolved['language_breakdown'],
            'excluded_summary': resolved['excluded_summary'],
            'expansion_plan': resolved['expansion_plan'],
            'explicit_scope': resolved['explicit_scope'],
            'profile': resolved['profile'],
            'files_preview': resolved['files_preview'],
            'effective_include_globs': resolved['effective_include_globs'],
            'effective_exclude_globs': resolved['effective_exclude_globs'],
            'scope_request': resolved['scope_request'],
        }

    def start(self, repo_id: str, mode: str = 'incremental', scope_request: dict[str, Any] | None = None) -> dict:
        lock = self._acquire_start_lock(repo_id)
        try:
            repo = self._get_repo_or_error(repo_id)
            mode, repo, forced_changed_files = self._effective_mode(repo, mode)
            try:
                self.concurrency.ensure_repo_idle(repo_id)
            except IndexLockError as exc:
                raise self._index_in_progress_error(repo_id, str(exc))
            resolved = self._resolve_scope(repo, scope_request)
            GLOBAL_METRICS.record('index_run_count', 1)
            try:
                return self.pipeline.run(
                    repo,
                    mode=mode,
                    requested_files=resolved['requested_files'],
                    scope_request=scope_request,
                    resolved_scope=resolved,
                    forced_changed_files=forced_changed_files,
                )
            except sqlite3.IntegrityError as exc:
                if 'index_runs.repo_id' in str(exc):
                    raise self._index_in_progress_error(repo_id)
                raise
        finally:
            lock.release()

    def create_task(self, repo_id: str, mode: str = 'incremental', scope_request: dict[str, Any] | None = None) -> dict[str, Any]:
        lock = self._acquire_start_lock(repo_id)
        try:
            repo = self._get_repo_or_error(repo_id)
            mode, repo, forced_changed_files = self._effective_mode(repo, mode)
            try:
                self.concurrency.ensure_repo_idle(repo_id)
            except IndexLockError as exc:
                raise self._index_in_progress_error(repo_id, str(exc))
            resolved = self._resolve_scope(repo, scope_request)
            run_id = f"run_async_{self.metadata.now().replace(':', '').replace('-', '').replace('.', '')}"
            try:
                self.metadata.create_index_run(
                    {
                        'id': run_id,
                        'repo_id': repo_id,
                        'mode': mode,
                        'status': 'queued',
                        'stats_json': {'files_processed': 0, 'files_failed': 0, 'files_skipped': 0},
                    }
                )
            except sqlite3.IntegrityError as exc:
                if 'index_runs.repo_id' in str(exc):
                    raise self._index_in_progress_error(repo_id)
                raise
            self.metadata.save_index_scope(
                repo_id,
                run_id,
                scope_request or resolved['scope_request'],
                resolved,
                resolved.get('expansion_plan', {}),
                requested_scope_complete=bool(resolved.get('requested_scope_complete', False)),
                full_repo_scope=bool(resolved.get('full_repo_scope', False)),
                coverage_kind=resolved.get('coverage_kind', 'partial_in_progress'),
            )
            self.metadata.update_index_progress(
                repo_id,
                run_id,
                state='queued',
                stage='queued',
                stage_message='queued',
                total_files=resolved['included_file_count'],
                processed_files=0,
                failed_files=0,
                skipped_files=0,
                current_file=None,
                last_completed_file=None,
                partial_ready=False,
            )
            GLOBAL_METRICS.record('index_run_count', 1)
            future = self._executor.submit(
                self._run_task,
                repo,
                run_id,
                mode,
                scope_request or resolved['scope_request'],
                resolved,
                forced_changed_files,
            )
            self._futures[run_id] = future
            return self.get_task(repo_id, run_id)
        finally:
            lock.release()

    def _run_task(
        self,
        repo: dict[str, Any],
        run_id: str,
        mode: str,
        scope_request: dict[str, Any],
        resolved_scope: dict[str, Any],
        forced_changed_files: list[str],
    ) -> dict[str, Any]:
        try:
            return self.pipeline.run(
                repo,
                mode=mode,
                requested_files=resolved_scope['requested_files'],
                run_id=run_id,
                scope_request=scope_request,
                resolved_scope=resolved_scope,
                forced_changed_files=forced_changed_files,
            )
        except Exception as exc:
            self.metadata.update_index_run(repo['id'], run_id, status='failed', finished_at=self.metadata.now(), error_message=str(exc))
            self.metadata.update_index_progress(repo['id'], run_id, state='failed', stage='completed', stage_message='failed', current_file=None, partial_ready=False)
            raise
        finally:
            self._futures.pop(run_id, None)

    def get_task(self, repo_id: str, run_id: str) -> dict[str, Any]:
        run = self.metadata.get_index_run(repo_id, run_id)
        if not run:
            raise DomainError('RUN_NOT_FOUND', f"Run '{run_id}' not found")
        return {
            **run,
            'progress': self.metadata.get_index_progress(repo_id, run_id),
            'scope': self.metadata.get_index_scope(repo_id, run_id),
        }

    def get_progress(self, repo_id: str, run_id: str) -> dict[str, Any]:
        progress = self.metadata.get_index_progress(repo_id, run_id)
        if not progress:
            raise DomainError('RUN_NOT_FOUND', f"Run '{run_id}' not found")
        return progress

    def cancel(self, repo_id: str, run_id: str) -> dict:
        run = self.metadata.get_index_run(repo_id, run_id)
        if not run:
            raise DomainError('RUN_NOT_FOUND', f"Run '{run_id}' not found")
        if run['status'] not in {'queued', 'running', 'cancelling'}:
            raise DomainError('CANCEL_NOT_ALLOWED', f"Run '{run_id}' cannot be cancelled")
        status = 'cancelled' if run['status'] == 'queued' else 'cancelling'
        updated = self.metadata.update_index_run(repo_id, run_id, status=status, cancel_requested_at=self.metadata.now())
        self.metadata.update_index_progress(repo_id, run_id, state=status, stage='completed' if status == 'cancelled' else 'cancelling', stage_message='cancelled' if status == 'cancelled' else 'cancelling run')
        return updated
