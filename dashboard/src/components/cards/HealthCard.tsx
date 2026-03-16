export function HealthCard({ label, status }: { label: string; status: string }) {
  return (
    <div className="card health-card">
      <div className="muted small uppercase">{label}</div>
      <div className={`badge ${status}`}>{status}</div>
    </div>
  )
}
