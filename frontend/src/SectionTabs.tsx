import { Link } from 'react-router-dom'

export type SectionTab = { to: string; label: string; active: boolean }

export function SectionTabs({ label, items }: { label: string; items: SectionTab[] }) {
  return <nav className="section-tabs" aria-label={label}>
    {items.map(item => <Link key={item.to} to={item.to} className={item.active ? 'selected' : ''} aria-current={item.active ? 'page' : undefined}>
      {item.label}
    </Link>)}
  </nav>
}
