import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ArrowUpRight, Plus, Upload, Search, RefreshCw, FileText, Video, Check, ChevronLeft, ChevronRight, ShieldCheck, Cpu, HardDrive, KeyRound, Network, CalendarDays, X, Users, Library, BrainCircuit, Sparkles, AlertCircle, Clock, ExternalLink, Flame, Layers, Lightbulb, ListFilter, MessageSquare, Quote, Scale, SlidersHorizontal, Activity, Server, BookOpen } from 'lucide-react'
import { api, post, platformName, dateTime, bytes, stateName } from './api'
import type { Creator, Work, WorkDetail, Evidence, Answer, Overview, DailyReport, Health, Job, Alert, Adapter, Storage, Relation } from './api'
import { useData } from './hooks'
import { NightBatchPanel } from './NightBatchPanel'
import { DouyinFavoritesPanel } from './DouyinFavoritesPanel'
import { XhsFavoritesPanel } from './XhsFavoritesPanel'
import { HookLabPanel } from './HookLabPanel'
import { KnowledgeBrowser } from './KnowledgeBrowser'
import { CreatorLibrary } from './CreatorLibrary'
import { pageNumber, usePageQuery } from './navigation'
import { Badge, Status, Source, SourceLink, PageTitle, ErrorBox, Empty, Skeleton, Modal, EvidenceCard } from './components'
import { Avatar, Cover, PlatformIcon, StatusDot, stateTone, shortTitle, InfoTip } from './visual'
import { SectionTabs } from './SectionTabs'

export function OverviewPage() {
  const { data, error, reload } = useData<Overview>('/overview', 5000)
  const stages = ['pending_capture', 'capturing', 'pending_analysis', 'analyzing', 'completed', 'failed_retryable']
  const processing = ['pending_capture', 'capturing', 'pending_analysis', 'analyzing']
  const countOf = (keys: string[]) => data ? keys.reduce((sum, key) => sum + (data.states[key] ?? 0), 0) : 0
  const stats = data ? [
    { label: '追踪创作者', value: data.tracking_count, icon: Users, hint: '跟踪名单中的账号' },
    { label: '已收录作品', value: data.work_count, icon: Library, hint: `${countOf(processing)} 条处理中 · ${data.states['failed_retryable'] ?? 0} 条待重试` },
    { label: '可检索知识', value: data.knowledge_count, icon: BrainCircuit, hint: '已入库的知识条目' },
    { label: '今日新增', value: data.today_knowledge_count, icon: Sparkles, hint: '今天入库的知识' },
  ] : []
  const totalStages = data ? stages.reduce((sum, state) => sum + (data.states[state] ?? 0), 0) : 0
  const groups = data ? [
    { key: 'done', label: '已完成', tone: 'success' as const, count: countOf(['completed']) },
    { key: 'working', label: '处理中', tone: 'pending' as const, count: countOf(processing) },
    { key: 'failed', label: '待重试', tone: 'danger' as const, count: countOf(['failed_retryable']) },
  ] : []
  return <div className="overview-page">
    <header className="overview-head">
      <div className="overview-head-copy">
        <div className="hero-eyebrow"><CalendarDays size={14} />{data?.today ?? '今天'}{data && <><span className="dot" />{data.mode === 'mock' ? '本地演示' : '云端解析'}</>}</div>
        <h1>知识总览</h1>
        <p className="hero-sub">追踪创作者、处理作品与沉淀知识，一眼看清当前进度。</p>
      </div>
      <div className="overview-head-actions">
        <button className="button hero-ghost" onClick={reload}><RefreshCw size={15} />刷新</button>
        <Link className="button primary" to="/accounts"><Plus size={16} />添加创作者</Link>
      </div>
    </header>
    <SectionTabs label="总览视图" items={[{ to: '/', label: '总览', active: true }, { to: '/reports', label: '每日报告', active: false }]} />
    <ErrorBox error={error} />
    {!data ? <Skeleton /> : <>
      <div className="overview-kpis">{stats.map(item => <div className="overview-kpi" key={item.label}>
        <div className="overview-kpi-top"><span className="kpi-icon"><item.icon size={18} strokeWidth={1.7} aria-hidden="true" /></span><span className="kpi-label">{item.label}</span></div>
        <strong className="kpi-value">{item.value.toLocaleString()}</strong>
        <small className="kpi-hint">{item.hint}</small>
      </div>)}</div>
      <div className="overview-grid">
        <section className="panel overview-knowledge-panel">
          <div className="section-header"><div><h2>最近知识</h2></div><Link className="text-link" to="/knowledge">全部知识<ArrowUpRight size={15} /></Link></div>
          {data.recent_knowledge.length ? <div className="overview-knowledge-list">{data.recent_knowledge.map(x => <details className="overview-knowledge-entry" key={x.knowledge_item_id}>
            <summary><Avatar name={x.creator} size={30} /><strong className="entry-title">{shortTitle(x.title)}</strong><ChevronRight size={16} /></summary>
            <EvidenceCard evidence={x} />
          </details>)}</div> : <Empty title="还没有积累的知识"><p>添加指定账号，采集到的内容会整理成可回溯的知识。</p><Link to="/accounts" className="button">添加账号<ArrowRight size={16} /></Link></Empty>}
        </section>
        <div className="overview-aside">
          <section className="panel pipeline-panel">
            <div className="section-header"><div><h2>处理进度</h2></div><Link className="icon-button visual-icon-button" to="/system" aria-label="查看任务与重试" title="查看任务与重试"><ArrowUpRight size={16} /></Link></div>
            <div className="pipeline-body">
              <div className="pipeline-bar" role="img" aria-label="处理状态分布">
                {totalStages === 0 ? <span className="pipeline-empty" /> : stages.map(state => {
                  const count = data.states[state] ?? 0
                  return count > 0 ? <span key={state} className={`pipeline-seg ${state}`} style={{ flexGrow: count }} title={`${stateName[state]} ${count}`} /> : null
                })}
              </div>
              <div className="pipeline-summary">{groups.map(group => <div className={`pipeline-stat is-${group.key}`} key={group.key} title={`${group.label} ${group.count}`}>
                <StatusDot tone={group.tone} label={group.label} /><strong>{group.count}</strong><span>{group.label}</span>
              </div>)}</div>
            </div>
          </section>
          <section className="report-callout">
            <div className="callout-icon"><FileText size={20} /></div>
            <div className="callout-copy"><h2>每日报告</h2><p>每天一份知识简报</p></div>
            <Link to="/reports" aria-label="阅读每日报告" title="阅读每日报告"><ArrowRight size={17} /></Link>
          </section>
          {data.unread_alerts > 0 && <Link to="/system" className="alert-callout"><AlertCircle size={16} /><span>{data.unread_alerts} 条后台通知</span><ChevronRight size={15} /></Link>}
        </div>
      </div>
      <section className="panel recent-panel">
        <div className="section-header"><div><h2>最近作品</h2></div><Link to="/works" className="text-link">资料库<ArrowUpRight size={15} /></Link></div>
        {data.recent_works.length ? <div className="work-cover-grid">{data.recent_works.slice(0, 4).map(x => <Link key={x.id} to={`/works?work=${x.id}`} className="work-cover-card" aria-label={`${x.creator} · ${shortTitle(x.title)}`}>
          <div className="work-cover-media">
            <Cover src={x.cover_url} title={x.title} platform={x.platform} contentType={x.content_type} size="card" />
            <span className="work-cover-state" title={stateName[x.processing_state]}><StatusDot tone={stateTone(x.processing_state)} label={stateName[x.processing_state]} /></span>
            <span className="work-cover-avatar"><Avatar name={x.creator} size={24} /></span>
          </div>
          <strong>{shortTitle(x.title)}</strong>
        </Link>)}</div> : <Empty title="资料库尚无作品">采集或导入后，作品会显示在这里。</Empty>}
      </section>
    </>}
  </div>
}

