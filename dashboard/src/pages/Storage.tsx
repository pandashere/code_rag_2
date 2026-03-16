import { BarMetricChart } from '../components/charts/BarMetricChart'
import { LineMetricChart } from '../components/charts/LineMetricChart'
import { StatCard } from '../components/cards/StatCard'
import { useDashboardData } from '../hooks/useDashboardData'

export function Storage() {
  const { data } = useDashboardData<any>('/admin/dashboard/storage', 60000)
  const { data: chunkSeries } = useDashboardData<any>('/admin/dashboard/timeseries?metric=chunk_count', 30000)
  const perRepo = (data?.per_repo || []).map((item: any) => ({ name: item.repo_name, value: item.chunk_count || 0 }))

  return (
    <div className="page-stack">
      <section className="hero card compact">
        <div>
          <div className="eyebrow">Storage Analytics</div>
          <h1>Storage Breakdown</h1>
          <p className="muted">Compare graph, vector and metadata usage across repositories.</p>
        </div>
      </section>

      <div className="grid four">
        <StatCard label="Graph Nodes" value={data?.neo4j?.node_count || 0} />
        <StatCard label="Graph Rels" value={data?.neo4j?.relationship_count || 0} />
        <StatCard label="Vectors" value={data?.qdrant?.vector_count || 0} />
        <StatCard label="Metadata MB" value={data?.metadata?.db_size_mb || 0} />
      </div>

      <div className="grid two">
        <div>
          <h2>Chunks per Repository</h2>
          <BarMetricChart data={perRepo} xKey="name" dataKey="value" />
        </div>
        <div>
          <h2>Chunk Trend</h2>
          <LineMetricChart data={chunkSeries?.data_points || []} color="#14b8a6" />
        </div>
      </div>

      <section className="card">
        <h2>Per Repository Breakdown</h2>
        <div className="table wide">
          <div className="row row-head storage-grid">
            <div>Repository</div>
            <div>Symbols</div>
            <div>Chunks</div>
            <div>Nodes</div>
            <div>Relationships</div>
            <div>Vectors</div>
          </div>
          {(data?.per_repo || []).map((item: any) => (
            <div className="row storage-grid" key={item.repo_id}>
              <div>{item.repo_name}</div>
              <div>{item.symbol_count}</div>
              <div>{item.chunk_count}</div>
              <div>{item.neo4j_node_count}</div>
              <div>{item.neo4j_rel_count}</div>
              <div>{item.qdrant_point_count}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
