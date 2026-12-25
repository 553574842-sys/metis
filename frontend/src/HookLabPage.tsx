import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, Search, X } from 'lucide-react'
import type { Work, WorkDetail } from './api'
import { useData } from './hooks'
import { HookLabPanel } from './HookLabPanel'
import { pageNumber, usePageQuery } from './navigation'
import { Empty, ErrorBox, PageTitle, Skeleton, Source } from './components'
import { Avatar, Cover, PlatformIcon, StatusDot, shortTitle } from './visual'
import { SectionTabs } from './SectionTabs'

const tabs = [
  { value: '', label: '全部' },
  { value: 'completed', label: '已拆解' },
  { value: 'pending', label: '拆解中' },
  { value: 'none', label: '未拆解' },
]

function hookStatus(status?: string) {
  if (status === 'completed') return { tone: 'success' as const, label: '已拆解' }
  if (status === 'pending') return { tone: 'pending' as const, label: '拆解中' }
  return { tone: 'muted' as const, label: '未拆解' }
}

export function HookLabPage() {
  const [params, updatePage] = usePageQuery()
  const q = params.get('q') || ''
  const status = ['completed', 'pending', 'none'].includes(params.get('hook_lab') || '') ? params.get('hook_lab')! : ''
  const offset = pageNumber(params.get('offset'))
  const selected = params.get('work')
  const query = new URLSearchParams({ q, state: 'completed', hook_lab: status, offset: String(offset) })
  const { data, error, reload } = useData<{ items: Work[]; total: number }>('/works?' + query, 5000)

  useEffect(() => {
    if (!selected && data?.items.length) updatePage({ work: data.items[0].id }, true)
  }, [selected, data])

  return <div className="works-page hook-lab-page">
    <PageTitle title="爆款拆解" description="从已解析的作品中，拆解 Hook 类型、脚本分段结构、爆款原因，并给出小红书 / 视频号改写方向。" />
    <SectionTabs label="资料库视图" items={[{ to: '/works', label: '作品', active: false }, { to: '/accounts', label: '创作者', active: false }, { to: '/hook-lab', label: '爆款拆解', active: true }]} />
    <ErrorBox error={error} />
    <div className="filter-bar">
      <div className="search-input"><Search size={17} aria-hidden="true" /><input aria-label="搜索作品" placeholder="搜索作品…" value={q} onChange={e => updatePage({ q: e.target.value, offset: 0 }, true)} />{q && <button type="button" className="search-clear" aria-label="清除搜索" onClick={() => updatePage({ q: '', offset: 0 })}><X size={15} /></button>}</div>
      <div className="hook-lab-tabs" role="tablist" aria-label="拆解状态">
        {tabs.map(tab => <button key={tab.value || 'all'} role="tab" aria-selected={status === tab.value} className={status === tab.value ? 'selected' : ''} onClick={() => updatePage({ hook_lab: tab.value, offset: 0 })}>{tab.label}</button>)}
      </div>
    </div>
    <div className="works-browser has-selection hook-lab-browser">
      <section className="panel works-index hook-work-index">
        <div className="section-header"><h2>作品 <span className="muted">{data?.total ?? 0}</span></h2></div>
        {!data ? <Skeleton /> : !data.items.length ? <Empty title="没有匹配的作品">{status || q ? '调整筛选条件后重试。' : '资料库还没有作品，先到作品资料库导入或采集。'}</Empty> : <div className="hook-work-list">{data.items.map(x => {
          const mark = hookStatus(x.hook_lab_status)
          return <button key={x.id} type="button" className={`hook-work-item${selected === x.id ? ' selected' : ''}`} aria-pressed={selected === x.id}
            aria-label={`${x.creator} · ${shortTitle(x.title)} · ${mark.label}`} title={shortTitle(x.title)} onClick={() => updatePage({ work: x.id })}>
            <Cover src={x.cover_url} title={x.title} platform={x.platform} contentType={x.content_type} size="thumb" />
            <span className="hook-work-copy"><strong>{shortTitle(x.title)}</strong></span>
            <StatusDot tone={mark.tone} label={mark.label} />
          </button>
        })}</div>}
        <div className="pagination"><span>{data?.total ? `${offset + 1}-${Math.min(offset + 30, data.total)} / ${data.total}` : '0 / 0'}</span><button className="button small" disabled={!offset} onClick={() => updatePage({ offset: Math.max(0, offset - 30) })}>上一页</button><button className="button small" disabled={!data || offset + 30 >= data.total} onClick={() => updatePage({ offset: offset + 30 })}>下一页</button></div>
      </section>
      {selected ? <HookLabDetail key={selected} workId={selected} onChange={reload} /> : <section className="panel work-inspector hook-lab-inspector hook-lab-placeholder"><Empty title="选择一条作品">左侧选择作品后，在这里查看或开始爆款拆解。</Empty></section>}
    </div>
  </div>
}

function HookLabDetail({ workId, onChange }: { workId: string; onChange: () => void }) {
  const { data, error } = useData<WorkDetail>('/works/' + workId, 0)
  const coverUrl = data ? data.cover_url ?? data.assets.find(asset => asset.asset_type === 'cover')?.url ?? data.assets.find(asset => asset.asset_type === 'image')?.url ?? null : null
  return <section className="panel work-inspector hook-lab-inspector" aria-label="爆款拆解详情">
    <ErrorBox error={error} />
    {!data ? <Skeleton /> : <>
      <div className="work-detail-heading hook-detail-heading">
        <div className="hook-detail-hero">
          <Cover src={coverUrl} title={data.title} contentType={data.content_type} size="banner" />
          <div className="hook-hero-top">
            <PlatformIcon platform={data.platform} size={22} />
            <Link className="icon-button visual-icon-button hook-hero-link" to={`/works?work=${workId}`} aria-label="在资料库中查看原文与解析" title="在资料库中查看原文与解析"><ArrowUpRight size={17} /></Link>
          </div>
          <div className="hook-hero-meta"><Avatar name={data.creator} size={24} /><span>{data.creator}</span><Source value={data.source_mode} /></div>
        </div>
        <h2>{shortTitle(data.title)}</h2>
      </div>
      <div className="hook-lab-body"><HookLabPanel workId={workId} onChange={onChange} /></div>
    </>}
  </section>
}