type BatchResult = { rows: { row: number; status: string; message?: string }[]; added: number }
export function AccountsPage() {
  const { data, error, reload } = useData<{ items: Creator[] }>('/creators', 5000)
  const [panel, setPanel] = useState<'single' | 'batch' | null>(null)
  const [url, setUrl] = useState(''), [name, setName] = useState(''), [batch, setBatch] = useState('')
  const [message, setMessage] = useState(''), [busy, setBusy] = useState(false), [formError, setFormError] = useState('')
  const [result, setResult] = useState<BatchResult | null>(null), [stop, setStop] = useState<Creator | null>(null), [scanCreator, setScanCreator] = useState<Creator | null>(null)
  const [page, updatePage] = usePageQuery()
  const selectedId = page.get('creator') || '', accountQuery = page.get('q') || ''
  const detailTab = (['works', 'knowledge', 'settings'].includes(page.get('tab') || '') ? page.get('tab')! : 'works') as 'works' | 'knowledge' | 'settings'
  const accounts = data?.items.filter(item => item.display_name.toLowerCase().includes(accountQuery.toLowerCase())) ?? []
  const creator = accounts.find(item => item.id === selectedId) ?? accounts[0]
  async function add(e: FormEvent) {
    e.preventDefault(); setBusy(true); setFormError(''); setResult(null)
    try {
      if (panel === 'batch') { const r = await post<BatchResult>('/creators/import', { text: batch }); setResult(r); setMessage(`新增 ${r.added} 个账号`) }
      else { const r = await post<{ added: boolean }>('/creators', { profile_url: url, display_name: name }); setMessage(r.added ? '账号已添加，历史扫描已排队。' : '账号已在跟踪名单中。'); setUrl(''); setName(''); setPanel(null) }
      reload()
    } catch (e) { setFormError((e as Error).message) } finally { setBusy(false) }
  }
  async function action(creator: Creator, kind: string) {
    setFormError(''); setBusy(true)
    try { await post(`/creators/${creator.id}/${kind}`); setMessage(kind === 'stop' ? '已停止跟踪，历史资料与知识完整保留。' : kind === 'resume' ? '已恢复跟踪。' : '检查任务已排队。'); setStop(null); reload() }
    catch (e) { setFormError((e as Error).message) } finally { setBusy(false) }
  }
  return <div className="visual-page accounts-page">
    <PageTitle title="账号管理" description="独立管理指定创作者；平台取关不会改变这里的跟踪名单。" action={<div className="actions"><button className="button" onClick={() => { setPanel('batch'); setResult(null) }}><Upload size={16} />批量导入</button><button className="button primary" onClick={() => setPanel('single')}><Plus size={16} />添加账号</button></div>} />
    <SectionTabs label="资料库视图" items={[{ to: '/works', label: '作品', active: false }, { to: '/accounts', label: '创作者', active: true }, { to: '/hook-lab', label: '爆款拆解', active: false }]} />
    <ErrorBox error={error || formError} />
    {message && <div className="success-message" role="status"><Check size={16} />{message}</div>}
    {panel && <section className="panel form-panel visual-form-panel">
      <div className="section-header"><div><h2>{panel === 'single' ? '添加指定创作者' : '批量导入账号名单'}</h2></div><button className="text-button" onClick={() => setPanel(null)}>收起</button></div>
      <form onSubmit={add}>{panel === 'single' ? <div className="form-grid"><label>创作者主页 / 小红书收藏页或专辑链接<input type="url" placeholder="https://www.douyin.com/user/… 或 https://www.xiaohongshu.com/board/…" value={url} onChange={e => setUrl(e.target.value)} required /></label><label>显示名称（可选）<input value={name} onChange={e => setName(e.target.value)} placeholder="用于区分账号" maxLength={200} /></label></div> : <>
        <label>CSV 或一行一个主页链接<textarea value={batch} onChange={e => setBatch(e.target.value)} rows={5} required placeholder={'platform,profile_url,display_name\ndouyin,https://www.douyin.com/user/…,显示名称'} /></label>
        <div className="actions"><label className="file-button"><Upload size={15} />读取 CSV / TXT<input type="file" accept=".csv,.txt" onChange={async e => { if (e.target.files?.[0]) setBatch(await e.target.files[0].text()) }} /></label><button type="button" className="text-button" onClick={() => setBatch('platform,profile_url,display_name\ndouyin,https://example.invalid/mock/douyin/user/demo-import,演示 · 导入账号')}>填入演示样例</button></div>
      </>}<button className="button primary" disabled={busy}>{busy ? '正在提交…' : panel === 'single' ? '添加并开始历史扫描' : '校验并导入'}</button></form>
      {result && <div className="import-results">{result.rows.map(x => <div key={x.row}><span>第 {x.row} 行</span><Badge tone={x.status === 'invalid' ? 'warning' : 'success'}>{x.status === 'added' ? '新增成功' : x.status === 'duplicate' ? '重复，已跳过' : '无效'}</Badge><span>{x.message}</span></div>)}</div>}
    </section>}
    <section className="panel account-browser" aria-label="博主资料浏览器">
      <aside className="account-index" aria-label="博主列表">
        <div className="section-header"><h2>监控名单 <span className="muted">{data?.items.length ?? 0}</span></h2></div>
        <label className="search-input account-search"><Search size={16} /><input aria-label="搜索博主" value={accountQuery} onChange={e => updatePage({ q: e.target.value }, true)} placeholder="搜索博主…" /></label>
        {!data ? <Skeleton /> : !data.items.length ? <Empty title="还没有指定创作者">点击“添加账号”开始；也可在作品资料库手动导入。</Empty> : !accounts.length ? <Empty title="没有匹配的博主">调整筛选条件后重试。</Empty> :
        <div className="account-list">{accounts.map(item => <button key={item.id} className="account-list-item" aria-pressed={item.id === creator?.id} onClick={() => updatePage({ creator: item.id, tab: 'works', library_offset: 0 })}>
          <span aria-hidden="true"><Avatar name={item.display_name} size={38} /></span>
          <span className="account-list-copy"><strong>{item.display_name}</strong><small><PlatformIcon platform={item.platform} size={15} /><span>{item.work_count} 条作品</span></small></span>
          <StatusDot tone={item.tracking_state === 'tracking' ? 'success' : 'muted'} label={item.tracking_state === 'tracking' ? '跟踪中' : '已停止'} />
        </button>)}</div>}
      </aside>
      {creator ? <article className="account-inspector" aria-label="博主详情">
        <div className="account-profile">
          <div className="account-head">
            <span aria-hidden="true"><Avatar name={creator.display_name} size={52} /></span>
            <div className="account-head-copy"><h2>{creator.display_name}</h2><span className="muted text-sm"><PlatformIcon platform={creator.platform} size={15} /> {creator.work_count} 条作品</span></div>
            <Badge tone={creator.tracking_state === 'tracking' ? 'success' : ''}>{creator.tracking_state === 'tracking' ? '跟踪中' : '已停止'}</Badge>
          </div>
          {creator.profile_url && <a className="profile-link icon-button visual-icon-button" href={creator.profile_url} target="_blank" rel="noreferrer" aria-label="查看主页" title="查看主页"><ExternalLink size={16} /></a>}
        </div>
        <div className="tabs" role="tablist" aria-label="博主详情内容">{([['works', '作品'], ['knowledge', '已学知识'], ['settings', '设置']] as const).map(([key, label]) =>
          <button key={key} id={`creator-tab-${key}`} role="tab" aria-controls="creator-content" aria-selected={detailTab === key} className={detailTab === key ? 'selected' : ''} onClick={() => updatePage({ tab: key, library_offset: 0 })}>{label}</button>)}</div>
        <div id="creator-content" role="tabpanel" aria-labelledby={`creator-tab-${detailTab}`}>
          {detailTab !== 'settings' ? <CreatorLibrary key={`${creator.id}:${detailTab}`} id={creator.id} kind={detailTab} /> : <div className="account-settings">
            <div className="account-detail-grid">
              <div className="account-detail-item"><span className="detail-icon"><SourceIcon /></span><div><small>资料来源</small><Source value={creator.source_mode} /></div></div>
              <div className="account-detail-item"><span className="detail-icon"><Clock size={16} /></span><div><small>下次检查</small><b>{dateTime(creator.next_check_at)}</b></div></div>
              <div className="account-detail-item"><span className="detail-icon"><Layers size={16} /></span><div><small>历史归档</small><b>{creator.history_scan_state === 'mock_fixture_end' ? '演示样例已扫描' : creator.history_scan_state === 'manual' ? '人工导入' : creator.history_scan_state === 'pending' ? '等待扫描' : '覆盖范围待核验'}</b></div></div>
            </div>
            {creator.next_check_at && <p className="muted text-sm">每 24 小时检查一次新作品</p>}
            <div className="account-actions">
              <button className="button small" onClick={() => setScanCreator(creator)}><ListFilter size={14} />扫描记录</button>
              {creator.source_mode !== 'manual' && <><button className="button small" disabled={busy || creator.tracking_state !== 'tracking'} onClick={() => void action(creator, 'scan')}><RefreshCw size={14} />立即检查</button><button className={`button small${creator.tracking_state === 'tracking' ? '' : ' primary'}`} disabled={busy} onClick={() => creator.tracking_state === 'tracking' ? setStop(creator) : void action(creator, 'resume')}>{creator.tracking_state === 'tracking' ? '停止跟踪' : '恢复跟踪'}</button></>}
            </div>
          </div>}
        </div>
      </article> : <div className="account-inspector"><Empty title="还没有指定创作者">点击“添加账号”开始；也可在作品资料库手动导入。</Empty></div>}
    </section>
    {stop && <Modal title="停止跟踪此账号" onClose={() => setStop(null)}><p>确认停止跟踪「{stop.display_name}」？</p><div className="notice">仅停止以后采集，历史知识继续保留和可检索。正在处理的作品会安全完成当前事务。</div><ErrorBox error={formError} /><div className="modal-actions"><button className="button" onClick={() => setStop(null)}>取消</button><button className="button primary" disabled={busy} onClick={() => void action(stop, 'stop')}>确认停止，保留历史</button></div></Modal>}
    {scanCreator && <ScanHistory creator={scanCreator} onClose={() => setScanCreator(null)} />}
  </div>
}

