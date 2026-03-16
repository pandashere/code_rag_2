export function ForkCard({ fork }: { fork: any }) {
  return (
    <div className="card fork-card">
      <div className="fork-head">
        <div>
          <div className="value-small">{fork.fork_repo_id}</div>
          <div className="muted small">{fork.source_repo_name || fork.source_repo_id || 'Detached'}</div>
        </div>
        <span className={`badge ${fork.fork_display_status || fork.status}`}>{fork.fork_display_status || fork.status}</span>
      </div>
      <div className="stat-list compact">
        <div><span className="muted">Revision</span><strong>{fork.revision || fork.fork_commit_sha}</strong></div>
        <div><span className="muted">TTL</span><strong>{fork.ttl_remaining_seconds}s</strong></div>
        <div><span className="muted">Origin</span><strong>{fork.origin}</strong></div>
        <div><span className="muted">Latest Run</span><strong>{fork.latest_run_status || 'n/a'}</strong></div>
      </div>
    </div>
  )
}
