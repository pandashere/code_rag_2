from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from indexing.scope_planner import ScopePlanner
from query.architecture import classify_symbol_role
from services.coverage_logic import blocking_reason, next_actions
from services.cpp_backend_logic import build_cpp_mainline_summary


@dataclass
class MCPTaskAdapterConfig:
    repo_root: str
    repo_name: str = 'agent-eval-repo'
    profile: str = 'core_source'


class MCPTaskAdapter:
    def __init__(self, services: dict[str, Any], scope_planner: ScopePlanner, config: MCPTaskAdapterConfig) -> None:
        self.services = services
        self.scope_planner = scope_planner
        self.config = config

    def _normalize_repo_id(self, repo_id: str | None) -> str | None:
        if repo_id in {None, '', 'None', 'null', 'NULL'}:
            return None
        return repo_id

    def ensure_repo(self, repo_id: str | None = None) -> dict[str, Any]:
        repo_id = self._normalize_repo_id(repo_id)
        if repo_id:
            repo = self.services['repo'].get(repo_id)
        else:
            root = Path(self.config.repo_root).resolve().as_posix()
            repos = self.services['repo'].list(offset=0, limit=1000)['items']
            repo = next((item for item in repos if item['root_path'] == root), None)
            if not repo:
                repo = self.services['repo'].register(self.config.repo_name, root)
            repo = self.services['repo'].get(repo['id'])
        if not repo.get('query_ready'):
            scope_request = {'profile': self.config.profile}
            self.services['indexing'].start(repo['id'], mode='incremental', scope_request=scope_request)
            repo = self.services['repo'].get(repo['id'])
        return repo

    def list_repositories(self) -> dict[str, Any]:
        return self.services['repo'].list(offset=0, limit=1000)

    def repo_coverage(self, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['repo'].coverage(repo['id'])


    def _cpp_backend_from_coverage(self, coverage: dict[str, Any]) -> dict[str, Any]:
        return ((coverage.get('language_support') or {}).get('cpp') or {})

    def _cpp_mainline_summary_from_coverage(self, coverage: dict[str, Any]) -> dict[str, Any] | None:
        return build_cpp_mainline_summary(self._cpp_backend_from_coverage(coverage))

    def explain_repo_readiness(self, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        coverage = self.services['repo'].coverage(repo['id'])
        readiness = coverage['readiness_level']
        return {
            'repo': repo,
            'coverage': coverage,
            'readiness_level': readiness,
            'query_ready': coverage['query_ready'],
            'scope_ready': coverage['scope_ready'],
            'full_repo_ready': coverage['full_repo_ready'],
            'blocking_reason': blocking_reason(readiness),
            'human_summary': f"readiness={readiness}, query_ready={coverage['query_ready']}, coverage_kind={coverage['coverage_scope']['coverage_kind']}",
            'next_actions': next_actions(readiness, coverage['coverage_scope']),
        }

    def code_search(self, query: str, max_results: int = 5, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['query'].search(repo['id'], query, max_results)

    def find_definition(
        self,
        qualified_name: str | None = None,
        symbol_id: str | None = None,
        repo_id: str | None = None,
        follow_cross_repo: bool = False,
    ) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['query'].definition(repo['id'], symbol_id=symbol_id, qualified_name=qualified_name, follow_cross_repo=follow_cross_repo)

    def get_code_context(self, symbol_or_query: str, token_budget: int = 1200, repo_id: str | None = None, follow_cross_repo: bool = False) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['query'].context(repo['id'], symbol_or_query, token_budget, follow_cross_repo)

    def find_callers(self, symbol_id: str, depth: int = 2, max_results: int = 10, include_candidates: bool = False, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['query'].callers(repo['id'], symbol_id, depth, include_candidates, max_results)

    def find_callees(self, symbol_id: str, depth: int = 2, max_results: int = 10, include_candidates: bool = False, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['query'].callees(repo['id'], symbol_id, depth, include_candidates, max_results)

    def architecture_overview(self, repo_id: str | None = None, max_items: int = 10) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['query'].architecture_overview(repo['id'], max_items)

    def find_entry_to_backend_path(self, symbol_or_query: str, max_paths: int = 5, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        return self.services['query'].architecture_paths(repo['id'], symbol_or_query, max_paths)

    def explain_scope_miss(self, qualified_name: str | None = None, symbol_or_query: str | None = None, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        rid = repo['id']
        coverage = self.services['repo'].coverage(rid)
        requested_scope = set((coverage.get('resolved_scope') or {}).get('requested_files') or [])
        target = qualified_name or symbol_or_query or ''
        cpp_backend = self._cpp_backend_from_coverage(coverage)
        definition = self.services['query'].definition(rid, qualified_name=qualified_name) if qualified_name else {'items': []}
        cpp_mainline_summary = self._cpp_mainline_summary_from_coverage(coverage) or {}
        if definition.get('items'):
            return {
                'miss_kind': 'not_a_miss',
                'found_in_index': True,
                'likely_out_of_scope': False,
                'definition': definition,
                'coverage': coverage,
                'candidate_locations': [],
                'recommended_expansion': [],
                'confidence': 1.0,
                'cpp_mainline_summary': cpp_mainline_summary,
                'semantic_mainline': cpp_mainline_summary.get('semantic_mainline'),
                'mainline_status': cpp_mainline_summary.get('mainline_status'),
                'atomic_backend': cpp_mainline_summary.get('atomic_backend'),
                'derived_graph_status': cpp_mainline_summary.get('derived_graph_status'),
                'limitations': cpp_mainline_summary.get('limitations', []),
            }
        visible_files = self.scope_planner.detector.discover_files(self.config.repo_root, exclude_globs=self.scope_planner.default_exclude_patterns())
        basename = target.split('.')[-1]
        module_paths = []
        if qualified_name and '.' in target:
            module_name = target.rsplit('.', 1)[0]
            module_base = module_name.replace('.', '/')
            module_paths.extend([
                module_base + '.py',
                module_base + '/__init__.py',
                module_base + '.c',
                module_base + '.cc',
                module_base + '.cpp',
                module_base + '.cxx',
                module_base + '.h',
                module_base + '.hh',
                module_base + '.hpp',
                module_base + '.hxx',
            ])
        content_suffixes = {'.py', '.pyi', '.c', '.cc', '.cpp', '.cxx', '.h', '.hh', '.hpp', '.hxx'}
        candidates: list[str] = []
        for path in visible_files:
            if module_paths and path in module_paths:
                candidates.append(path)
                continue
            if basename and basename.lower() in path.lower():
                candidates.append(path)
                continue
            if basename and Path(self.config.repo_root, path).suffix in content_suffixes:
                try:
                    content = Path(self.config.repo_root, path).read_text(encoding='utf-8', errors='ignore')
                except Exception:
                    continue
                if basename in content:
                    candidates.append(path)
        deduped = []
        seen = set()
        for item in candidates:
            if item not in seen:
                deduped.append(item)
                seen.add(item)
        out_of_scope = any(item not in requested_scope for item in deduped) and not coverage['coverage_scope']['full_repo_scope']
        expansion = []
        for item in deduped[:5]:
            top = item.split('/')[0]
            if top not in {entry.get('dirs', [None])[0] for entry in expansion if entry.get('dirs')}:
                expansion.append({'files': [item], 'dirs': [top], 'profile': None, 'reason': 'candidate match outside current indexed scope'})
        if not expansion and not coverage['coverage_scope']['full_repo_scope']:
            expansion.append({'files': [], 'dirs': [], 'profile': 'full_repo', 'reason': 'candidate not found inside current scoped index'})
        miss_kind = 'likely_out_of_scope' if out_of_scope else 'no_candidate_found' if not deduped else 'not_in_index'
        confidence = 0.85 if out_of_scope else 0.65 if deduped and cpp_backend.get('atomic_backend', '').startswith('clangd') else 0.55 if deduped else 0.2
        return {
            'miss_kind': miss_kind,
            'found_in_index': False,
            'likely_out_of_scope': out_of_scope,
            'coverage': coverage,
            'candidate_locations': deduped[:10],
            'recommended_expansion': expansion,
            'confidence': confidence,
            'cpp_mainline_summary': cpp_mainline_summary,
            'semantic_mainline': cpp_mainline_summary.get('semantic_mainline'),
            'mainline_status': cpp_mainline_summary.get('mainline_status'),
            'atomic_backend': cpp_mainline_summary.get('atomic_backend'),
            'derived_graph_status': cpp_mainline_summary.get('derived_graph_status'),
            'limitations': cpp_mainline_summary.get('limitations', []),
            'scope_reasons': [
                {
                    'coverage_kind': coverage['coverage_scope']['coverage_kind'],
                    'profile': coverage['coverage_scope'].get('profile'),
                    'effective_exclude_globs': coverage['coverage_scope'].get('effective_exclude_globs', [])[:10],
                }
            ],
        }

    def explain_state_derivation(self, topic: str, repo_id: str | None = None, warning_code: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        rid = repo['id']
        coverage = self.services['repo'].coverage(rid)
        decision_path = []
        source_refs = []
        if topic == 'repo_readiness':
            decision_path = [
                {'step': 'Scope request persisted', 'function': 'storage.metadata_db.MetadataDB.save_index_scope', 'field': 'full_repo_scope'},
                {'step': 'Latest run classified as full/scoped/partial', 'function': 'storage.metadata_db.MetadataDB.latest_full_succeeded_run / latest_scoped_succeeded_run / latest_partial_run', 'field': 'requested_scope_complete'},
                {'step': 'Repo readiness annotated', 'function': 'services.repo_service.RepoService._annotate_repo', 'field': 'readiness_level'},
            ]
            source_refs = [
                {'qualified_name': 'indexing.scope_planner.ScopePlanner.resolve', 'file_path': 'indexing/scope_planner.py'},
                {'qualified_name': 'storage.metadata_db.MetadataDB.save_index_scope', 'file_path': 'storage/metadata_db.py'},
                {'qualified_name': 'services.repo_service.RepoService._annotate_repo', 'file_path': 'services/repo_service.py'},
            ]
            state_value = coverage['readiness_level']
        elif topic == 'coverage_kind':
            decision_path = [
                {'step': 'Resolved scope chooses full/scoped profile', 'function': 'indexing.scope_planner.ScopePlanner.resolve', 'field': 'coverage_kind'},
                {'step': 'Pipeline finalizes requested scope completion', 'function': 'indexing.pipeline.IndexingPipeline.run', 'field': 'requested_scope_complete'},
                {'step': 'Coverage returned to callers', 'function': 'services.repo_service.RepoService.coverage', 'field': 'coverage_scope.coverage_kind'},
            ]
            source_refs = [
                {'qualified_name': 'indexing.scope_planner.ScopePlanner.resolve', 'file_path': 'indexing/scope_planner.py'},
                {'qualified_name': 'indexing.pipeline.IndexingPipeline.run', 'file_path': 'indexing/pipeline.py'},
                {'qualified_name': 'services.repo_service.RepoService.coverage', 'file_path': 'services/repo_service.py'},
            ]
            state_value = coverage['coverage_scope']['coverage_kind']
        elif topic == 'scope_complete':
            decision_path = [
                {'step': 'Resolved scope written before execution', 'function': 'storage.metadata_db.MetadataDB.save_index_scope', 'field': 'requested_scope_complete'},
                {'step': 'Pipeline flips requested scope to complete on success', 'function': 'indexing.pipeline.IndexingPipeline.run', 'field': 'requested_scope_complete'},
            ]
            source_refs = [
                {'qualified_name': 'storage.metadata_db.MetadataDB.save_index_scope', 'file_path': 'storage/metadata_db.py'},
                {'qualified_name': 'indexing.pipeline.IndexingPipeline.run', 'file_path': 'indexing/pipeline.py'},
            ]
            state_value = coverage['coverage_scope']['requested_scope_complete']
        elif topic == 'warning_code' and warning_code:
            decision_path = [
                {'step': 'Query state decides readiness level', 'function': 'services.query_service.QueryService._query_state', 'field': 'readiness_level'},
                {'step': 'Warnings derived from readiness and empty result', 'function': 'services.query_service.QueryService._annotate', 'field': warning_code},
            ]
            source_refs = [
                {'qualified_name': 'services.query_service.QueryService._query_state', 'file_path': 'services/query_service.py'},
                {'qualified_name': 'services.query_service.QueryService._annotate', 'file_path': 'services/query_service.py'},
            ]
            state_value = warning_code
        else:
            state_value = None
        return {
            'topic': topic,
            'state_value': state_value,
            'decision_path': decision_path,
            'source_refs': source_refs,
            'coverage': coverage,
        }

    def explain_code_change_scope(self, file_path: str, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        rid = repo['id']
        coverage = self.services['repo'].coverage(rid)
        resolved_scope = coverage.get('resolved_scope') or {}
        requested_files = set(resolved_scope.get('requested_files') or [])
        within_scope = not requested_files or file_path in requested_files
        record = self.services['repo'].metadata.get_file_record(rid, file_path)
        module_name = (record or {}).get('module_name')
        impacted_modules = []
        if module_name:
            deps = self.services['repo'].metadata.fetch_all('SELECT src_module, dst_module FROM module_dependencies WHERE repo_id = ? AND (src_module = ? OR dst_module = ?)', (rid, module_name, module_name))
            impacted_modules = sorted({row['src_module'] for row in deps} | {row['dst_module'] for row in deps})
        impacted_symbols = []
        if module_name:
            definition = self.services['query'].search(rid, module_name.split('.')[-1], 20)
            impacted_symbols = [item.get('qualified_name') for item in definition.get('items', []) if item.get('file_path') == file_path][:10]
        impacted_files = sorted({item.get('file_path') for item in self.services['query'].search(rid, file_path, 20).get('items', []) if item.get('file_path')})
        likely_out_of_scope = not within_scope and not coverage['coverage_scope']['full_repo_scope']
        cpp_backend = self._cpp_backend_from_coverage(coverage)
        return {
            'file_path': file_path,
            'cpp_mainline_summary': self._cpp_mainline_summary_from_coverage(coverage),
            'change_scope': 'within_current_scope' if within_scope else 'likely_out_of_scope' if likely_out_of_scope else 'unknown',
            'within_current_scope': within_scope,
            'likely_out_of_scope': likely_out_of_scope,
            'impacted_files': impacted_files[:20],
            'impacted_modules': impacted_modules[:20],
            'impacted_symbols': impacted_symbols,
            'requires_full_repo_reindex': likely_out_of_scope,
            'reason': 'file is outside the currently indexed scope' if likely_out_of_scope else 'file is covered by the current indexed scope',
            'coverage': coverage,
        }

    def suggest_feature_landing_zone(self, feature_description: str, repo_id: str | None = None) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        rid = repo['id']
        overview = self.services['query'].architecture_overview(rid, 8)
        search = self.services['query'].search(rid, feature_description, 8)
        candidate_items = search.get('items', [])[:8]
        candidate_files = []
        candidate_symbols = []
        seen_files = set()
        seen_symbols = set()
        for item in candidate_items:
            if item.get('file_path') and item['file_path'] not in seen_files:
                candidate_files.append({'file_path': item['file_path'], 'score': item.get('score'), 'why': 'semantic retrieval candidate'})
                seen_files.add(item['file_path'])
            if item.get('qualified_name') and item['qualified_name'] not in seen_symbols:
                role = classify_symbol_role(item)
                candidate_symbols.append({'qualified_name': item['qualified_name'], 'file_path': item.get('file_path'), 'role': role['role'], 'confidence': role['confidence'], 'why': role['why_matched'] or ['semantic retrieval candidate']})
                seen_symbols.add(item['qualified_name'])
        if not candidate_files:
            fallback_groups = [overview.get('services', []), overview.get('entrypoints', []), overview.get('stores', []), overview.get('routers', [])]
            for group in fallback_groups:
                for item in group:
                    if item.get('file_path') and item['file_path'] not in seen_files:
                        candidate_files.append({'file_path': item['file_path'], 'score': None, 'why': 'architecture overview fallback'})
                        seen_files.add(item['file_path'])
                        if len(candidate_files) >= 6:
                            break
                if len(candidate_files) >= 6:
                    break
        if not candidate_symbols:
            for group in [overview.get('services', []), overview.get('entrypoints', []), overview.get('stores', []), overview.get('routers', [])]:
                for item in group:
                    qn = item.get('qualified_name')
                    if qn and qn not in seen_symbols:
                        candidate_symbols.append({'qualified_name': qn, 'file_path': item.get('file_path'), 'role': item.get('role'), 'confidence': item.get('confidence'), 'why': item.get('why_matched') or ['architecture overview fallback']})
                        seen_symbols.add(qn)
                        if len(candidate_symbols) >= 6:
                            break
                if len(candidate_symbols) >= 6:
                    break
        primary = None
        if candidate_symbols:
            symbol = candidate_symbols[0]
            primary = {
                'file_path': symbol.get('file_path'),
                'qualified_name': symbol.get('qualified_name'),
                'reason': 'highest-ranked semantic or architecture candidate',
                'confidence': symbol.get('confidence'),
            }
        elif candidate_files:
            primary = {'file_path': candidate_files[0]['file_path'], 'qualified_name': None, 'reason': candidate_files[0]['why'], 'confidence': 0.45}
        risk_notes = []
        coverage = self.services['repo'].coverage(rid)
        cpp_backend = self._cpp_backend_from_coverage(coverage)
        if not coverage.get('full_repo_ready', False):
            risk_notes.append('analysis_not_full_repo')
        cpp_mainline_summary = self._cpp_mainline_summary_from_coverage(coverage)
        if cpp_backend:
            risk_notes.append(f"cpp_semantic_mainline={cpp_backend.get('semantic_mainline')}")
            risk_notes.append(f"cpp_mainline_status={cpp_backend.get('mainline_status')}")
            risk_notes.append(f"cpp_atomic_backend={cpp_backend.get('atomic_backend')}")
            risk_notes.append(f"cpp_derived_graph_status={cpp_backend.get('derived_graph_status')}")
        return {
            'feature_description': feature_description,
            'primary_recommendation': primary,
            'secondary_candidates': candidate_files[1:6],
            'candidate_files': candidate_files[:6],
            'candidate_symbols': candidate_symbols[:6],
            'entrypoints': overview.get('entrypoints', [])[:3],
            'routers': overview.get('routers', [])[:3],
            'services': overview.get('services', [])[:3],
            'stores': overview.get('stores', [])[:3],
            'expected_touch_points': {
                'entrypoints': overview.get('entrypoints', [])[:3],
                'services': overview.get('services', [])[:3],
                'stores': overview.get('stores', [])[:3],
                'routers': overview.get('routers', [])[:3],
            },
            'cpp_mainline_summary': cpp_mainline_summary,
            'backend_context': cpp_mainline_summary,
            'risk_notes': risk_notes,
            'why': 'Candidates are derived from semantic retrieval and architecture role classification.',
            'confidence': primary.get('confidence') if primary else 0.4,
        }

    def refactor_impact_summary(self, qualified_name: str | None = None, file_path: str | None = None, repo_id: str | None = None, depth: int = 2) -> dict[str, Any]:
        repo = self.ensure_repo(repo_id)
        rid = repo['id']
        definition = self.services['query'].definition(rid, qualified_name=qualified_name) if qualified_name else {'items': []}
        if not definition.get('items') and file_path:
            search = self.services['query'].search(rid, file_path, 10)
            anchors = [item for item in search['items'] if item.get('file_path') == file_path]
        else:
            anchors = definition.get('items', [])
        if not anchors:
            return {
                'target': qualified_name or file_path,
                'warnings': [{'code': 'TARGET_NOT_RESOLVED', 'message': 'target could not be resolved in the current index'}],
                'coverage': self.services['repo'].coverage(rid),
            }
        anchor = anchors[0]
        symbol_id = anchor.get('symbol_id')
        callers = self.services['query'].callers(rid, symbol_id, depth=depth, include_candidates=False, limit=20) if symbol_id else {'items': []}
        callees = self.services['query'].callees(rid, symbol_id, depth=depth, include_candidates=True, limit=20) if symbol_id else {'items': []}
        candidate_edges = [item for item in callees.get('items', []) if item.get('hop', 0) >= 1][:10]
        related_files = sorted({item.get('file_path') for item in [anchor, *callers.get('items', []), *callees.get('items', [])] if item.get('file_path')})
        role_summary = []
        role_flags = {'touches_service': False, 'touches_store': False, 'touches_backend': False, 'touches_entrypoints': False, 'touches_pipeline': False}
        for item in [anchor, *callers.get('items', []), *callees.get('items', [])]:
            role = classify_symbol_role(item)
            if role['role'] != 'symbol':
                role_summary.append({'qualified_name': item.get('qualified_name'), 'role': role['role'], 'confidence': role['confidence']})
                if role['role'] == 'service':
                    role_flags['touches_service'] = True
                if role['role'] == 'store':
                    role_flags['touches_store'] = True
                if role['role'] in {'backend', 'client'}:
                    role_flags['touches_backend'] = True
                if role['role'] in {'entry', 'router'}:
                    role_flags['touches_entrypoints'] = True
                if role['role'] == 'pipeline':
                    role_flags['touches_pipeline'] = True
        coverage = self.services['repo'].coverage(rid)
        risk_notes = []
        if len(callers.get('items', [])) >= 5:
            risk_notes.append('high fan-in: multiple callers may be affected')
        if role_flags['touches_store'] or role_flags['touches_backend']:
            risk_notes.append('touches storage/backend-facing symbols')
        coverage_limitations = []
        if coverage['readiness_level'] != 'full_ready':
            coverage_limitations.append('analysis_not_full_repo')
            risk_notes.append('analysis_not_full_repo')
        impact_level = 'low'
        if len(callers.get('items', [])) >= 10 or (role_flags['touches_entrypoints'] and (role_flags['touches_backend'] or role_flags['touches_store'])):
            impact_level = 'high'
        elif len(callers.get('items', [])) >= 5 or role_flags['touches_backend'] or role_flags['touches_store']:
            impact_level = 'medium'
        elif callers.get('items') or callees.get('items'):
            impact_level = 'medium'
        recommended_checks = []
        if callers.get('items'):
            recommended_checks.append('update_call_sites')
        if role_flags['touches_entrypoints']:
            recommended_checks.append('review_entrypoints')
        if role_flags['touches_store'] or role_flags['touches_backend']:
            recommended_checks.append('review_store_contracts')
        if candidate_edges:
            recommended_checks.append('inspect_candidate_edges')
        if coverage['readiness_level'] != 'full_ready':
            recommended_checks.append('recheck_scope_miss')
            recommended_checks.append('reindex_full_repo_before_merge')
        cpp_backend = self._cpp_backend_from_coverage(coverage)
        return {
            'target': anchor,
            'cpp_mainline_summary': self._cpp_mainline_summary_from_coverage(coverage),
            'direct_callers': callers.get('items', []),
            'direct_callees': callees.get('items', []),
            'candidate_edges': candidate_edges,
            'related_files': related_files,
            'related_roles': role_summary,
            'role_flags': role_flags,
            'risk_notes': risk_notes,
            'coverage_limitations': coverage_limitations,
            'impact_level': impact_level,
            'recommended_checks': recommended_checks,
            'coverage': coverage,
        }
