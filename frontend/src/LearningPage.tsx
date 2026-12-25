import { useState } from 'react'
import './learning.css'
import { Link } from 'react-router-dom'
import { ArrowUpRight, BookOpen, Check, ChevronDown, Image as ImageIcon, MoreHorizontal, Pause, Play, RefreshCw, ScanEye, Search, Video } from 'lucide-react'
import { stateName } from './api'
import { useData } from './hooks'
import { Badge, Empty, ErrorBox, EvidenceCard, PageTitle, Skeleton, SourceLink } from './components'
import { pageNumber, usePageQuery } from './navigation'
import { Avatar, Cover } from './visual'
import { isBrainStage, when } from './LearningQueue'
import type { LearningStatus } from './LearningQueue'

export type { LearningStatus } from './LearningQueue'

function ProgressRow({ title, done, total, detail }: { title: string; done: number; total: number; detail?: string }) {
  return <div className="learning-progress-row"><div><span>{title}</span><b>{done}<span> / {total}</span></b></div>
    <progress aria-label={title} value={Math.min(done, total)} max={Math.max(1, total)} />
    {detail && <p>{detail}</p>}</div>
}

export function LearningPage() {
  const [page, updatePage] = usePageQuery()
  const run = page.get('run') || 'all', creator = page.get('creator') || '', q = page.get('q') || ''
  const offset = pageNumber(page.get('offset'))
  const tab = ['knowledge', 'works', 'review'].includes(page.get('tab') || '') ? page.get('tab')! : 'knowledge'
  const [paused, setPaused] = useState(false)
  const params = new URLSearchParams({ run_id: run, creator_id: creator, q, offset: String(offset), limit: '12' })
  const { data, error, loading, reload } = useData<LearningStatus>('/learning/status?' + params, paused ? 0 : 5000, !paused)
  const counts = data?.counts
  const filteredWorks = data?.works.filter(w => (!creator || w.creator_id === creator) && (!q || w.title.toLowerCase().includes(q.toLowerCase()))) ?? []
  const pending = data?.pending_review.filter(w => (!creator || w.creator_id === creator) && (!q || w.title.toLowerCase().includes(q.toLowerCase()))) ?? []
  const activities = data?.activities.filter(a => !isBrainStage(a.stage)) ?? []
  return <div className="visual-page learning-page">
    <PageTitle title="学习进度" action={<div className="actions"><Link className="button" to="/knowledge?tab=ask"><BookOpen size={15} />问知识库</Link><Link className="button primary" to="/inbox">添加链接<ArrowUpRight size={14} /></Link>
      <details className="action-menu"><summary aria-label="学习面板操作"><MoreHorizontal size={20} /></summary><div className="action-menu-body">
      <button className="button" aria-pressed={paused} onClick={() => setPaused(!paused)}>{paused ? <Play size={15} /> : <Pause size={15} />}{paused ? '恢复自动刷新' : '暂停刷新'}</button>
      <button className="button" onClick={reload} disabled={loading}><RefreshCw size={15} className={loading ? 'learning-spin' : ''} />刷新</button>
</div></details>
    </div>} />
    <ErrorBox error={error ? `${error}。${data ? '当前保留上次成功读取的记录。' : '请稍后重试。'}` : ''} />
    {paused && <div className="notice" role="status">已暂停面板刷新，后台学习任务继续运行。</div>}
    {!data || !counts ? <Skeleton /> : <>
      <div className="learning-toolbar"><label>学习任务<select aria-label="选择学习任务" value={data.run.id} onChange={e => updatePage({ run: e.target.value, creator: '', offset: 0 })}>
        {data.runs.map(r => <option value={r.id} key={r.id}>{r.title}</option>)}</select></label></div>
      {data.run.record_warning && <div className="notice">{data.run.record_warning}</div>}
      <details className="panel learning-disclosure" open={page.get('stats') !== '0'} onToggle={e => updatePage({ stats: e.currentTarget.open ? null : '0' }, true)}><summary><span>学习统计</span><span>{counts.completed} / {counts.selected} 条已入库<ChevronDown size={16} /></span></summary>
        <section className="learning-progress" aria-label="分阶段学习进度"><div className="section-header"><h2>分阶段进度</h2><span className="muted text-sm">{counts.knowledge} 条知识已入库</span></div>
          <div className="learning-progress-body">
            {data.run.has_inventory && <ProgressRow title="视频转写核对" done={counts.reviewed} total={counts.review_total} detail={counts.pending_review ? `${counts.pending_review} 条仍待画面确认；已排除 ${counts.excluded} 条不相关内容` : `已排除 ${counts.excluded} 条不相关内容`} />}
            <ProgressRow title="作品解析入库" done={counts.completed} total={counts.selected} />
          </div>
        </section>
      {activities.some(a => !a.live) && <div className="learning-recent">{activities.filter(a => !a.live).map(a => <p key={a.platform_work_id}><Badge>最近记录</Badge> {a.title} · {a.stage}</p>)}</div>}
      {data.creators.length > 0 && <section aria-label="博主学习情况"><div className="section-header"><h2>正在学习的博主</h2><span className="muted text-sm">{data.creators.length} 位博主</span></div>
        <div className="learning-creators">{data.creators.map(c => <div className="learning-creator-row" key={c.id}>
          <span className="learning-creator-avatar" aria-hidden="true"><Avatar name={c.name} size={40} /></span><div className="learning-creator-name"><h3>{c.name}</h3>{c.inventoried > 0 && <p>已读取 {c.videos} 条视频、{c.images} 条图文目录</p>}</div>
          <div className="learning-creator-totals"><span>已解析 <b>{c.completed}/{c.selected}</b></span><span>知识 <b>{c.knowledge_count}</b> 条</span></div>
          <button className="text-button" onClick={() => updatePage({ creator: c.id, q: '', offset: 0, results: '1' })}>查看收获<ArrowUpRight size={14} /></button>
        </div>)}</div></section>}
      </details>
      <details className="panel learning-results learning-disclosure" aria-label="学习成果" open={page.has('results')} onToggle={e => updatePage({ results: e.currentTarget.open ? '1' : null }, true)}><summary><span><BookOpen size={17} />学习成果</span><span>{counts.knowledge} 条知识<ChevronDown size={16} /></span></summary>
        <div className="section-header"><Link className="text-link" to="/knowledge">知识中心<ArrowUpRight size={14} /></Link></div>
        <div className="learning-results-controls"><div className="tabs" role="tablist" aria-label="学习内容">
          {([['knowledge', `已生成知识 ${counts.knowledge}`], ['works', `作品清单 ${counts.selected}`], ['review', `待确认 ${counts.pending_review}`]] as const).map(([value, label]) =>
            <button key={value} id={`learning-tab-${value}`} role="tab" aria-controls={`learning-panel-${value}`} aria-selected={tab === value} className={tab === value ? 'selected' : ''} onClick={() => updatePage({ tab: value })}>{label}</button>)}
        </div><div className="filter-bar learning-results-filter"><select aria-label="筛选学习博主" value={creator} onChange={e => updatePage({ creator: e.target.value, offset: 0 })}><option value="">全部博主</option>{data.creators.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <label className="search-input"><Search size={16} /><input aria-label="搜索学习内容" placeholder={tab === 'knowledge' ? '搜索已学知识…' : '搜索作品标题…'} value={q} onChange={e => updatePage({ q: e.target.value, offset: 0 }, true)} /></label>
          {(creator || q) && <button className="text-button" onClick={() => updatePage({ creator: '', q: '', offset: 0 })}>清除筛选</button>}</div></div>
        <div role="tabpanel" id={`learning-panel-${tab}`} aria-labelledby={`learning-tab-${tab}`}>
          {tab === 'knowledge' && <>{data.knowledge.items.length ? <div className="learning-knowledge-grid">{data.knowledge.items.map(item => <details className="learning-knowledge-entry" key={item.knowledge_item_id}>
            <summary><span>{item.title}</span><ChevronDown size={15} /></summary><EvidenceCard evidence={item} /><div className="learning-knowledge-origin"><Link to={`/works?work=${item.work_id}`}>来自作品：{item.work_title}</Link><span><Check size={12} />{when(item.learned_at)} 已入库</span></div>
          </details>)}</div> : <Empty title={creator || q ? '没有匹配的已学知识' : '知识生成后会显示在这里'}>处理中的作品可在“作品清单”查看。</Empty>}
            <div className="pagination"><span>共 {data.knowledge.total} 条匹配知识 · 每页 12 条</span><button className="button small" disabled={!offset} onClick={() => updatePage({ offset: Math.max(0, offset - 12) })}>上一页</button><button className="button small" disabled={offset + 12 >= data.knowledge.total} onClick={() => updatePage({ offset: offset + 12 })}>下一页</button></div></>}
          {tab === 'works' && (filteredWorks.length ? <div className="learning-work-list">{filteredWorks.map(w => <article key={w.id} className="learning-work-row"><span className="learning-work-cover" aria-hidden="true"><Cover title={w.title} contentType={w.content_type || 'video'} size="thumb" /></span><div className="learning-work-main"><div className="meta">{w.content_type === 'image' ? <ImageIcon size={14} /> : <Video size={14} />}<span className="meta-avatar" aria-hidden="true"><Avatar name={w.creator} size={18} /></span>{w.creator}</div><h3><Link to={`/works?work=${w.id}`}>{w.title}</Link></h3>
            <div className="meta"><span>{w.knowledge_count} 条知识</span></div>{w.error && <p className="learning-work-error">{w.error}{w.next_retry_at && ` 下次重试 ${when(w.next_retry_at)}`}</p>}</div>
            <Badge tone={w.state === 'completed' ? 'success' : w.state === 'failed_retryable' ? 'warning' : ''}>{stateName[w.state ?? ''] ?? w.state}</Badge><Link className="text-link" to={`/works?work=${w.id}`}>资料与知识<ArrowUpRight size={14} /></Link></article>)}</div> : <Empty title="没有匹配的作品">调整筛选条件后重试。</Empty>)}
          {tab === 'review' && (pending.length ? <div className="learning-work-list">{pending.map(w => <article key={w.platform_work_id} className="learning-work-row"><span className="learning-work-cover" aria-hidden="true"><Cover title={w.title} contentType={w.content_type || 'video'} size="thumb" /></span><div className="learning-work-main"><div className="meta"><ScanEye size={14} /><span className="meta-avatar" aria-hidden="true"><Avatar name={w.creator} size={18} /></span>{w.creator}</div><h3>{w.title}</h3></div><Badge>待确认</Badge><SourceLink url={w.source_url} /></article>)}</div> : <Empty title={counts.pending_review ? '没有匹配的待确认作品' : '当前没有待确认作品'}>行业不明确的内容会单独列在这里。</Empty>)}
        </div>
      </details>
      <p className="learning-bottom-note"><Link to="/system">查看错误与重试记录<ArrowUpRight size={13} /></Link></p>
    </>}
  </div>
}
