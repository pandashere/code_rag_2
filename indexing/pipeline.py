from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from config import AppConfig
from embedding.embedder import Embedder
from extractors.python.extractor import PythonExtractor, build_repo_context
from indexing.change_detector import ChangeDetector
from indexing.invalidation import Invalidator
from indexing.language_router import LanguageRouter
from indexing.registry_sync import RegistrySync
from storage.graph_store import LocalGraphStore
from storage.metadata_db import MetadataDB
from storage.registry_store import RegistryStore
from storage.vector_store import LocalVectorStore


def _annotate_cpp_graph_origin(result) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    nodes = [dict(node) for node in (result.graph_nodes or [])]
    edges = [dict(edge) for edge in (result.graph_edges or [])]
    if getattr(result, 'language', None) != 'cpp':
        return nodes, edges
    raw = result.raw or {}
    extractor_kind = str(raw.get('extractor_kind') or 'cpp_unknown')
    graph_derivation = str(raw.get('graph_derivation') or ('clangd_derived' if extractor_kind.startswith('cpp_clangd_derived') else 'legacy_graph'))
    for node in nodes:
        metadata = dict(node.get('metadata') or {})
        metadata.setdefault('graph_origin', extractor_kind)
        metadata.setdefault('graph_derivation', graph_derivation)
        node['metadata'] = metadata
    for edge in edges:
        props = dict(edge.get('properties') or {})
        props.setdefault('origin', extractor_kind)
        props.setdefault('graph_derivation', graph_derivation)
        edge['properties'] = props
    return nodes, edges


