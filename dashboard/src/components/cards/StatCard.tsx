export function StatCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="card stat-card">
      <div className="muted small uppercase">{label}</div>
      <div className="value">{value}</div>
    </div>
  )
}
