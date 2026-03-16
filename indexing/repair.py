from __future__ import annotations

from typing import Any

from storage.metadata_db import MetadataDB


class RepairWorker:
    def __init__(self, metadata: MetadataDB) -> None:
        self.metadata = metadata

    def pending_partials(self) -> list[dict]:
        return self.metadata.fetch_all("SELECT * FROM index_runs WHERE status = 'partial' ORDER BY created_at ASC")

    def collect_repair_targets(self, repo_id: str, run_id: str) -> list[str]:
        incomplete_rows = self.metadata.fetch_all(
            """
            SELECT file_path
            FROM file_index_states
            WHERE repo_id = ? AND run_id = ? AND (
                graph_written = 0 OR vector_written = 0 OR metadata_committed = 0
            )
            ORDER BY file_path ASC
            """,
            (repo_id, run_id),
        )
        failed_rows = self.metadata.fetch_all(
            """
            SELECT file_path
            FROM files
            WHERE repo_id = ? AND last_index_run_id = ? AND parse_status IN ('syntax_error', 'encoding_error', 'skipped')
            ORDER BY file_path ASC
            """,
            (repo_id, run_id),
        )
        targets = {row['file_path'] for row in incomplete_rows}
        targets.update(row['file_path'] for row in failed_rows)
        return sorted(targets)

    def repair_run(self, repo: dict[str, Any], run_id: str, pipeline) -> dict[str, Any]:
        original = self.metadata.get_index_run(repo['id'], run_id)
        if not original:
            raise ValueError(f"run '{run_id}' not found")
        if original['status'] != 'partial':
            return {
                'original_run': original,
                'repair_run': None,
                'requested_files': [],
                'repaired': False,
            }
        requested_files = self.collect_repair_targets(repo['id'], run_id)
        repair_run = pipeline.run(repo, mode='incremental', requested_files=requested_files or None)
        repaired = repair_run['status'] == 'succeeded'
        if repaired:
            self.metadata.update_index_run(
                repo['id'],
                run_id,
                status='succeeded',
                finished_at=self.metadata.now(),
                error_code=None,
                error_message=None,
                stats_json={
                    **(original.get('stats_json') or {}),
                    'repaired_by_run_id': repair_run['id'],
                    'repair_requested_files': requested_files,
                },
            )
        return {
            'original_run': self.metadata.get_index_run(repo['id'], run_id),
            'repair_run': repair_run,
            'requested_files': requested_files,
            'repaired': repaired,
        }
