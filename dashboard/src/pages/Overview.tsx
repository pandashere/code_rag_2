import { BarMetricChart } from '../components/charts/BarMetricChart'
import { LineMetricChart } from '../components/charts/LineMetricChart'
import { HealthCard } from '../components/cards/HealthCard'
import { StatCard } from '../components/cards/StatCard'
import { useDashboardData } from '../hooks/useDashboardData'

export function Overview() {
  const { data } = useDashboardData<any>('/admin/dashboard/overview', 30000)
  const { data: searches } = useDashboardData<any>('/admin/dashboard/timeseries?metric=search_qps', 30000)
  const { data: indexes } = useDashboardData<any>('/admin/dashboard/timeseries?metric=index_run_count', 30000)
  const recentRuns = data?.recent_runs || []
  const registry = data?.registry_health

  return (
    <div className="page-stack">
      <section className="hero card">
        <div>
          <div className="eyebrow">Admin Dashboard</div>
          <h1>System Overview</h1>
          <p className="muted">Observe health, indexing activity, search traffic and registry freshness from a single pane.</p>
        </div>
        <div className="hero-stats">
          <StatCard label="Repositories" value={data?.repo_count || 0} />
          <StatCard label="Symbols" value={data?.total_symbols || 0} />
          <StatCard label="Chunks" value={data?.total_chunks || 0} />
          <StatCard label="Active Forks" value={data?.active_forks || 0} />
        </div>
      </section>

      <div className="grid four">
        {Object.entries(data?.health?.components || {}).map(([label, item]: [string, any]) => (
          <HealthCard key={label} label={label} status={item.status || item.state || 'unknown'} />
        ))}
      </div>

      <div className="grid two">
        <div>
          <h2>Search QPS</h2>
          <LineMetricChart data={searches?.data_points || []} />
        </div>
        <div>
          <h2>Index Activity</h2>
          <LineMetricChart data={indexes?.data_points || []} color="#22c55e" />
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <h2>Registry Health</h2>
          <div className="stat-list">
            <div><span className="muted">Registered Packages</span><strong>{registry?.registered_packages || 0}</strong></div>
            <div><span className="muted">Stale Resolutions</span><strong>{registry?.stale_resolutions || 0}</strong></div>
            <div><span className="muted">Last Sync Failure</span><strong>{registry?.last_sync_failure_at || 'None'}</strong></div>
          </div>
        </div>
        <div>
          <h2>Recent Run Failures</h2>
          <BarMetricChart
            data={recentRuns.map((item: any) => ({ name: item.repo_id.slice(0, 8), value: item.files_failed || 0 }))}
            xKey="name"
            dataKey="value"
            color="#ef4444"
          />
        </div>
      </div>

      <section className="card">
        <div className="section-header">
          <h2>Recent Index Runs</h2>
        </div>
        <div className="table wide">
          <div className="row row-head">
            <div>Repo</div>
            <div>Mode</div>
            <div>Status</div>
            <div>Processed</div>
            <div>Failed</div>
          </div>
          {recentRuns.map((run: any) => (
            <div className="row" key={run.id || run.run_id}>
              <div>{run.repo_id}</div>
              <div>{run.mode}</div>
              <div><span className={`badge ${run.status}`}>{run.status}</span></div>
              <div>{run.stats_json?.files_processed ?? run.files_processed ?? 0}</div>
              <div>{run.stats_json?.files_failed ?? run.files_failed ?? 0}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
