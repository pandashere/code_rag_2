import { useParams } from 'react-router-dom'
import { BarMetricChart } from '../components/charts/BarMetricChart'
import { DonutMetricChart } from '../components/charts/DonutMetricChart'
import { StatCard } from '../components/cards/StatCard'
import { useDashboardData } from '../hooks/useDashboardData'

export function RepoDetail() {
  const { id } = useParams()
  const { data } = useDashboardData<any>(`/admin/dashboard/repos/${id}/stats`, 60000)
  const storage = data?.storage || {}
  const symbolData = Object.entries(data?.symbol_stats?.by_kind || {}).map(([name, value]) => ({ name, value }))
  const storageData = [
    { name: 'Graph Nodes', value: storage.neo4j_node_count || 0 },
    { name: 'Graph Rels', value: storage.neo4j_rel_count || 0 },
    { name: 'Vectors', value: storage.qdrant_point_count || 0 },
    { name: 'Metadata Rows', value: storage.metadata_row_count || 0 },
  ]

  return (
    <div className="page-stack">
      <section className="hero card compact">
        <div>
          <div className="eyebrow">Repository Detail</div>
          <h1>{data?.repo?.name || id}</h1>
          <p className="muted">Inspect symbol distribution, storage composition and recent indexing runs.</p>
        </div>
      </section>

      <div className="grid four">
        <StatCard label="Files" value={storage.file_count || 0} />
        <StatCard label="Symbols" value={storage.symbol_count || 0} />
        <StatCard label="Chunks" value={storage.chunk_count || 0} />
        <StatCard label="Active Forks" value={(data?.active_forks || []).length} />
      </div>

      <div className="grid two">
        <div>
          <h2>Storage Distribution</h2>
          <DonutMetricChart data={storageData} />
        </div>
        <div>
          <h2>Symbols by Kind</h2>
          <BarMetricChart data={symbolData} xKey="name" dataKey="value" color="#8b5cf6" />
        </div>
      </div>

      <section className="card">
        <h2>Recent Index Runs</h2>
        <div className="table wide">
          <div className="row row-head detail-grid">
            <div>Run</div>
            <div>Mode</div>
            <div>Status</div>
            <div>Processed</div>
            <div>Failed</div>
          </div>
          {(data?.recent_index_runs || []).map((run: any) => (
            <div className="row detail-grid" key={run.id || run.run_id}>
              <div className="muted small">{run.id || run.run_id}</div>
              <div>{run.mode}</div>
              <div><span className={`badge ${run.status}`}>{run.status}</span></div>
              <div>{run.stats_json?.files_processed ?? run.files_processed ?? 0}</div>
              <div>{run.stats_json?.files_failed ?? run.files_failed ?? 0}</div>
            </div>
          ))}
        </div>
      </section>

      <section className="card">
        <h2>Active Forks</h2>
        {(data?.active_forks || []).length === 0 ? <p className="muted">No active forks.</p> : (
          <div className="table wide">
            {(data?.active_forks || []).map((fork: any) => (
              <div className="row detail-grid" key={fork.fork_repo_id}>
                <div>{fork.fork_repo_id}</div>
                <div>{fork.revision}</div>
                <div><span className={`badge ${fork.fork_display_status}`}>{fork.fork_display_status}</span></div>
                <div>{fork.ttl_remaining_seconds}s</div>
                <div>{fork.origin}</div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