function SourceIcon() { return <ShieldCheck size={16} /> }

function ScanHistory({ creator, onClose }: { creator: Creator; onClose: () => void }) {
  const { data, error } = useData<{ items: { id: string; status: string; scan_type: string; discovered_count: number; known_count: number; coverage_state: string; created_at: string; error: string | null }[] }>(`/creators/${creator.id}/scans`, 5000)
  return <Modal title={`${creator.display_name} · 扫描记录`} onClose={onClose}><ErrorBox error={error} /><p className="muted">样例末页或平台返回末页，均不能证明真实平台全部历史已覆盖。</p>{!data ? <Skeleton /> : data.items.map(x => <div className="scan-record" key={x.id}><div><b>{x.scan_type === 'history' ? '历史归档' : '新增检查'}</b><Status value={x.status} /></div><p>新增 {x.discovered_count} · 已知 {x.known_count} · {x.coverage_state}</p><small>{dateTime(x.created_at)}</small>{x.error && <ErrorBox error={x.error} />}</div>)}</Modal>
}

export function WorksPage() {
  const [params, updatePage] = usePageQuery()
  const q = params.get('q') || '', creator = params.get('creator') || '', platform = params.get('platform') || '', state = params.get('state') || ''
  const from = params.get('from') || '', to = params.get('to') || '', offset = pageNumber(params.get('offset'))
  const [upload, setUpload] = useState(false)
  const query = new URLSearchParams({ q, creator_id: creator, platform, state, date_from: from, date_to: to, offset: String(offset) })
  const { data, error, reload } = useData<{ items: Work[]; total: number }>('/works?' + query, 5000)
  const creators = useData<{ items: Creator[] }>('/creators')
  const [capture, setCapture] = useState(false)
  const selected = params.get('work')
  return <div className="visual-page works-page">
    <PageTitle title="作品资料库" description="归档内容、声画资料与解析结果，在这里一一对应。" action={<div className="actions"><button className="button" onClick={() => setUpload(true)}><Upload size={16} />手动导入素材</button><button className="button primary" onClick={() => setCapture(true)}><Video size={16} />采集作品链接</button></div>} />
    <SectionTabs label="资料库视图" items={[{ to: '/works', label: '作品', active: true }, { to: '/accounts', label: '创作者', active: false }, { to: '/hook-lab', label: '爆款拆解', active: false }]} />
    {capture && <CaptureWork onClose={() => setCapture(false)} onDone={id => { setCapture(false); reload(); updatePage({ work: id, work_tab: null }) }} />}
    <section className="panel favorites-panel" aria-label="收藏同步"><div className="favorites-bar"><DouyinFavoritesPanel /><XhsFavoritesPanel /></div></section>
    <NightBatchPanel />
    <ErrorBox error={error} />
    <div className="filter-bar works-filter">
      <div className="search-input"><Search size={17} aria-hidden="true" /><input aria-label="搜索作品" placeholder="搜索作品…" value={q} onChange={e => updatePage({ q: e.target.value, offset: 0 }, true)} />{q && <button type="button" className="search-clear" aria-label="清除搜索" onClick={() => updatePage({ q: '', offset: 0 })}><X size={15} /></button>}</div>
      <select aria-label="筛选处理状态" value={state} onChange={e => updatePage({ state: e.target.value, offset: 0 })}><option value="">全部状态</option>{['pending_capture', 'capturing', 'pending_analysis', 'analyzing', 'completed', 'failed_retryable'].map(x => <option key={x} value={x}>{stateName[x]}</option>)}</select>
      <details className="filter-more"><summary><SlidersHorizontal size={15} />筛选条件<ChevronRight size={15} /></summary><div className="filter-more-body">
        <select aria-label="筛选平台" value={platform} onChange={e => updatePage({ platform: e.target.value, offset: 0 })}><option value="">全部平台</option><option value="douyin">抖音</option><option value="xiaohongshu">小红书</option></select>
        <select aria-label="筛选账号" value={creator} onChange={e => updatePage({ creator: e.target.value, offset: 0 })}><option value="">全部账号</option>{creators.data?.items.map(x => <option key={x.id} value={x.id}>{x.display_name}</option>)}</select>
        <label className="date-filter">起始<input type="date" value={from} onChange={e => updatePage({ from: e.target.value, offset: 0 })} /></label>
        <label className="date-filter">截至<input type="date" value={to} onChange={e => updatePage({ to: e.target.value, offset: 0 })} /></label>
      </div></details>
    </div>
    <div className={`works-browser visual-works-browser${selected ? ' has-selection' : ''}`}>
      <section className="panel works-index visual-works-index">
        <div className="section-header"><h2>作品 <span className="muted">{data?.total ?? 0}</span></h2></div>
        {!data ? <Skeleton /> : !data.items.length ? <Empty title="没有匹配的作品">调整筛选条件，或导入自己的资料。</Empty> : <div className="work-card-list">{data.items.map(x => {
          const stateLabel = stateName[x.processing_state] ?? x.processing_state
          return <button type="button" key={x.id} className={`work-card-row${selected === x.id ? ' selected' : ''}`} aria-pressed={selected === x.id} onClick={() => updatePage({ work: x.id, work_tab: null })}>
            <Cover src={x.cover_url} title={x.title || ''} platform={x.platform} contentType={x.content_type} size="thumb" className="work-row-cover" />
            <span className="work-row-copy">
              <strong>{shortTitle(x.title || '未命名作品')}</strong>
              <span className="work-row-meta">
                {x.creator && <><span className="meta-avatar" aria-hidden="true"><Avatar name={x.creator} size={18} /></span><span>{x.creator}</span><i className="dot-sep" /></>}
                <span>{dateTime(x.published_at)}</span>
              </span>
            </span>
            <span className="work-row-side">
              <span className={`work-row-state is-${x.processing_state}`}><StatusDot tone={stateTone(x.processing_state)} label={stateLabel} /><span>{stateLabel}</span></span>
              {x.hook_lab_status && x.hook_lab_status !== 'none' && <span className={`work-row-lab is-${x.hook_lab_status}`} title={x.hook_lab_status === 'completed' ? '已拆解' : '拆解中'}><Flame size={13} /></span>}
              <ChevronRight size={16} aria-hidden="true" />
            </span>
          </button>
        })}</div>}
        <div className="pagination"><span>{data?.total ? `${offset + 1}-${Math.min(offset + 30, data.total)} / ${data.total}` : '0 / 0'}</span><button className="button small" disabled={!offset} onClick={() => updatePage({ offset: Math.max(0, offset - 30) })}>上一页</button><button className="button small" disabled={!data || offset + 30 >= data.total} onClick={() => updatePage({ offset: offset + 30 })}>下一页</button></div>
      </section>
      {selected && <WorkViewer key={selected} id={selected} onClose={() => updatePage({ work: null, work_tab: null })} />}
    </div>
    {upload && <ImportWork creators={creators.data?.items ?? []} onClose={() => setUpload(false)} onDone={id => { setUpload(false); reload(); updatePage({ work: id, work_tab: null }) }} />}
  </div>
}

function CaptureWork({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const [text, setText] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const [existing, setExisting] = useState('')
  const [mode, setMode] = useState('deep')
  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true); setError(''); setExisting('')
    try {
      const result = await post<{ work_id: string; existing: boolean }>('/works/capture-link', { share_text: text, processing_mode: mode })
      if (result.existing) setExisting(result.work_id)
      else onDone(result.work_id)
    } catch (value) { setError((value as Error).message) }
    finally { setBusy(false) }
  }
  return <section className="panel form-panel visual-form-panel capture-panel" aria-label="采集作品链接">
    <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><Video size={17} /></span><div><h2>采集抖音 / 小红书作品</h2></div></div><button className="icon-button visual-icon-button" aria-label="收起" title="收起" onClick={onClose} disabled={busy}><X size={18} /></button></div>
    <form onSubmit={submit} aria-busy={busy}>
      <label>抖音 / 小红书链接或分享文案<textarea rows={3} maxLength={8000} autoFocus required value={text} onChange={event => { setText(event.target.value); setExisting('') }} placeholder="https://v.douyin.com/… 或 https://xhslink.com/…" /></label>
      <label>学习方式<select value={mode} onChange={event => setMode(event.target.value)}><option value="text">文本学习（官方文本优先）</option><option value="deep">文本与画面分析</option></select></label>
      <ErrorBox error={error} />
      {existing && <div className="notice" role="status">该作品已在资料库中，本次保留已有资料。<button type="button" className="text-button" onClick={() => onDone(existing)}>查看已有作品<ChevronRight size={14} /></button></div>}
      <button className="button primary" disabled={busy || !text.trim()}>{busy ? '正在提交…' : '开始采集'}</button>
    </form>
  </section>
}

