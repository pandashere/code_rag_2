import { PropsWithChildren } from 'react'
import { Link, useLocation } from 'react-router-dom'

const items = [
  ['/', 'Overview'],
  ['/repositories', 'Repositories'],
  ['/forks', 'Forks'],
  ['/storage', 'Storage'],
]

export function Shell({ children }: PropsWithChildren) {
  const location = useLocation()
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">Code RAG</div>
        <p className="muted small sidebar-copy">Operational visibility for graph indexing, retrieval and fork workflows.</p>
        <nav>
          {items.map(([href, label]) => (
            <Link key={href} className={location.pathname === href ? 'active' : ''} to={href}>
              {label}
            </Link>
          ))}
        </nav>
      </aside>
      <main className="content">{children}</main>
    </div>
  )
}
