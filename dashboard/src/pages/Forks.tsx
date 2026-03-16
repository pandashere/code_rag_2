import { ForkCard } from '../components/cards/ForkCard'
import { useDashboardData } from '../hooks/useDashboardData'
import { useNow } from '../hooks/useNow'

export function Forks() {
  const { data } = useDashboardData<any>('/admin/dashboard/forks', 30000)
  const now = useNow(1000)

  return (
    <div className="page-stack">
      <section className="hero card compact">
        <div>
          <div className="eyebrow">Debug Forks</div>
          <h1>Active Forks</h1>
          <p className="muted">Track fork bootstrap state, source linkage and TTL countdown.</p>
        </div>
      </section>
      <div className="grid three">
        {(data?.forks || []).map((fork: any) => {
          const expiresAt = new Date(fork.expires_at).getTime()
          const ttlRemainingSeconds = Math.max(Math.floor((expiresAt - now) / 1000), 0)
          return <ForkCard key={fork.fork_repo_id} fork={{ ...fork, ttl_remaining_seconds: ttlRemainingSeconds }} />
        })}
      </div>
    </div>
  )
}
