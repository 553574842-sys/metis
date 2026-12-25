import { Link } from 'react-router-dom'
import { ArrowUpRight, Clock3, GraduationCap, RefreshCw } from 'lucide-react'
import type { Evidence } from './api'
import { useData } from './hooks'
import { Badge, ErrorBox, SourceLink } from './components'
import { pageNumber, usePageQuery } from './navigation'
import { Avatar, Cover } from './visual'

export type LearningWork = {
  id?: string | null; platform_work_id: string; creator_id: string; creator: string; title: string
  content_type: string; source_url: string; state?: string; knowledge_count?: number; brain_state?: string
  next_retry_at?: string | null; error?: string | null
}

export type LearningStatus = {
  generated_at: string; refresh_seconds: number
  run: { id: string; title: string; phase: string; phase_label: string; snapshot_at: string | null; has_inventory: boolean; record_warning: string | null }
  runs: { id: string; title: string }[]
  creators: { id: string; name: string; profile_url: string; inventoried: number; videos: number; images: number; selected: number; completed: number; knowledge_count: number }[]
  counts: { inventoried: number; reviewed: number; review_total: number; pending_review: number; excluded: number; selected: number; completed: number; failed: number; knowledge: number; brain_completed: number; brain_total: number }
  activities: (LearningWork & { stage: string; live: boolean; observed_at: string; sync_documents?: number; job_id: string | null })[]
  works: LearningWork[]; pending_review: LearningWork[]
  knowledge: { items: (Evidence & { learned_at: string; work_title: string })[]; total: number; offset: number; limit: number }
}

const clock = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Hong_Kong', hour: '2-digit', minute: '2-digit', second: '2-digit' })
export const when = (value: string) => clock.format(new Date(/[Zz]$|[+-]\d{2}:\d{2}$/.test(value) ? value : value + 'Z'))

// 神经元脑图同步已从界面移除；后台仍可能返回 brain_sync 活动，这里统一过滤掉。
export const isBrainStage = (stage: string) => stage.includes('神经元') || stage.includes('脑图')

export function waitingStage(work: LearningWork) {
  if (work.state === 'pending_capture') return '等待采集素材'
  if (work.state === 'pending_analysis') return '等待内容解析'
  if (work.state === 'failed_retryable' && work.next_retry_at) return '等待处理重试'
  return ''
}

const queueViews = [['queue', '队列'], ['attention', '需处理'], ['done', '已完成']] as const
type QueueView = typeof queueViews[number][0]