function WorkViewer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data, error, reload } = useData<WorkDetail>('/works/' + id, 3000)
  const [page, updatePage] = usePageQuery()
  const tab = ['analysis', 'original', 'transcript', 'jobs'].includes(page.get('work_tab') || '') ? page.get('work_tab')! : 'analysis'
  const [message, setMessage] = useState(''), [busy, setBusy] = useState(false)
  const activeParse = data?.jobs.some(job => job.job_type === 'analyze' && ['queued', 'running', 'waiting'].includes(job.state))
  // 神经元脑图同步已在界面隐藏：作品的处理记录里不再列出 brain_sync 任务。
  const jobs = data?.jobs.filter(job => job.job_type !== 'brain_sync') ?? []
  const coverUrl = data ? data.cover_url ?? data.assets.find(asset => asset.asset_type === 'cover')?.url ?? data.assets.find(asset => asset.asset_type === 'image')?.url ?? null : null
  async function reanalyzeSaved() {
    setBusy(true); setMessage('')
    try { await post(`/works/${id}/reanalyze`); setMessage('已排队重新分析保存的资料。'); reload() }
    catch (e) { setMessage((e as Error).message) }
    finally { setBusy(false) }
  }
  const stateLabel = data ? stateName[data.processing_state] ?? data.processing_state : ''
  return <section className="panel work-inspector visual-work-inspector" aria-label="作品与解析资料" onKeyDown={e => { if (e.key === 'Escape') onClose() }}>
    <div className="modal-header"><h2>作品与解析资料</h2><button className="icon-button visual-icon-button" aria-label="关闭" onClick={onClose}><X size={20} /></button></div>
    <ErrorBox error={error} />
    {!data ? <Skeleton /> : <>
      <div className="work-detail-heading visual-work-heading">
        <div className="work-viewer-hero">
          <Cover src={coverUrl} title={data.title} contentType={data.content_type} size="banner" />
          <div className="hook-hero-top">
            <PlatformIcon platform={data.platform} size={22} />
            <Source value={data.source_mode} />
          </div>
          <div className="hook-hero-meta">
            <span aria-hidden="true"><Avatar name={data.creator} size={24} /></span><span>{data.creator}</span>
            <span className="work-viewer-state"><StatusDot tone={stateTone(data.processing_state)} label={stateLabel} />{stateLabel}</span>
          </div>
        </div>
        <div className="work-viewer-title">
          <h2>{shortTitle(data.title)}</h2>
          <div className="work-viewer-links"><span className="muted text-sm"><Clock size={13} />{dateTime(data.published_at)}</span><SourceLink url={data.original_url} mode={data.source_mode} /></div>
        </div>
      </div>
      {(data.text_sources?.length ?? 0) > 0 && <details className="detail-content visual-detail-block"><summary>文本来源与质量记录</summary>{data.text_sources?.map(source => <article key={source.id}><p>{source.source === 'douyin_cli' ? '官方文本' : source.source === 'local_asr' ? '本地转写' : '模型转写'} · {dateTime(source.fetched_at)} · {source.error_code ? `获取失败：${source.error_code}` : '已获取，未经逐句核对'}</p>{source.quality.warnings?.map(note => <p key={note}>{note}</p>)}{source.raw_text && <pre className="preserve">{source.raw_text}</pre>}</article>)}</details>}
      <div className="tabs visual-tabs">{[['analysis', 'AI 分析'], ['original', '原文与媒体'], ['transcript', '转写与 OCR'], ['jobs', '处理记录']].map(([key, label]) => <button key={key} className={tab === key ? 'selected' : ''} onClick={() => updatePage({ work_tab: key })}>{label}</button>)}</div>
      {tab === 'analysis' && <div className="detail-content visual-detail-content">
        {data.analysis ? <>
          <div className="meta"><Badge tone={data.analysis.provider === 'mock' ? 'mock' : 'subtle'}>{data.analysis.provider === 'mock' ? 'Mock 解析' : '云端解析'}</Badge></div>
          <p className="detail-summary">{data.analysis.output.summary_zh}</p>
          {data.knowledge_items.length > 0 && <div className="viewer-knowledge-list">{data.knowledge_items.map(item => <article className="knowledge-detail viewer-knowledge-card" key={item.id}>
            <div className="viewer-knowledge-head"><h3>{item.title}</h3><Badge tone="subtle">{item.claim_kind === 'inference' ? 'AI 推论' : '原文观点'}</Badge></div>
            <p>{item.content_zh}</p>
            <blockquote>{item.content_original}</blockquote>
          </article>)}</div>}
          <div className="viewer-insight-grid">{[['创作者观点', data.analysis.output.creator_thoughts], ['表达风格', data.analysis.output.expression_style], ['操作步骤', data.analysis.output.action_steps]].map(([title, values]) => <div className="analysis-section viewer-insight-card" key={title as string}>
            <h3>{title as string}</h3>{(values as string[]).length ? <ol>{(values as string[]).map((v, i) => <li key={i}>{v}</li>)}</ol> : <p className="muted">当前解析未提取此类信息。</p>}
          </div>)}</div>
          <div className="notice">{data.analysis.output.limitations.join(' ')}<br />原视频删除后，重新分析只能使用已保存的文字、原图和关键帧。</div>
          <button className="button" disabled={busy || activeParse} onClick={reanalyzeSaved}><RefreshCw size={15} />重新分析保存的资料</button>
          {message && <p role="status">{message}</p>}
        </> : <Empty title="解析尚未完成">等待任务处理；失败原因可在“处理记录”查看。
          {data.processing_state === 'failed_retryable' && data.jobs.some(job => job.job_type === 'analyze') && <p><button className="button primary" disabled={busy || activeParse} onClick={reanalyzeSaved}><RefreshCw size={15} />{activeParse ? '已在解析队列' : busy ? '正在提交…' : '重新解析'}</button></p>}
          {message && <p role="status">{message}</p>}
        </Empty>}
        <HookLabPanel workId={id} />
      </div>}
      {tab === 'original' && <div className="detail-content visual-detail-content">
        <h3>原始正文</h3>
        <p className="preserve viewer-body-text">{data.body_text || '未提供文字正文。'}</p>
        <div className="media-grid">{data.assets.map(asset => <figure key={asset.id}><a href={asset.url} target="_blank" rel="noreferrer"><img src={asset.url} loading="lazy" alt={`${asset.asset_type === 'image' ? '原图' : asset.asset_type === 'cover' ? '封面' : '关键帧'} ${asset.source_order + 1}`} /></a><figcaption>{asset.asset_type === 'image' ? '原图' : asset.asset_type === 'cover' ? '封面' : '关键帧'} {asset.source_order + 1}</figcaption></figure>)}</div>
        {data.content_type === 'video' && <div className="notice">{data.temporary_video_present ? '原视频暂存用于解析，成功入库后将删除。' : '原视频已清理，长期保留转写、关键帧和画面分析；无原视频回放。'}</div>}
      </div>}
      {tab === 'transcript' && <div className="detail-content visual-detail-content">
        {data.segments.filter(x => ['transcript', 'ocr', 'visual'].includes(x.segment_type)).length ? <div className="viewer-segments">{data.segments.filter(x => ['transcript', 'ocr', 'visual'].includes(x.segment_type)).map(x => <div key={x.id} className={`segment viewer-segment is-${x.segment_type}`}>
          <div className="viewer-segment-head"><Badge>{x.segment_type === 'transcript' ? '语音转写' : x.segment_type === 'ocr' ? '图片 OCR' : '画面描述'}</Badge>{x.start_ms !== null && <small><Clock size={12} />{(x.start_ms / 1000).toFixed(1)} 秒</small>}</div>
          <p className="preserve">{x.raw_text || '未识别出原文。'}</p>{x.zh_text !== x.raw_text && <p className="muted">{x.zh_text}</p>}
        </div>)}</div> : <Empty title="此作品没有声画片段">纯文本作品依据标题与原始正文解析。</Empty>}
      </div>}
      {tab === 'jobs' && <div className="detail-content visual-detail-content">
        {jobs.length ? <div className="viewer-jobs">{jobs.map(x => <div className="scan-record viewer-job" key={x.id}>
          <span className="viewer-job-icon"><Activity size={16} /></span>
          <div className="viewer-job-main"><div className="viewer-job-head"><b>{jobType(x.job_type)}</b><Status value={x.state} /></div>
            <p>已尝试 {x.attempt_count + (x.state === 'completed' ? 1 : 0)} 次 · 下次重试 {dateTime(x.next_retry_at)}</p>
            {x.last_error_message && <ErrorBox error={x.last_error_message} />}
          </div>
        </div>)}</div> : <Empty title="还没有处理记录" />}
      </div>}
    </>}
  </section>
}

