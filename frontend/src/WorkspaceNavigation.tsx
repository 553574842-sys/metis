import { Link, useLocation } from 'react-router-dom'
import { BrainCircuit, GraduationCap, Library, PanelsTopLeft, Settings } from 'lucide-react'

type NavItem = { path: string; label: string; icon: typeof PanelsTopLeft; match: string[] }

const groups: { label: string; items: NavItem[] }[] = [
  { label: '工作台', items: [
    { path: '/', label: '总览', icon: PanelsTopLeft, match: ['/', '/reports'] },
    { path: '/learning', label: '学习', icon: GraduationCap, match: ['/learning', '/inbox'] },
    { path: '/works', label: '资料库', icon: Library, match: ['/works', '/accounts', '/hook-lab'] },
    { path: '/knowledge', label: '知识', icon: BrainCircuit, match: ['/knowledge'] },
  ] },
  { label: '管理', items: [
    { path: '/settings', label: '设置与系统', icon: Settings, match: ['/settings', '/system'] },
  ] },
]

export function WorkspaceNavigation({ onNavigate }: { onNavigate: () => void }) {
  const { pathname } = useLocation()
  return <nav aria-label="主导航">{groups.map((group, groupIndex) => <div className="nav-group" key={group.label}>
    {groupIndex > 0 && <div className="nav-divider" aria-hidden="true" />}
    <div className="nav-label">{group.label}</div>
    {group.items.map(({ path, label, icon: Icon, match }) => {
      const active = match.includes(pathname)
      return <Link key={path} to={path} className={active ? 'active' : ''} onClick={onNavigate} aria-current={active ? 'page' : undefined} aria-label={label} title={label}>
        <Icon size={18} strokeWidth={1.6} aria-hidden="true" /><span className="nav-text">{label}</span>
      </Link>
    })}
  </div>)}</nav>
}
