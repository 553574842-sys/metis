import { Link } from 'react-router-dom'
import { ArrowUpRight, ChevronRight, Image as ImageIcon } from 'lucide-react'
import { dateTime, type Evidence } from './api'
import { EvidenceCard } from './components'
import { usePageQuery } from './navigation'
import { ReflectionPanel } from './ReflectionPanel'
import { Avatar, PlatformIcon } from './visual'

export function KnowledgeBrowser({ items }: { items: Evidence[] }) {
  const [params, update] = usePageQuery()
  const selected = params.get('item') || ''
  const item = items.find(entry => entry.knowledge_item_id === selected) ?? items[0]
  if (!item) return null
  return <div className="knowledge-browser visual-knowledge-browser">
    <section className="knowledge-index visual-knowledge-index" aria-label="知识列表">
      {items.map(entry => <button className={`knowledge-list-item${entry.knowledge_item_id === item.knowledge_item_id ? ' selected' : ''}`} key={entry.knowledge_item_id}
        aria-pressed={entry.knowledge_item_id === item.knowledge_item_id} onClick={() => update({ item: entry.knowledge_item_id })}>
        <span className="knowledge-list-meta">
          <span className="knowledge-list-avatar" aria-hidden="true"><Avatar name={entry.creator} size={24} /></span>
          <span className="knowledge-list-platform" aria-hidden="true"><PlatformIcon platform={entry.platform} size={16} /></span>
          <span className="knowledge-list-creator">{entry.creator}</span>
          {entry.image_asset_id && <span className="knowledge-list-kind" aria-hidden="true"><ImageIcon size={13} /></span>}
        </span>
        <strong>{entry.title}</strong>
        <span className="knowledge-list-foot">
          {entry.tags?.[0] && <span className="knowledge-mini-tag">{entry.tags[0].label}</span>}
          {entry.learned_at && <time className="knowledge-learned-at" dateTime={entry.learned_at}>入库 {dateTime(entry.learned_at)}</time>}
          <ChevronRight size={15} aria-hidden="true" />
        </span>
      </button>)}
    </section>
    <section className="knowledge-reader visual-knowledge-reader" aria-label="知识详情">
      <EvidenceCard key={item.knowledge_item_id} evidence={item} />
      <ReflectionPanel key={item.work_id} workId={item.work_id} />
      <Link className="text-link knowledge-work-link" to={`/works?work=${item.work_id}${item.image_asset_id ? '&work_tab=original' : ''}`}>作品与解析资料<ArrowUpRight size={14} /></Link>
    </section>
  </div>
}