function ImportWork({ creators, onClose, onDone }: { creators: Creator[]; onClose: () => void; onDone: (id: string) => void }) {
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [files, setFiles] = useState<File[]>([]), [platform, setPlatform] = useState('douyin')
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setError(''); setBusy(true)
    const form = new FormData(e.currentTarget); form.delete('uploads'); files.forEach(file => form.append('files', file))
    try { const result = await api<{ work_id: string }>('/works/import', { method: 'POST', body: form }); onDone(result.work_id) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <Modal title="导入有权使用的素材" onClose={onClose}>
    <div className="modal-body visual-modal-body">
      <p className="muted text-sm">视频解析成功入库后会删除原文件。</p>
      <form onSubmit={submit}>
        <div className="form-grid">
          <label>来源平台<select name="platform" value={platform} onChange={e => setPlatform(e.target.value)}><option value="douyin">抖音</option><option value="xiaohongshu">小红书</option></select></label>
          <label>归属账号<select name="creator_id"><option value="">独立人工导入账号</option>{creators.filter(x => x.platform === platform).map(x => <option key={x.id} value={x.id}>{x.display_name}</option>)}</select></label>
        </div>
        <label>作品标题<input name="title" required maxLength={1000} /></label>
        <div className="form-grid">
          <label>原作品地址（无地址将标记来源待补充）<input name="original_url" type="url" placeholder="https://…" /></label>
          <label>可靠作品 ID（可选，用于去重）<input name="platform_work_id" /></label>
        </div>
        <label>原始正文<textarea name="body_text" rows={4} /></label>
        <label>媒体文件<input name="uploads" type="file" accept=".png,.jpg,.jpeg,.webp,.mp4,.mov,.webm,.mkv" multiple onChange={e => setFiles(Array.from(e.target.files ?? []))} /></label>
        {files.length > 0 && <div className="file-list">{files.map((x, i) => <span key={i}>{i + 1}. {x.name} · {bytes(x.size)}</span>)}</div>}
        <label>素材权利声明<input name="rights_statement" placeholder="说明你有权获取、使用及发送到配置的 AI 服务的依据" required minLength={5} /></label>
        <ErrorBox error={error} />
        <div className="modal-actions"><button type="button" className="button" onClick={onClose}>取消</button><button className="button primary" disabled={busy}>{busy ? '正在上传…' : '导入并排队解析'}</button></div>
      </form>
    </div>
  </Modal>
}

// ponytail: retain the last ten answers in memory for back navigation; no extra model call or new storage service.
const savedAnswers = new Map<string, Answer>()

export function KnowledgePage() {
  const [params, updatePage] = usePageQuery()
  const tab = ['search', 'ask', 'compare', 'relations'].includes(params.get('tab') || '') ? params.get('tab')! : 'search'
  const query = params.get('q') || '', platform = params.get('platform') || '', creator = params.get('creator') || ''
  const from = params.get('from') || '', to = params.get('to') || '', selected = (params.get('compare') || '').split(',').filter(Boolean)
  const tag = params.get('tag') || '', sort = ['newest', 'oldest'].includes(params.get('sort') || '') ? params.get('sort')! : 'relevance'
  const offset = pageNumber(params.get('offset'))
  const tagCatalog = useData<{ items: import('./api').KnowledgeTag[] }>('/knowledge/tags')
  const [input, setInput] = useState(query), [question, setQuestion] = useState(params.get('question') || '')
  const [answer, setAnswer] = useState<Answer | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const filters = { platforms: platform ? [platform] : [], creator_ids: creator ? [creator] : [], date_from: from || null, date_to: to || null, ...(tag ? { tags: [tag] } : {}) }
  const answerKey = JSON.stringify([tab, params.get('question') || '', filters, selected])
  const currentAnswerKey = useRef(answerKey), pendingAnswerKey = useRef<string | null>(null)
  currentAnswerKey.current = answerKey
  useEffect(() => { setInput(query) }, [query])
  useEffect(() => {
    setQuestion(params.get('question') || '')
    setAnswer(savedAnswers.get(answerKey) || null)
    setBusy(pendingAnswerKey.current === answerKey)
    setError('')
  }, [answerKey])
  const relatedSearch = params.get('match') === 'related'
  const knowledge = useData<{ items: Evidence[]; total: number; mode: string }>('/knowledge/search?' + new URLSearchParams({ q: query, platform, creator_id: creator, date_from: from, date_to: to, tag, sort, offset: String(offset), limit: '60', prefer_exact: String(!relatedSearch) }), 0, true, false)
  const creators = useData<{ items: Creator[] }>('/creators'), relations = useData<{ items: Relation[] }>('/knowledge/relations')
  async function submit(e: FormEvent) {
    e.preventDefault()
    const key = JSON.stringify([tab, question, filters, selected])
    pendingAnswerKey.current = key
    setBusy(true); setError(''); setAnswer(null)
    updatePage({ question })
    try {
      const result = await post<Answer>(tab === 'compare' ? '/knowledge/compare' : '/knowledge/ask', { question, filters, ...(tab === 'compare' ? { creator_ids: selected } : {}) })
      savedAnswers.delete(key); savedAnswers.set(key, result)
      if (savedAnswers.size > 10) savedAnswers.delete(savedAnswers.keys().next().value!)
      if (currentAnswerKey.current === key) setAnswer(result)
    } catch (e) { if (currentAnswerKey.current === key) setError((e as Error).message) }
    finally {
      if (pendingAnswerKey.current === key) pendingAnswerKey.current = null
      if (currentAnswerKey.current === key) setBusy(false)
    }
  }
  const tabs = [['search', '知识检索', Search], ['ask', 'AI 问答', MessageSquare], ['compare', '观点比较', Scale], ['relations', '知识关联', Network]] as const
  return <div className="visual-page knowledge-page">
    <PageTitle title="AI 知识中心" description="检索、提问、比较；每一项结论都回到原文证据。" />
    <div className="tabs primary-tabs visual-tabs" role="tablist" aria-label="知识功能">
      {tabs.map(([key, label, Icon]) => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'selected' : ''} onClick={() => updatePage({ tab: key })}><Icon size={15} />{label}</button>)}
    </div>
    <ErrorBox error={error || knowledge.error || tagCatalog.error} />
    {tab !== 'relations' && <div className="knowledge-toolbar">
      {tab === 'search' && <form className="knowledge-search visual-search" onSubmit={e => {
        e.preventDefault()
        const next = input.trim()
        if (next === query && offset === 0 && !relatedSearch) knowledge.reload()
        updatePage({ q: next, offset: 0, item: null, match: null })
      }}>
        <span className="search-leading"><Search size={19} /></span>
        <input aria-label="搜索知识" placeholder="输入主题、方法或一个具体问题，例如 RAG 的引用…" value={input} onChange={e => setInput(e.target.value)} />
        <button className="button primary">检索知识<ArrowRight size={16} /></button>
      </form>}
      <div className="knowledge-controls visual-controls" aria-label="标签与时间筛选">
        <label className="inline-control"><TagIcon /><span>标签</span><select aria-label="知识标签筛选" value={tag} onChange={e => updatePage({ tag: e.target.value, offset: 0, item: null })}><option value="">全部标签</option>{tagCatalog.data?.items.map(item => <option key={item.id} value={item.id}>{item.label}{item.count !== undefined ? `（${item.count}）` : ''}</option>)}</select></label>
        {tab === 'search' && <label className="inline-control"><SortIcon /><span>排序</span><select aria-label="知识时间排序" value={sort} onChange={e => updatePage({ sort: e.target.value === 'relevance' ? null : e.target.value, offset: 0, item: null })}><option value="relevance">默认排序</option><option value="newest">入库时间倒序 · 最新在前</option><option value="oldest">入库时间正序 · 最早在前</option></select></label>}
      </div>
      <details className="filter-disclosure visual-filter-disclosure"><summary><SlidersHorizontal size={14} />筛选条件<ChevronRight size={15} /></summary><div className="filter-bar">
        <select aria-label="知识平台筛选" value={platform} onChange={e => updatePage({ platform: e.target.value, offset: 0, item: null })}><option value="">全部平台</option><option value="douyin">抖音</option><option value="xiaohongshu">小红书</option></select>
        {tab !== 'compare' && <select aria-label="知识账号筛选" value={creator} onChange={e => updatePage({ creator: e.target.value, offset: 0, item: null })}><option value="">全部创作者</option>{creators.data?.items.map(x => <option key={x.id} value={x.id}>{x.display_name}</option>)}</select>}
        <label className="date-filter">起始<input type="date" value={from} onChange={e => updatePage({ from: e.target.value, offset: 0, item: null })} /></label>
        <label className="date-filter">截至<input type="date" value={to} onChange={e => updatePage({ to: e.target.value, offset: 0, item: null })} /></label>
      </div></details>
    </div>}
    {tab === 'search' && <>
      <div className="result-meta"><span role="status">{knowledge.data
        ? query ? `“${query}” · 找到 ${knowledge.data.total} 条结果` : `最近知识 · ${knowledge.data.total} 条`
        : knowledge.error ? '暂未取得本次检索结果' : '正在检索知识…'}</span>{knowledge.data?.mode === 'exact'
        ? <button type="button" className="text-button" onClick={() => updatePage({ match: 'related', offset: 0, item: null })}>查找相近内容</button>
        : <span className="result-hint"><Layers size={13} />知识、图片文字与画面描述</span>}</div>
      {!knowledge.data ? knowledge.error ? null : <Skeleton /> : knowledge.data.items.length ? <><KnowledgeBrowser items={knowledge.data.items} />{knowledge.data.total > 60 && <nav className="pagination" aria-label="知识分页"><span>{offset + 1}–{Math.min(offset + 60, knowledge.data.total)} / {knowledge.data.total}</span><button className="button small" disabled={!offset} onClick={() => updatePage({ offset: Math.max(0, offset - 60), item: null })}>上一页</button><button className="button small" disabled={offset + 60 >= knowledge.data.total} onClick={() => updatePage({ offset: offset + 60, item: null })}>下一页</button></nav>}</> : <Empty title="未找到相关知识">尝试更具体的术语，或导入相关资料。</Empty>}
    </>}
    {['ask', 'compare'].includes(tab) && <>
      <section className="panel ask-panel visual-ask-panel">
        <div className="ask-panel-head"><span className="panel-icon-tile">{tab === 'compare' ? <Scale size={18} /> : <Sparkles size={18} />}</span><h2>{tab === 'compare' ? '比较多个创作者的观点' : '向你的知识库提问'}</h2></div>
        <form onSubmit={submit}>
          {tab === 'compare' && <fieldset className="creator-picker"><legend>选择 2–10 位创作者</legend><div className="creator-picker-grid">{creators.data?.items.map(x => <label key={x.id} className={selected.includes(x.id) ? 'is-picked' : ''}><input type="checkbox" checked={selected.includes(x.id)} onChange={e => updatePage({ compare: (e.target.checked ? [...selected, x.id] : selected.filter(id => id !== x.id)).join(',') })} /><span aria-hidden="true"><Avatar name={x.display_name} size={26} /></span><span>{x.display_name}</span></label>)}</div></fieldset>}
          <label htmlFor="knowledge-question">{tab === 'compare' ? '想比较什么' : '你的问题'}</label>
          <textarea id="knowledge-question" rows={3} value={question} onChange={e => setQuestion(e.target.value)} placeholder="这些资料如何建议验证 RAG 的检索质量？" required maxLength={4000} />
          <div className="ask-footer"><button className="button primary" disabled={busy || (tab === 'compare' && (selected.length < 2 || selected.length > 10))}>{busy ? '正在整理证据…' : tab === 'compare' ? '开始比较' : '基于证据回答'}<ArrowRight size={16} /></button></div>
        </form>
      </section>
      {busy && <Skeleton />}
      {answer && <section className="panel answer-panel visual-answer-panel">
        <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><Quote size={17} /></span><h2>{tab === 'compare' ? '比较结果与证据' : '回答与证据'}</h2></div><Badge tone={answer.status === 'mock' ? 'mock' : ''}>{answer.status === 'mock' ? 'Mock 原文汇编' : answer.status === 'insufficient_evidence' ? '证据不足' : '云端回答'}</Badge></div>
        <p className="answer-question">{params.get('question')}</p>
        <p className="preserve answer-text">{answer.answer_zh}</p>
        {answer.limitations.length > 0 && <div className="notice">{answer.limitations.join(' ')}</div>}
        <h3>引用来源 · {answer.citations.length}</h3>
        <div className="answer-sources">{answer.citations.map(x => <article className="answer-source" key={x.knowledge_item_id}><EvidenceCard evidence={x} /><Link className="text-link answer-work-link" to={`/works?work=${x.work_id}`}>查看作品与解析<ArrowUpRight size={14} /></Link></article>)}</div>
      </section>}
    </>}
    {tab === 'relations' && <section className="panel visual-relations-panel">
      <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><Network size={17} /></span><h2>知识之间的联系</h2></div></div>
      <ErrorBox error={relations.error} />
      {!relations.data ? <Skeleton /> : !relations.data.items.length ? <Empty title="尚未建立知识关联">解析相关主题的多条作品后，证据关联会显示在这里。</Empty> : <div className="relation-list">{relations.data.items.map(x => <article key={x.id} className="relation visual-relation">
        <div className="relation-titles"><b>{x.source_title}</b><span className="relation-badge"><Badge>{({ similar: '相似', supports: '支持', contradicts: '矛盾', prerequisite: '前置', extends: '延伸' } as Record<string, string>)[x.relation_type]}</Badge></span><b>{x.target_title}</b></div>
        <p>{x.evidence.reason}</p>
        <div className="meta"><Badge tone="subtle">AI 推断</Badge><SourceLink url={x.source_url} mode={x.source_url.includes('example.invalid') ? 'mock' : ''} /><SourceLink url={x.target_url} mode={x.target_url.includes('example.invalid') ? 'mock' : ''} /></div>
        <details><summary>查看双方原文</summary><div className="relation-excerpts"><blockquote>{x.evidence.source_excerpt}</blockquote><blockquote>{x.evidence.target_excerpt}</blockquote></div></details>
      </article>)}</div>}
    </section>}
  </div>
}