class IndexingPipeline:
    def __init__(
        self,
        metadata: MetadataDB,
        graph_store: LocalGraphStore,
        vector_store: LocalVectorStore,
        registry_store: RegistryStore,
        embedder: Embedder,
        config: AppConfig,
    ) -> None:
        self.metadata = metadata
        self.graph_store = graph_store
        self.vector_store = vector_store
        self.registry_store = registry_store
        self.embedder = embedder
        self.config = config
        self.detector = ChangeDetector(config)
        self.invalidator = Invalidator(metadata, config)
        self.registry_sync = RegistrySync(registry_store)

    def run(
        self,
        repo: dict[str, Any],
        mode: str = "incremental",
        requested_files: list[str] | None = None,
        run_id: str | None = None,
        base_revision: str | None = None,
        scope_request: dict[str, Any] | None = None,
        resolved_scope: dict[str, Any] | None = None,
        forced_changed_files: list[str] | None = None,
    ) -> dict[str, Any]:
        run_id = run_id or f"run_{uuid.uuid4().hex}"
        existing_run = self.metadata.get_index_run(repo["id"], run_id)
        previous_success = self.metadata.latest_succeeded_run(repo["id"])
        previous_full_success = self.metadata.latest_full_succeeded_run(repo["id"])
        previous_files = {row["file_path"]: row for row in self.metadata.get_file_records(repo["id"])}
        current_head = base_revision or self.detector.head_revision(repo["root_path"])
        run = existing_run or self.metadata.create_index_run(
            {
                "id": run_id,
                "repo_id": repo["id"],
                "mode": mode,
                "base_revision": current_head,
                "status": "queued",
                "stats_json": {"files_processed": 0, "files_failed": 0, "files_skipped": 0},
            }
        )
        explicit_scope = requested_files is not None
        scope_payload = resolved_scope or {
            "scope_request": scope_request or {},
            "requested_files": requested_files,
            "included_file_count": len(requested_files or []),
            "candidate_file_count": len(requested_files or []),
            "language_breakdown": {},
            "excluded_summary": [],
            "expansion_plan": {"enabled": True, "added_files": 0, "reasons": []},
            "requested_scope_complete": not explicit_scope,
            "full_repo_scope": not explicit_scope,
            "coverage_kind": "full_repo_complete" if not explicit_scope else "partial_in_progress",
            "explicit_scope": explicit_scope,
            "files_preview": sorted((requested_files or []))[:50],
            "effective_include_globs": ["**/*"] if not explicit_scope else [],
            "effective_exclude_globs": self.config.indexing.default_exclude_globs,
            "profile": "full_repo",
            "scope_complete": not explicit_scope,
        }
        self.metadata.save_index_scope(
            repo["id"],
            run_id,
            scope_request or scope_payload.get("scope_request", {}),
            scope_payload,
            scope_payload.get("expansion_plan", {}),
            requested_scope_complete=bool(scope_payload.get("requested_scope_complete", not explicit_scope)),
            full_repo_scope=bool(scope_payload.get("full_repo_scope", not explicit_scope)),
            coverage_kind=scope_payload.get("coverage_kind", "full_repo_complete" if not explicit_scope else "partial_in_progress"),
        )
        self.metadata.update_index_run(repo["id"], run_id, status="running", started_at=self.metadata.now())
        self.metadata.update_index_progress(
            repo["id"],
            run_id,
            state="running",
            stage="scope_resolution",
            stage_message="resolving effective scope",
            total_files=scope_payload.get("included_file_count", 0),
            processed_files=0,
            failed_files=0,
            skipped_files=0,
            current_file=None,
            last_completed_file=None,
            partial_ready=False,
        )
        self.metadata.update_index_progress(repo["id"], run_id, state="running", stage="file_discovery", stage_message="discovering candidate files", total_files=scope_payload.get("included_file_count", 0))
        detection = self.detector.detect_changes(
            repo["root_path"],
            previous_success["base_revision"] if previous_success else None,
            previous_files,
            requested_files=requested_files,
        )
        if forced_changed_files:
            detection['changed_files'] = sorted(set(detection['changed_files']) | set(forced_changed_files))
        all_files = detection["all_files"]
        router = LanguageRouter(repo_id=repo["id"], repo_root=repo["root_path"], package_roots=self._package_roots(repo), config=self.config)
        self.metadata.update_index_progress(repo["id"], run_id, state="running", stage="preextract", stage_message="pre-parsing python files", total_files=scope_payload.get("included_file_count", 0))
        python_preextracts: list[dict[str, Any]] = []
        for path in all_files:
            if not path.endswith((".py", ".pyi")):
                continue
            extractor = router.route(path)
            if isinstance(extractor, PythonExtractor):
                python_preextracts.append(extractor.preextract(path, (Path(repo["root_path"]) / path).read_bytes()))
        self.metadata.update_index_progress(repo["id"], run_id, state="running", stage="repo_context_build", stage_message="building cross-file symbol context", total_files=scope_payload.get("included_file_count", 0))
        repo_context = build_repo_context(python_preextracts, self.registry_store.lookup)
        changed_python = [item for item in python_preextracts if item["file_path"] in detection["changed_files"]]
        seed_modules = [item.get("module_name") for item in changed_python if item.get("module_name")]
        for changed_file in [*detection['changed_files'], *detection['deleted_files']]:
            previous = previous_files.get(changed_file)
            if previous and previous.get('module_name') and previous['module_name'] not in seed_modules:
                seed_modules.append(previous['module_name'])
            elif not previous:
                path_obj = Path(changed_file)
                module_name = changed_file[:-len(path_obj.suffix)] if path_obj.suffix else changed_file
                module_name = module_name.replace('/', '.')
                if module_name not in seed_modules:
                    seed_modules.append(module_name)
        seed_symbol_ids = []
        for item in changed_python:
            if item.get("parse_status") == "ok":
                seed_symbol_ids.extend(symbol.symbol_id for symbol in item["definitions"]["symbols"] if symbol.kind in {"function", "method", "class"})
        if requested_files is not None:
            affected_files = set(all_files)
        elif mode == "full" or previous_success is None:
            affected_files = set(all_files)
        elif self._header_sensitive_full_rebuild(repo, [*detection["changed_files"], *detection["deleted_files"]]):
            affected_files = set(all_files)
        else:
            expanded = {"full_rebuild": False, "affected_files": []}
            if scope_payload.get("scope_request", {}).get("allow_dependency_expansion", True):
                expanded = self.invalidator.expand(
                    repo_id=repo["id"],
                    seed_modules=seed_modules,
                    seed_symbol_ids=seed_symbol_ids,
                    total_file_count=max(len(all_files), 1),
                )
            affected_files = set(all_files) if expanded["full_rebuild"] else set(detection["changed_files"]) | set(detection["deleted_files"]) | set(expanded["affected_files"])
        files_processed = 0
        files_failed = 0
        files_skipped = 0
        partial = False
        process_files = sorted(path for path in affected_files if path not in detection["deleted_files"])
        total_files = len(detection["deleted_files"]) + len(process_files)
        self.metadata.update_index_progress(
            repo["id"],
            run_id,
            state="running",
            stage="file_processing",
            stage_message="writing graph vector metadata",
            total_files=total_files,
            processed_files=0,
            failed_files=0,
            skipped_files=0,
            current_file=None,
            last_completed_file=None,
            partial_ready=False,
        )
        cancelled = False
        for file_path in detection["deleted_files"]:
            if self._cancel_requested(repo["id"], run_id):
                cancelled = True
                break
            self.graph_store.remove_file_graph(repo["id"], file_path)
            self.vector_store.delete_file_points(repo["id"], file_path)
            self.metadata.mark_file_deleted(repo["id"], run_id, file_path)
            files_skipped += 1
            self._refresh_progress(repo["id"], run_id, total_files, files_processed, files_failed, files_skipped, file_path)
        pre_map = {item["file_path"]: item for item in python_preextracts}
        if cancelled:
            process_files = []
        for file_path in process_files:
            if self._cancel_requested(repo["id"], run_id):
                cancelled = True
                break
            result = None
            graph_written = 0
            vector_written = 0
            metadata_committed = 0
            self.metadata.update_index_progress(
                repo["id"],
                run_id,
                state="running",
                stage="file_processing",
                stage_message="writing graph vector metadata",
                total_files=total_files,
                processed_files=files_processed,
                failed_files=files_failed,
                skipped_files=files_skipped,
                current_file=file_path,
                last_completed_file=self.metadata.get_index_progress(repo["id"], run_id).get("last_completed_file") if self.metadata.get_index_progress(repo["id"], run_id) else None,
                partial_ready=files_processed > 0,
            )
            try:
                content = (Path(repo["root_path"]) / file_path).read_bytes()
                extractor = router.route(file_path)
                if isinstance(extractor, PythonExtractor):
                    result = extractor.extract_from_preextract(pre_map[file_path], repo_context)
                else:
                    result = extractor.extract(file_path, content)
                if result.parse_status != "ok":
                    partial = True
                    files_failed += 1
                    self._record_parse_failure(repo["id"], run_id, result, previous_files.get(file_path))
                    self._refresh_progress(repo["id"], run_id, total_files, files_processed, files_failed, files_skipped, file_path)
                    continue
                graph_nodes, graph_edges = _annotate_cpp_graph_origin(result)
                self.graph_store.replace_file_graph(
                    repo["id"],
                    file_path,
                    {"nodes": graph_nodes, "edges": graph_edges},
                )
                graph_written = 1
                dense_vectors = self.embedder.embed_many_safe([chunk.semantic_text for chunk in result.chunks])
                if dense_vectors is None:
                    dense_vectors = [self.embedder.zero_vector() for _ in result.chunks]
                self.vector_store.delete_file_points(repo["id"], file_path)
                self.vector_store.upsert_points(
                    repo["id"],
                    [
                        {
                            "id": chunk.chunk_id,
                            "vector": dense_vectors[index],
                            "lexical_tokens": chunk.lexical_text.split(),
                            "payload": {
                                "repo_id": chunk.repo_id,
                                "file_path": chunk.file_path,
                                "language": chunk.language,
                                "chunk_type": chunk.chunk_type,
                                "symbol_id": chunk.symbol_id,
                                "qualified_name": chunk.qualified_name,
                                "line_start": chunk.line_start,
                                "line_end": chunk.line_end,
                                "content": chunk.content,
                                "version_hash": chunk.version_hash,
                                "extractor_kind": chunk.extractor_kind,
                                "chunk_mode": chunk.chunk_mode,
                                "parent_symbol_id": chunk.parent_symbol_id,
                                "embedding_provider": self.embedder.provider,
                                "embedding_model": self.embedder.model,
                            },
                        }
                        for index, chunk in enumerate(result.chunks)
                    ],
                )
                vector_written = 1
                self.metadata.replace_file_state(
                    repo["id"],
                    run_id,
                    {
                        "file_path": result.file_path,
                        "language": result.language,
                        "module_name": result.module_name,
                        "content_hash": result.content_hash,
                        "size_bytes": result.size_bytes,
                        "mtime_ns": int((Path(repo["root_path"]) / file_path).stat().st_mtime_ns),
                        "parse_status": result.parse_status,
                        "parse_error": result.parse_error,
                        "active_version": result.active_version,
                    },
                    result.module_dependencies,
                    result.symbol_dependencies,
                    result.summaries,
                    result.cross_repo_resolutions,
                )
                metadata_committed = 1
                tu_observation = result.raw.get('tu_observation') if isinstance(result.raw, dict) else None
                if isinstance(tu_observation, dict):
                    self.metadata.save_tu_observation(
                        repo['id'],
                        run_id,
                        result.file_path,
                        result.language,
                        str(result.raw.get('extractor_kind') or 'unknown'),
                        tu_observation,
                        compile_db_path=result.raw.get('compile_db_path'),
                        compile_command_hash=result.raw.get('compile_command_hash'),
                    )
                files_processed += 1
                self._refresh_progress(repo["id"], run_id, total_files, files_processed, files_failed, files_skipped, file_path)
            except Exception as exc:
                partial = True
                files_failed += 1
                self._record_storage_failure(
                    repo["id"],
                    run_id,
                    file_path,
                    previous_files.get(file_path),
                    exc,
                    result=result,
                    graph_written=graph_written,
                    vector_written=vector_written,
                    metadata_committed=metadata_committed,
                )
                self._refresh_progress(repo["id"], run_id, total_files, files_processed, files_failed, files_skipped, file_path)
                continue
        if not cancelled and not repo.get("is_ephemeral"):
            self.metadata.update_index_progress(repo["id"], run_id, state="running", stage="registry_publish", stage_message="publishing registry metadata")
            module_names = [item["module_name"] for item in python_preextracts if item.get("module_name")]
            self.registry_sync.publish(repo["id"], run_id, module_names)
        status = "partial" if partial else "succeeded"
        if cancelled:
            status = "partial" if files_processed > 0 else "cancelled"
        if status in {"succeeded", "partial"}:
            self.metadata.update_index_progress(repo["id"], run_id, state="running", stage="stats_finalize", stage_message="finalizing repo stats")
            self._update_stats(repo["id"], run_id)
        requested_scope_complete = status == "succeeded"
        full_repo_scope = bool(scope_payload.get("full_repo_scope", not explicit_scope))
        coverage_kind = "partial_in_progress"
        if status == "succeeded":
            coverage_kind = "full_repo_complete" if full_repo_scope else "scoped_complete"
        self.metadata.save_index_scope(
            repo["id"],
            run_id,
            scope_request or scope_payload.get("scope_request", {}),
            {**scope_payload, "requested_scope_complete": requested_scope_complete, "full_repo_scope": full_repo_scope, "coverage_kind": coverage_kind, "scope_complete": requested_scope_complete},
            scope_payload.get("expansion_plan", {}),
            requested_scope_complete=requested_scope_complete,
            full_repo_scope=full_repo_scope,
            coverage_kind=coverage_kind,
        )
        self.metadata.update_index_run(
            repo["id"],
            run_id,
            status=status,
            finished_at=self.metadata.now(),
            base_revision=detection["base_revision"] or current_head,
            stats_json={"files_processed": files_processed, "files_failed": files_failed, "files_skipped": files_skipped},
        )
        self.metadata.update_index_progress(
            repo["id"],
            run_id,
            state=status,
            stage="completed",
            stage_message="completed",
            total_files=total_files,
            processed_files=files_processed,
            failed_files=files_failed,
            skipped_files=files_skipped,
            current_file=None,
            last_completed_file=self.metadata.get_index_progress(repo["id"], run_id).get("last_completed_file") if self.metadata.get_index_progress(repo["id"], run_id) else None,
            partial_ready=files_processed > 0 or status == "succeeded",
        )
        return self.metadata.get_index_run(repo["id"], run_id) or run

    def _cpp_support(self, repo: dict[str, Any]) -> dict[str, Any]:
        return ((repo.get('config_json') or {}).get('_system') or {}).get('language_support', {}).get('cpp', {})

    def _header_sensitive_full_rebuild(self, repo: dict[str, Any], changed_paths: list[str]) -> bool:
        cpp = self._cpp_support(repo)
        if not cpp.get('detected'):
            return False
        header_exts = {item.lower() for item in self.config.cpp.header_extensions}
        has_header_change = any(Path(path).suffix.lower() in header_exts for path in changed_paths)
        if not has_header_change:
            return False
        return cpp.get('compile_db_status') != 'found'

    def _refresh_progress(
        self,
        repo_id: str,
        run_id: str,
        total_files: int,
        files_processed: int,
        files_failed: int,
        files_skipped: int,
        last_completed_file: str | None,
    ) -> None:
        self.metadata.update_index_run(
            repo_id,
            run_id,
            stats_json={
                "files_processed": files_processed,
                "files_failed": files_failed,
                "files_skipped": files_skipped,
            },
        )
        self.metadata.update_index_progress(
            repo_id,
            run_id,
            state="running",
            stage="file_processing",
            stage_message="writing graph vector metadata",
            total_files=total_files,
            processed_files=files_processed,
            failed_files=files_failed,
            skipped_files=files_skipped,
            current_file=None,
            last_completed_file=last_completed_file,
            partial_ready=files_processed > 0,
        )

    def _cancel_requested(self, repo_id: str, run_id: str) -> bool:
        run = self.metadata.get_index_run(repo_id, run_id)
        return bool(run and run.get("status") == "cancelling")

    def _record_storage_failure(
        self,
        repo_id: str,
        run_id: str,
        file_path: str,
        previous_file: dict[str, Any] | None,
        exc: Exception,
        result=None,
        graph_written: int = 0,
        vector_written: int = 0,
        metadata_committed: int = 0,
    ) -> None:
        active_version = previous_file["active_version"] if previous_file else ""
        language = getattr(result, "language", previous_file.get("language") if previous_file else "unknown")
        module_name = getattr(result, "module_name", previous_file.get("module_name") if previous_file else None)
        content_hash = getattr(result, "content_hash", previous_file.get("content_hash") if previous_file else "")
        size_bytes = getattr(result, "size_bytes", previous_file.get("size_bytes") if previous_file else 0)
        produced_version = getattr(result, "active_version", active_version)
        with self.metadata.transaction() as conn:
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
                    parse_status = excluded.parse_status,
                    parse_error = excluded.parse_error,
                    active_version = CASE WHEN files.active_version != '' THEN files.active_version ELSE excluded.active_version END,
                    last_index_run_id = excluded.last_index_run_id
                """,
                (
                    repo_id,
                    file_path,
                    language,
                    module_name,
                    content_hash,
                    size_bytes,
                    None,
                    'skipped',
                    f'storage_error: {exc}',
                    active_version,
                    run_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO file_index_states (run_id, repo_id, file_path, produced_version, graph_written, vector_written, metadata_committed)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, repo_id, file_path) DO UPDATE SET
                    produced_version = excluded.produced_version,
                    graph_written = excluded.graph_written,
                    vector_written = excluded.vector_written,
                    metadata_committed = excluded.metadata_committed
                """,
                (run_id, repo_id, file_path, produced_version, graph_written, vector_written, metadata_committed),
            )

    def _record_parse_failure(self, repo_id: str, run_id: str, result, previous_file: dict[str, Any] | None) -> None:
        active_version = previous_file["active_version"] if previous_file else ""
        with self.metadata.transaction() as conn:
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
                    active_version = CASE WHEN files.active_version != '' THEN files.active_version ELSE excluded.active_version END,
                    last_index_run_id = excluded.last_index_run_id
                """,
                (
                    repo_id,
                    result.file_path,
                    result.language,
                    result.module_name,
                    result.content_hash,
                    result.size_bytes,
                    None,
                    result.parse_status,
                    result.parse_error,
                    active_version,
                    run_id,
                ),
            )

    def _package_roots(self, repo: dict[str, Any]) -> list[str]:
        config_json = repo.get("config_json") or {}
        python_paths = config_json.get("python_paths") if isinstance(config_json, dict) else None
        if python_paths:
            return list(python_paths)
        candidates = []
        if (Path(repo["root_path"]) / "src").exists():
            candidates.append("src")
        if (Path(repo["root_path"]) / "lib").exists():
            candidates.append("lib")
        return candidates

    def _update_stats(self, repo_id: str, run_id: str) -> None:
        graph_counts = self.graph_store.repo_counts(repo_id)
        vector_counts = self.vector_store.repo_counts(repo_id)
        file_count = self.metadata.fetch_one("SELECT COUNT(*) AS c FROM files WHERE repo_id = ? AND parse_status != 'deleted'", (repo_id,)) or {"c": 0}
        summaries = self.metadata.fetch_all("SELECT symbol_id FROM function_summaries WHERE repo_id = ?", (repo_id,))
        symbols = self.graph_store._symbol_nodes(repo_id)
        by_kind: dict[str, int] = {}
        for symbol in symbols:
            by_kind[symbol["kind"]] = by_kind.get(symbol["kind"], 0) + 1
        metadata_row_count = 0
        for table, field in [
            ("files", "repo_id"),
            ("module_dependencies", "repo_id"),
            ("symbol_dependencies", "repo_id"),
            ("function_summaries", "repo_id"),
            ("repo_packages", "repo_id"),
            ("cross_repo_resolutions", "consumer_repo_id"),
        ]:
            row = self.metadata.fetch_one(f"SELECT COUNT(*) AS c FROM {table} WHERE {field} = ?", (repo_id,)) or {"c": 0}
            metadata_row_count += row["c"]
        self.metadata.update_repo_stats(
            repo_id,
            {
                "symbol_count": len(symbols),
                "chunk_count": vector_counts["point_count"],
                "file_count": file_count["c"],
                "neo4j_node_count": graph_counts["node_count"],
                "neo4j_rel_count": graph_counts["rel_count"],
                "qdrant_point_count": vector_counts["point_count"],
                "metadata_row_count": metadata_row_count,
                "symbol_stats_by_kind": by_kind,
                "neo4j_estimated_size_mb": None,
                "qdrant_estimated_size_mb": None,
                "metadata_estimated_size_mb": round(metadata_row_count * 0.001, 3),
                "is_size_estimated": 1,
            },
            last_success_run_id=run_id,
        )