/** 资料库顶部：学习进度摘要 + 可展开的任务队列。 */
export function LearningProgressPanel() {
  const [params, update] = usePageQuery()
  const run = params.get('run') || 'all'
  const requested = params.get('queue') || ''
  const view = (queueViews.some(([key]) => key === requested) ? requested : '') as QueueView | ''
  const page = pageNumber(params.get('queue_page'))
  const query = new URLSearchParams({ run_id: run, creator_id: '', q: '', offset: '0', limit: '12' })
  const { data, error, loading, reload } = useData<LearningStatus>('/learning/status?' + query, 5000)
  const counts = data?.counts
  const activities = data?.activities?.filter(a => !isBrainStage(a.stage)) ?? []
  const running = activities.filter(a => a.live)
  const runningIds = new Set(running.map(a => a.id))
  const works = data?.works ?? []
  const waiting = works.filter(w => !runningIds.has(w.id) && waitingStage(w))
  const attention = works.filter(w => !runningIds.has(w.id) && w.state === 'failed_retryable' && !w.next_retry_at)
  const unfinishedIds = new Set([...waiting, ...attention].map(w => w.id))
  const finished = works.filter(w => w.state === 'completed' && !runningIds.has(w.id) && !unfinishedIds.has(w.id))
  const queue = [...running.map(w => ({ ...w, stage: w.stage })), ...waiting.map(w => ({ ...w, stage: waitingStage(w) }))]
  const totals: Record<QueueView, number> = { queue: queue.length, attention: attention.length, done: finished.length }
  const rows = view === 'queue' ? queue : view === 'attention'
    ? attention.map(w => ({ ...w, stage: '解析需处理' }))
    : view === 'done' ? finished.map(w => ({ ...w, stage: '知识已入库' })) : []
  const offset = Math.min(page * 8, Math.max(0, Math.ceil(rows.length / 8) - 1) * 8)

  if (!data || !counts) {
    return <section className="panel learning-queue-panel" aria-label="学习进度">
      <div className="learning-queue-head">
        <span className="queue-kicker"><GraduationCap size={16} aria-hidden="true" />学习进度</span>
        {!error && <span className="queue-loading" role="status">正在读取…</span>}
      </div>
      <ErrorBox error={error} />
    </section>
  }
  return <section className="panel learning-queue-panel" aria-label="学习进度">
    <div className="learning-queue-head">
      <div className="learning-queue-stats">
        <span className="queue-kicker"><GraduationCap size={16} aria-hidden="true" />学习进度</span>
        <span className="queue-stat"><small>已入库作品</small><b>{counts.completed}<i> / {counts.selected}</i></b></span>
        <span className="queue-stat"><small>已生成知识</small><b>{counts.knowledge.toLocaleString()}</b></span>
        <span className="queue-stat"><small>待画面确认</small><b>{counts.pending_review}</b></span>
      </div>
      <div className="learning-queue-controls">
        <label>学习任务<select aria-label="选择学习任务" value={data.run.id} onChange={e => update({ run: e.target.value, queue_page: 0 })}>
          {data.runs.map(r => <option value={r.id} key={r.id}>{r.title}</option>)}</select></label>
        <button type="button" className="icon-button visual-icon-button" aria-label="刷新学习进度" title="刷新学习进度" disabled={loading} onClick={reload}>
          <RefreshCw size={16} className={loading ? 'learning-spin' : ''} />
        </button>
      </div>
    </div>
    <div className="learning-queue-bar">
      <div className="queue-switch" role="tablist" aria-label="学习任务队列">
        {queueViews.map(([key, label]) => <button key={key} id={`queue-tab-${key}`} type="button" role="tab" aria-selected={view === key}
          aria-controls={view ? 'learning-task-panel' : undefined} className={`queue-switch-btn${view === key ? ' selected' : ''}${key === 'attention' && attention.length ? ' is-warn' : ''}`}
          onClick={() => update({ queue: view === key ? null : key, queue_page: 0 })}>{`${label} ${totals[key]}`}</button>)}
      </div>
      <span className="learning-task-counts">处理中 {running.length}<span>·</span>等待 {waiting.length}</span>
      {view && <button type="button" className="text-button queue-collapse" onClick={() => update({ queue: null })}>收起</button>}
    </div>
    {view && <div id="learning-task-panel" className="learning-queue-body" role="tabpanel" aria-labelledby={`queue-tab-${view}`}>
      {rows.length ? <ul className="learning-task-list">{rows.slice(offset, offset + 8).map(w => <li key={w.id ?? w.platform_work_id} className={`learning-task-row${running.some(a => a.id === w.id && a.platform_work_id === w.platform_work_id) ? ' is-running' : ''}`}>
        <span className="learning-task-thumb" aria-hidden="true"><Cover title={w.title} contentType={w.content_type || 'video'} size="thumb" /></span>
        <div className="learning-task-main"><h3 title={w.title}>{w.id ? <Link to={`/works?work=${w.id}`}>{w.title}</Link> : w.title}</h3>
          <div className="meta"><span className="meta-avatar" aria-hidden="true"><Avatar name={w.creator} size={18} /></span><span>{w.creator}</span><Badge tone={view === 'attention' ? 'warning' : view === 'done' ? 'success' : ''}>{w.stage}</Badge>
            {view === 'done' && <span>{w.knowledge_count ?? 0} 条知识</span>}
            {view === 'queue' && w.next_retry_at && <span>下次重试 {when(w.next_retry_at)}</span>}</div>
          {view === 'attention' && w.error && <details className="learning-task-error"><summary>查看原因</summary><p>{w.error}</p></details>}
        </div>{w.id ? <Link className="icon-button" aria-label={`查看作品：${w.title}`} to={`/works?work=${w.id}`}><ArrowUpRight size={16} /></Link> : <SourceLink url={w.source_url} />}
      </li>)}</ul> : <div className="learning-task-empty"><Clock3 size={22} /><strong>{view === 'queue' ? '当前没有处理或等待的任务' : view === 'attention' ? '当前没有需处理的任务' : '完成的作品会显示在这里'}</strong>
        <span>{view === 'queue' && attention.length ? `${attention.length} 条任务已暂停，可在“需处理”中查看。` : '发送新链接后，任务会自动更新。'}</span></div>}
      {rows.length > 8 && <div className="pagination"><span>{offset + 1}–{Math.min(offset + 8, rows.length)} / {rows.length}</span><button className="button small" disabled={!offset} onClick={() => update({ queue_page: Math.max(0, offset / 8 - 1) })}>上一页</button><button className="button small" disabled={offset + 8 >= rows.length} onClick={() => update({ queue_page: offset / 8 + 1 })}>下一页</button></div>}
    </div>}
    <ErrorBox error={error} />
  </section>
}
