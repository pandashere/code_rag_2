import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useDashboardData } from '../hooks/useDashboardData'

export function Repositories() {
  const { data } = useDashboardData<any>('/admin/dashboard/repos', 60000)
  const [search, setSearch] = useState('')
  const repos = useMemo(() => {
    const items = data?.repos || []
    if (!search.trim()) return items
    const needle = search.toLowerCase()
    return items.filter((item: any) => item.repo.name.toLowerCase().includes(needle) || item.repo.id.toLowerCase().includes(needle))
  }, [data, search])

  return (
    <div className="page-stack">
      <section className="hero card compact">
        <div>
          <div className="eyebrow">Repositories</div>
          <h1>Registered Repositories</h1>
          <p className="muted">Search, inspect storage footprint and drill into recent indexing history.</p>
        </div>
        <input className="search-input" placeholder="Search repo name or id" value={search} onChange={(event) => setSearch(event.target.value)} />
      </section>

      <section className="card">
        <div className="table wide">
          <div className="row row-head repo-grid">
            <div>Repository</div>
            <div>Symbols</div>
            <div>Chunks</div>
            <div>Latest Run</div>
            <div>Status</div>
          </div>
          {repos.map((item: any) => (
            <Link className="row repo-grid interactive-row" key={item.repo.id} to={`/repositories/${item.repo.id}`}>
              <div>
                <div className="value-small">{item.repo.name}</div>
                <div className="muted small">{item.repo.id}</div>
              </div>
              <div>{item.stats?.symbol_count || 0}</div>
              <div>{item.stats?.chunk_count || 0}</div>
              <div>
                <span className="muted small">{item.latest_run?.mode || 'n/a'}</span>
                <div>{item.latest_run?.status || 'never'}</div>
              </div>
              <div><span className={`badge ${item.lifecycle_status}`}>{item.lifecycle_status}</span></div>
            </Link>
          ))}
        </div>
      </section>
    </div>
  )
}