function TagIcon() { return <span className="control-icon" aria-hidden="true"><BookOpen size={14} /></span> }
function SortIcon() { return <span className="control-icon" aria-hidden="true"><Clock size={14} /></span> }

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']
function reportDateLabel(iso: string, withYear = false) {
  const [y, m, d] = iso.split('-').map(Number)
  const weekday = WEEKDAYS[(new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7]
  return `${withYear ? `${y}年` : ''}${m}月${d}日 周${weekday}`
}
function shiftMonth(key: string, delta: number) {
  const [y, m] = key.split('-').map(Number)
  const date = new Date(Date.UTC(y, m - 1 + delta, 1))
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}`
}
function monthDays(key: string) {
  const [y, m] = key.split('-').map(Number)
  const firstWeekday = (new Date(Date.UTC(y, m - 1, 1)).getUTCDay() + 6) % 7
  const total = new Date(Date.UTC(y, m, 0)).getUTCDate()
  const cells: (string | null)[] = Array.from({ length: firstWeekday }, () => null)
  for (let day = 1; day <= total; day++) cells.push(`${key}-${String(day).padStart(2, '0')}`)
  while (cells.length % 7) cells.push(null)
  return cells
}

export function ReportsPage() {
  const { data, error, reload } = useData<{ items: DailyReport[] }>('/reports/daily', 5000)
  const [selected, setSelected] = useState(''), [date, setDate] = useState(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Hong_Kong' }).format(new Date())), [busy, setBusy] = useState(false), [message, setMessage] = useState('')
  const [month, setMonth] = useState('')
  const items = data?.items ?? []
  const report = items.find(x => x.report_date === selected) ?? items[0]
  const activeMonth = month || (report ? report.report_date.slice(0, 7) : date.slice(0, 7))
  const [activeYear, activeMonthNumber] = activeMonth.split('-').map(Number)
  const reportByDate = new Map(items.map(x => [x.report_date, x]))
  const monthCount = items.filter(x => x.report_date.startsWith(activeMonth)).length
  const currentYear = new Date().getFullYear().toString()
  function pick(iso: string) { setSelected(iso); setDate(iso); setMonth(iso.slice(0, 7)) }
  async function generate() { setBusy(true); setMessage(''); try { await post(`/reports/daily/${date}/generate`); setMessage('日报生成已排队，完成后自动显示。'); setSelected(date); setMonth(date.slice(0, 7)); reload() } catch (e) { setMessage((e as Error).message) } finally { setBusy(false) } }
  return <div className="visual-page reports-page">
    <PageTitle title="每日分析报告" description="每天一份，把新增作品、知识与尚未完成的资料覆盖整理清楚。" action={<div className="actions"><input aria-label="报告生成日期" type="date" value={date} onChange={e => setDate(e.target.value)} /><button className="button primary" disabled={busy} onClick={() => void generate()}><RefreshCw size={16} />{busy ? '提交中…' : '生成日报'}</button></div>} />
    <SectionTabs label="总览视图" items={[{ to: '/', label: '总览', active: false }, { to: '/reports', label: '每日报告', active: true }]} />
    <ErrorBox error={error} />
    {message && <div className="notice" role="status">{message}</div>}
    {!data ? <Skeleton /> : !items.length ? <section className="panel"><Empty title="还没有日报">解析完成后点击“生成日报”，或等待系统配置的每日时间。</Empty></section> : <div className="report-layout visual-report-layout">
      <aside className="report-dates visual-report-dates" aria-label="日报日期">
        <div className="report-cal">
          <div className="report-cal-head">
            <h3>{activeYear}年{activeMonthNumber}月</h3>
            <div className="report-cal-nav">
              <button type="button" aria-label="上个月" onClick={() => setMonth(shiftMonth(activeMonth, -1))}><ChevronLeft size={16} /></button>
              <button type="button" aria-label="下个月" onClick={() => setMonth(shiftMonth(activeMonth, 1))}><ChevronRight size={16} /></button>
            </div>
          </div>
          <div className="report-cal-weekdays" aria-hidden="true">{WEEKDAYS.map(day => <span key={day}>{day}</span>)}</div>
          <div className="report-cal-grid">
            {monthDays(activeMonth).map((iso, index) => {
              if (!iso) return <span className="report-cal-day" key={`pad-${index}`} aria-hidden="true" />
              const day = Number(iso.slice(8, 10))
              const entry = reportByDate.get(iso)
              if (!entry) return <span className="report-cal-day is-empty" key={iso} aria-label={`${Number(iso.slice(5, 7))}月${day}日 无日报`}>{day}</span>
              const active = report?.report_date === iso
              return <button type="button" key={iso} className={`has-report${active ? ' selected' : ''}`} aria-pressed={active}
                aria-label={`${reportDateLabel(iso)} · ${entry.content_zh.work_count} 条新增作品`} title={`${entry.content_zh.work_count} 条新增作品`}
                onClick={() => pick(iso)}>{day}</button>
            })}
          </div>
          <div className="report-cal-foot"><span className="report-cal-legend">有日报的日期</span><span>本月 {monthCount} 份</span></div>
        </div>
        <div className="report-recent">
          <h4>最近日报</h4>
          {items.slice(0, 3).map(x => <button key={x.id} className={report?.id === x.id ? 'selected' : ''} onClick={() => pick(x.report_date)}>
            <span className="date-day">{x.report_date.slice(8, 10)}</span>
            <span className="date-copy"><b>{reportDateLabel(x.report_date)}</b><small>{x.content_zh.work_count} 条新增作品</small></span>
            <ChevronRight size={14} />
          </button>)}
        </div>
      </aside>
      {report && <article className="panel report-document visual-report-document">
        <header className="report-document-header">
          <div className="report-meta"><span className="report-kicker"><FileText size={13} />每日知识简报</span>{report.content_zh.contains_mock && <><span className="dot" /><span>Mock 演示</span></>}<span className="dot" /><span>{report.report_date}</span><span className="dot" /><span>生成于 {dateTime(report.generated_at)} · 第 {report.revision} 版</span></div>
          <div className="report-title-row"><h2>{reportDateLabel(report.report_date, report.report_date.slice(0, 4) !== currentYear)}</h2>
            <div className="report-stats">
              <div className="report-stat"><span className="stat-icon"><Layers size={15} /></span><strong>{report.content_zh.work_count}</strong><small>新增作品</small></div>
              <div className="report-stat"><span className="stat-icon"><Lightbulb size={15} /></span><strong>{report.content_zh.knowledge_count}</strong><small>知识点</small></div>
              <div className="report-stat"><span className="stat-icon"><Network size={15} /></span><strong>{report.content_zh.relation_count}</strong><small>新关联</small></div>
            </div>
          </div>
        </header>
        {report.partial_reason && <div className="report-notice"><Clock size={15} />{report.partial_reason}</div>}
        <section className="report-summary">
          <div className="report-summary-head"><span className="panel-icon-tile"><Sparkles size={16} /></span><h3>今日摘要</h3></div>
          <p className="preserve">{report.content_zh.summary_zh}</p>
          {report.content_zh.topics.length > 0 && <div className="topic-list">{report.content_zh.topics.map(x => <span className="topic-pill" key={x}>{x}</span>)}</div>}
        </section>
        <section className="report-highlights">
          <div className="report-section-head"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><Quote size={16} /></span><h3>代表性知识与出处</h3></div>{report.content_zh.highlights.length > 0 && <span className="count-pill">{report.content_zh.highlights.length} 条精选</span>}</div>
          {report.content_zh.highlights.length ? report.content_zh.highlights.map(x => <EvidenceCard key={x.knowledge_item_id} evidence={x} />) : <div className="report-empty"><Lightbulb size={18} /><span>当天暂无新增知识，没有生成虚构的观点或结论。</span></div>}
        </section>
      </article>}
    </div>}
  </div>
}

const jobType = (value: string) => ({ night_batch: '夜间视频选取', scan: '账号扫描', capture: '内容采集', analyze: 'AI 解析', cleanup: '临时视频清理', report: '日报生成', backup: '数据备份', hook_lab: '爆款拆解' } as Record<string, string>)[value] ?? value
export function SystemPage() {
  const [tab, setTab] = useState('health'), [state, setState] = useState(''), [error, setError] = useState(''), [message, setMessage] = useState('')
  const health = useData<Health>('/system/health', 5000), jobs = useData<{ items: Job[] }>('/system/jobs?state=' + state, 5000)
  const alerts = useData<{ items: Alert[] }>('/system/alerts', 5000), adapters = useData<{ items: Adapter[] }>('/system/adapters')
  const storage = useData<Storage>('/system/storage', 10000), backups = useData<{ items: { id: string; result: string; started_at: string; restore_verified_at: string | null }[] }>('/system/backups', 5000)
  const keys = useData<{ items: { id: string; name: string; scope: string; revoked_at: string | null; created_at: string }[] }>('/system/api-keys')
  const [keyName, setKeyName] = useState(''), [newKey, setNewKey] = useState(''), [busy, setBusy] = useState(false)
  const [jobPage, setJobPage] = useState(0)
  const allJobs = jobs.data?.items.filter(job => job.job_type !== 'brain_sync') ?? []
  const jobPageSize = 20
  const jobPageCount = Math.max(1, Math.ceil(allJobs.length / jobPageSize))
  const safeJobPage = Math.min(jobPage, jobPageCount - 1)
  const shownJobs = allJobs.slice(safeJobPage * jobPageSize, safeJobPage * jobPageSize + jobPageSize)
  async function mutate(path: string, body?: unknown) { setBusy(true); setError(''); try { await post(path, body); alerts.reload(); keys.reload(); backups.reload(); return true } catch (e) { setError((e as Error).message); return false } finally { setBusy(false) } }
  const tabs = [['health', '服务与任务', Activity], ['adapters', '平台与模型', Server], ['alerts', '后台通知', AlertCircle], ['backup', '存储与备份', HardDrive], ['keys', 'Agent API', KeyRound]] as const
  const unread = alerts.data?.items.filter(x => !x.read_at).length ?? 0
  const usedPercent = storage.data && storage.data.total_bytes ? Math.min(100, Math.max(0, (1 - storage.data.free_bytes / storage.data.total_bytes) * 100)) : 0
  return <div className="visual-page system-page">
    <PageTitle title="系统运行监控" description="查看处理任务、平台接入、重要后台通知和数据保护状态。" />
    <SectionTabs label="设置与系统视图" items={[{ to: '/settings', label: '基础设置', active: false }, { to: '/system', label: '运行与系统', active: true }]} />
    <div className="tabs primary-tabs visual-tabs" role="tablist" aria-label="系统分类">
      {tabs.map(([key, label, Icon]) => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'selected' : ''} onClick={() => setTab(key)}><Icon size={15} />{label}{key === 'alerts' && unread > 0 && <Badge tone="warning">{unread}</Badge>}</button>)}
    </div>
    <ErrorBox error={error || health.error || jobs.error || alerts.error || adapters.error || storage.error || backups.error || keys.error} />
    {tab === 'health' && <>
      {health.data && <section className="panel visual-system-panel">
        <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><Activity size={17} /></span><h2>服务健康</h2></div><Badge tone="success">{health.data.task_mode === 'local' ? '本机开发运行' : 'Celery 分布式任务'}</Badge></div>
        <div className="service-grid visual-service-grid">{health.data.services.map(x => <div className="service visual-service" key={x.name}>
          <span className={`service-state-tile${x.status === 'healthy' ? ' is-ok' : ' is-warn'}`}><StatusDot tone={x.status === 'healthy' ? 'success' : 'pending'} label={x.status === 'healthy' ? '正常' : '未响应'} /></span>
          <div><b>{({ api: 'API 服务', database: '数据库', scheduler: '持久化调度器', 'worker-capture': '采集 Worker', 'worker-analysis': '解析 Worker', ffmpeg: 'FFmpeg 媒体处理', redis: 'Redis 队列' } as Record<string, string>)[x.name] ?? x.name}</b><small>{x.detail ?? (x.last_seen_at ? dateTime(x.last_seen_at) : '本机运行条件')}</small></div>
          <Badge tone={x.status === 'healthy' ? 'success' : 'warning'}>{x.status === 'healthy' ? '正常' : '未响应'}</Badge>
        </div>)}</div>
      </section>}
      <section className="panel visual-system-panel">
        <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><Layers size={17} /></span><h2>处理任务</h2></div><div className="system-job-filter"><span className="muted text-sm">共 {allJobs.length} 条</span><select aria-label="任务状态筛选" value={state} onChange={e => { setState(e.target.value); setJobPage(0) }}><option value="">全部状态</option>{['queued', 'running', 'waiting', 'exhausted', 'blocked', 'completed', 'canceled'].map(x => <option key={x} value={x}>{stateName[x]}</option>)}</select></div></div>
        {!jobs.data ? <Skeleton /> : !allJobs.length ? <Empty title="当前没有此类任务">账号扫描和素材解析会在此留下记录。</Empty> : <><div className="system-job-list">{shownJobs.map(x => <div className="system-job-row" key={x.id}>
          <span className={`system-job-icon state-${x.state}`}><Activity size={16} /></span>
          <div className="system-job-main"><div className="system-job-head"><b>{jobType(x.job_type)}</b><span className="job-id">{x.id.slice(0, 8)}</span><Status value={x.state} /></div>
            <div className="system-job-meta"><span>尝试 {x.attempt_count} 次</span>{['waiting', 'exhausted'].includes(x.state) && <span>下次重试 {dateTime(x.next_retry_at)}</span>}</div>
            {x.last_error_message && <p className="error-cell">{x.last_error_message}</p>}
          </div>
        </div>)}</div>
        {allJobs.length > jobPageSize && <div className="pagination"><span>{safeJobPage * jobPageSize + 1}–{Math.min((safeJobPage + 1) * jobPageSize, allJobs.length)} / {allJobs.length}</span><button className="button small" disabled={!safeJobPage} onClick={() => setJobPage(safeJobPage - 1)}>上一页</button><button className="button small" disabled={(safeJobPage + 1) * jobPageSize >= allJobs.length} onClick={() => setJobPage(safeJobPage + 1)}>下一页</button></div>}</>}
        <div className="system-hint"><InfoTip label="重试说明">可恢复失败额外重试 3 次，依次等待 10 分钟、30 分钟、1 小时。平台要求更长等待时优先服从；权限失败不强制重试。</InfoTip><span>失败重试规则</span></div>
      </section>
    </>}
    {tab === 'adapters' && <>
      <section className="panel visual-system-panel">
        <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><Cpu size={17} /></span><h2>云端 AI Provider</h2></div><Badge tone={health.data?.ai.status === 'mock' ? 'mock' : health.data?.ai.status === 'waiting_configuration' ? 'warning' : 'success'}>{health.data?.ai.provider ?? '待检查'}</Badge></div>
        <div className="config-summary visual-provider-card">
          <span className={`provider-tile is-${health.data?.ai.status ?? 'unknown'}`}><Cpu size={24} /></span>
          <div><h3>{health.data?.ai.status === 'mock' ? 'Mock Provider · 不产生费用' : health.data?.ai.status === 'waiting_configuration' ? '等待云端配置' : '云端已配置，待真实调用验证'}</h3>
            <p>在「偏好设置 → AI 模型」中配置，密钥只保存在本机。</p>
            {health.data && <span className="provider-meta"><Clock size={13} />日报工程默认 {String(health.data.report_schedule.hour).padStart(2, '0')}:{String(health.data.report_schedule.minute).padStart(2, '0')} · {health.data.report_schedule.timezone}</span>}
          </div>
        </div>
      </section>
      <div className="adapter-grid">{adapters.data?.items.map(x => <section className="panel adapter-panel visual-adapter-card" key={x.platform}>
        <div className="section-header"><div className="adapter-head-title"><PlatformIcon platform={x.platform} size={26} /><h2>{platformName(x.platform)}接入能力</h2></div><Badge tone="warning">真实能力待验证</Badge></div>
        <p>{x.message}</p>
        <div className="capability-grid visual-capabilities">{Object.entries(x.capabilities).map(([key, value]) => <div key={key}><span>{({ creator_lookup: '账号信息', list_works: '历史 / 新作列表', work_detail: '作品详情', download_image: '原图获取', temporary_video: '临时视频', authorization: '平台授权', original_link: '来源链接' } as Record<string, string>)[key] ?? key}</span><Badge tone={value === 'not_tested' ? 'subtle' : 'success'}>{value === 'not_tested' ? '未测试' : value}</Badge></div>)}</div>
      </section>)}</div>
    </>}
    {tab === 'alerts' && <section className="panel visual-system-panel">
      <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><AlertCircle size={17} /></span><h2>重要后台通知</h2></div><span className="muted text-sm">仅在系统后台显示</span></div>
      {!alerts.data ? <Skeleton /> : !alerts.data.items.length ? <Empty title="当前没有重要异常">短暂故障恢复后只留日志；严重故障或重试耗尽会在这里提示。</Empty> : <div className="alert-list">{alerts.data.items.map(x => <article className="alert-row visual-alert-row" key={x.id}>
        <span className={`alert-icon${x.resolved_at ? ' is-resolved' : ''}`}><AlertCircle size={17} /></span>
        <div className="alert-main"><div className="alert-head"><Badge tone={x.resolved_at ? 'success' : 'warning'}>{x.resolved_at ? '已解决' : x.read_at ? '已读' : '未读'}</Badge><small>{dateTime(x.created_at)}</small></div><b>{x.message}</b></div>
        <div className="actions">{!x.read_at && <button disabled={busy} className="button small" onClick={() => void mutate(`/system/alerts/${x.id}/read`)}>标记已读</button>}{!x.resolved_at && <button disabled={busy} className="text-button" onClick={() => void mutate(`/system/alerts/${x.id}/read?resolve=true`)}>标记解决</button>}</div>
      </article>)}</div>}
    </section>}
    {tab === 'backup' && <>
      {storage.data && <section className="panel storage-summary visual-storage-card">
        <span className="storage-tile"><HardDrive size={24} /></span>
        <div className="storage-main"><div className="storage-head"><h2>素材存储</h2><b>{bytes(storage.data.free_bytes)} 可用 / {bytes(storage.data.total_bytes)} 总容量</b></div>
          <div className="track"><span style={{ width: `${usedPercent}%` }} /></div>
          <div className="storage-meta"><span>{storage.data.asset_count} 个长期素材</span><span>{bytes(storage.data.permanent_bytes)}</span><span>{storage.data.pending_video_cleanup} 个视频仍在临时区</span></div>
        </div>
      </section>}
      <section className="panel visual-system-panel">
        <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><ShieldCheck size={17} /></span><h2>备份记录</h2></div><button disabled={busy} className="button primary" onClick={async () => { setMessage(''); if (await mutate('/system/backups')) setMessage('已提交到配置的备份目录；结果将在记录中显示。') }}><ShieldCheck size={16} />运行备份</button></div>
        {message && <div className="notice" role="status">{message}</div>}
        <p className="muted backup-note"><InfoTip label="备份说明">第二盘 / NAS 目标使用 BACKUP_DIR 配置；未进行异盘实测时不能算真实备份验收通过。恢复使用 scripts/restore.ps1。</InfoTip><span>备份与恢复说明</span></p>
        {backups.data?.items.length ? <div className="backup-list">{backups.data.items.map(x => <div className="backup-record visual-backup-row" key={x.id}>
          <span className={`backup-icon${x.result === 'success' ? ' is-ok' : ''}`}><ShieldCheck size={16} /></span>
          <span className="backup-time">{dateTime(x.started_at)}</span>
          <Badge tone={x.result === 'success' ? 'success' : 'warning'}>{x.result === 'success' ? '备份成功' : x.result === 'running' ? '运行中' : '备份失败'}</Badge>
          <span className="backup-verify">{x.restore_verified_at ? `恢复已验证 · ${dateTime(x.restore_verified_at)}` : '尚未验证恢复'}</span>
        </div>)}</div> : <Empty title="尚无备份记录">配置独立存储目标后执行备份；本机测试目录只用于恢复验证。</Empty>}
      </section>
    </>}
    {tab === 'keys' && <>
      <section className="panel visual-system-panel">
        <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><KeyRound size={17} /></span><h2>只读 Agent API Key</h2></div></div>
        <p className="muted panel-note">供其他 AI Agent 只读检索；Key 只存哈希，可随时撤销。</p>
        <form className="key-form visual-key-form" onSubmit={async e => { e.preventDefault(); setBusy(true); setError(''); try { const value = await post<{ key: string }>('/system/api-keys', { name: keyName }); setNewKey(value.key); setKeyName(''); keys.reload() } catch (e) { setError((e as Error).message) } finally { setBusy(false) } }}>
          <input aria-label="API Key 名称" placeholder="用途名称，例如个人助手" value={keyName} onChange={e => setKeyName(e.target.value)} required maxLength={100} />
          <button className="button primary" disabled={busy}><Plus size={15} />创建只读 Key</button>
        </form>
        {newKey && <div className="key-result"><b>仅显示一次，请保存到密钥管理器</b><code>{newKey}</code><button className="button small" onClick={() => setNewKey('')}>已保存，隐藏</button></div>}
        {keys.data?.items.length ? <div className="key-list">{keys.data.items.map(x => <div className="key-row visual-key-row" key={x.id}>
          <span className="key-icon"><KeyRound size={16} /></span>
          <div><b>{x.name}</b><small>{dateTime(x.created_at)} · 只读检索</small></div>
          <Badge tone={x.revoked_at ? 'subtle' : 'success'}>{x.revoked_at ? '已撤销' : '有效'}</Badge>
          {!x.revoked_at && <button className="text-button" disabled={busy} onClick={() => void mutate(`/system/api-keys/${x.id}/revoke`)}>撤销</button>}
        </div>)}</div> : <Empty title="还没有 API Key">创建一个只读 Key，供其他 Agent 调用知识检索。</Empty>}
      </section>
      <section className="panel api-example visual-api-panel">
        <div className="panel-heading-with-icon"><span className="panel-icon-tile"><Server size={17} /></span><h3>接入方式</h3></div>
        <div className="api-code-block"><code>Authorization: Bearer YOUR_API_KEY</code><code>GET /api/v1/knowledge/search?q=RAG</code><code>POST /api/v1/knowledge/ask</code><code>POST /api/v1/knowledge/compare</code></div>
        <a className="text-link" href="/api/v1/openapi.json" target="_blank" rel="noreferrer">查看受保护的 OpenAPI 文档<ArrowUpRight size={15} /></a>
      </section>
    </>}
  </div>
}

