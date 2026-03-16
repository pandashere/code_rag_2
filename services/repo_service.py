from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from api.errors import DomainError
from config import AppConfig
from indexing.validation import RepositoryValidator
from services.coverage_logic import build_coverage_scope, collect_run_state, compute_flags, compute_readiness_level
from services.cpp_backend_logic import build_cpp_backend_snapshot, build_cpp_mainline_summary
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB
from storage.repositories import RepositoryStore
from storage.vector_store import LocalVectorStore


class RepoService:
    def __init__(
        self,
        repositories: RepositoryStore,
        metadata: MetadataDB,
        graph_store: LocalGraphStore,
        vector_store: LocalVectorStore,
        config: AppConfig,
    ) -> None:
        self.repositories = repositories
        self.metadata = metadata
        self.graph_store = graph_store
        self.vector_store = vector_store
        self.validator = RepositoryValidator(metadata, config)
        self.config = config

    def register(self, name: str, root_path: str, config_json: dict | None = None, default_branch: str | None = None) -> dict[str, Any]:
        validation = self.validator.inspect(root_path, config_json)
        status = validation['status']
        message = validation['message']
        payload_config = dict(config_json or {})
        system_meta = dict(payload_config.get('_system') or {})
        system_meta['language_support'] = validation.get('language_support', {})
        payload_config['_system'] = system_meta
        repo_id = f"repo_{uuid.uuid4().hex}"
        repo = self.repositories.create(
            {
                "id": repo_id,
                "name": name,
                "root_path": str(Path(root_path).resolve()),
                "default_branch": default_branch,
                "config_json": payload_config,
                "validation_status": status,
                "validation_message": message,
                "validation_checked_at": self.metadata.now(),
            }
        )
        self.graph_store.ensure_indexes(repo_id)
        self.vector_store.create_or_replace_collection(repo_id)
        return repo

    def list(self, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        page = self.repositories.list(offset=offset, limit=limit)
        return {**page, 'items': [self._annotate_repo(dict(repo)) for repo in page['items']]}

    def get(self, repo_id: str) -> dict[str, Any]:
        repo = self.repositories.get(repo_id)
        if not repo:
            raise DomainError('REPO_NOT_FOUND', f"Repository '{repo_id}' not found")
        return self._annotate_repo(repo)

    def coverage(self, repo_id: str) -> dict[str, Any]:
        repo = self.get(repo_id)
        latest_queryable = self.metadata.latest_queryable_run(repo_id)
        active_run = self.metadata.get_active_run(repo_id)
        active_run_id = active_run['id'] if active_run else None
        queryable_run_id = latest_queryable['id'] if latest_queryable else active_run_id
        scope = self.metadata.get_index_scope(repo_id, queryable_run_id) if queryable_run_id else None
        progress = self.metadata.get_index_progress(repo_id, queryable_run_id) if queryable_run_id else None
        coverage_scope = build_coverage_scope(scope, progress, repo['readiness_level'], queryable_run_id)
        resolved_scope = (scope or {}).get('resolved_scope') or None
        cpp_support = dict((repo.get('language_support', {}) or {}).get('cpp') or {})
        cpp_enabled = cpp_support.get('detected')
        tu_summary = self.metadata.summarize_tu_observations(repo_id) if cpp_enabled else None
        ownership_summary = self.graph_store.summarize_alias_groups(repo_id) if cpp_enabled else None
        language_support = dict(repo.get('language_support', {}) or {})
        language_coverage: dict[str, Any] = {}
        if cpp_enabled:
            cpp_snapshot = build_cpp_backend_snapshot(cpp_support, tu_summary, self.config.cpp.backend_preference)
            language_support['cpp'] = cpp_snapshot
            cpp_mainline_summary = build_cpp_mainline_summary(cpp_snapshot, (tu_summary or {}).get('semantic_counts', {}))
            language_coverage['cpp'] = dict(cpp_mainline_summary or {})
        return {
            'repo_id': repo_id,
            'readiness_level': repo['readiness_level'],
            'language_support': language_support,
            'language_coverage': language_coverage,
            'cpp_mainline_summary': language_coverage.get('cpp'),
            'tu_observation_summary': tu_summary,
            'ownership_summary': ownership_summary,
            'query_ready': repo['query_ready'],
            'full_repo_ready': repo['full_repo_ready'],
            'scope_ready': repo['scope_ready'],
            'active_run': active_run,
            'latest_queryable_run': latest_queryable,
            'coverage_scope': coverage_scope,
            'scope_request': (scope or {}).get('scope_request'),
            'resolved_scope': resolved_scope,
            'excluded_summary': (resolved_scope or {}).get('excluded_summary', []),
        }

    def _annotate_repo(self, repo: dict[str, Any]) -> dict[str, Any]:
        run_state = collect_run_state(self.metadata, repo['id'])
        readiness_level = compute_readiness_level(repo, run_state, self.metadata.now())
        flags = compute_flags(readiness_level)
        repo['latest_success_run'] = run_state['full_run'] or run_state['scoped_run'] or self.metadata.latest_succeeded_run(repo['id'])
        repo['language_support'] = ((repo.get('config_json') or {}).get('_system') or {}).get('language_support', {})
        cpp_support = dict((repo['language_support'] or {}).get('cpp') or {})
        repo['cpp_mainline_summary'] = None
        if cpp_support.get('detected'):
            tu_summary = self.metadata.summarize_tu_observations(repo['id'])
            cpp_snapshot = build_cpp_backend_snapshot(cpp_support, tu_summary, self.config.cpp.backend_preference)
            repo['language_support'] = {
                **(repo['language_support'] or {}),
                'cpp': cpp_snapshot,
            }
            repo['cpp_mainline_summary'] = build_cpp_mainline_summary(cpp_snapshot)
        repo['latest_queryable_run'] = run_state['latest_queryable_run']
        repo['partial_run'] = run_state['partial_run']
        repo['scoped_run'] = run_state['scoped_run']
        repo['active_run'] = run_state['active_run']
        repo['readiness_level'] = readiness_level
        repo.update(flags)
        return repo

    def delete(self, repo_id: str) -> None:
        repo = self.get(repo_id)
        if repo.get('lifecycle_status') == 'deleting':
            raise DomainError('REPO_DELETING', f"Repository '{repo_id}' is deleting")
        self.repositories.update(repo_id, lifecycle_status='deleting')
        self.graph_store.drop_repo(repo_id)
        self.vector_store.drop_repo(repo_id)
        self.repositories.delete(repo_id)

    def errors(self, repo_id: str, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        self.get(repo_id)
        return self.metadata.list_parse_errors(repo_id, offset=offset, limit=limit)

    def runs(self, repo_id: str, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        self.get(repo_id)
        page = self.metadata.list_index_runs(repo_id, offset=offset, limit=limit)
        for item in page['items']:
            item['progress'] = self.metadata.get_index_progress(repo_id, item['id'])
            item['scope'] = self.metadata.get_index_scope(repo_id, item['id'])
        return page

    def run(self, repo_id: str, run_id: str) -> dict[str, Any]:
        self.get(repo_id)
        run = self.metadata.get_index_run(repo_id, run_id)
        if not run:
            raise DomainError('RUN_NOT_FOUND', f"Run '{run_id}' not found")
        run['progress'] = self.metadata.get_index_progress(repo_id, run_id)
        run['scope'] = self.metadata.get_index_scope(repo_id, run_id)
        return run
