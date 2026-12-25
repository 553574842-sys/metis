import { useCallback, useEffect, useRef, useState } from 'react'
import { MetisLogo } from './BrandLogo'
import { ArrowLeft, ArrowUpRight, BookOpen, Check, ChevronRight, Clock3, Inbox, Link as LinkIcon, LogOut, RefreshCw, Send, ShieldCheck, Smartphone } from 'lucide-react'
import { ThemeToggle } from './theme'
import { Link } from 'react-router-dom'
import { api, post, stateName } from './api'
import { Badge, Empty, ErrorBox, Skeleton, SourceLink } from './components'
import { InboxError, inboxApi } from './inboxApi'
import type { InboxDetail, InboxSession, InboxWork } from './inboxApi'
import { splitTitleTags } from './titleTags'
import { Avatar, Cover } from './visual'
import './inbox.css'

const timestamp = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Hong_Kong', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
const when = (value: string) => timestamp.format(new Date(/[Zz]$|[+-]\d{2}:\d{2}$/.test(value) ? value : value + 'Z'))
type DeviceList = { phone_url: string | null; items: { id: string; name: string; created_at: string; expires_at: string; revoked: boolean }[] }

function MobileSetup() {
  const [devices, setDevices] = useState<DeviceList | null>(null)
  const [pairing, setPairing] = useState<{ code: string; expires_at: string; phone_url: string | null } | null>(null)
  const [busy, setBusy] = useState(false), [error, setError] = useState('')
  const refresh = useCallback(async () => {
    try { setDevices(await api<DeviceList>('/inbox/devices')); setError('') }
    catch (e) { setError((e as Error).message) }
  }, [])
  useEffect(() => { void refresh(); const timer = setInterval(() => void refresh(), 10000); return () => clearInterval(timer) }, [refresh])
  return <section className="inbox-setup inbox-zone" role="tabpanel" id="inbox-panel-setup" aria-labelledby="inbox-tab-setup">
    <div className="inbox-zone-head"><span className="inbox-kicker">DEVICE</span><div className="inbox-zone-title"><span className="inbox-step-tile lavender"><Smartphone size={20} /></span><h2>连接你的 iPhone</h2></div></div>
    <p className="inbox-zone-note">同一 Tailscale 账号，完成一次配对。</p>
    <ErrorBox error={error} />
    {devices?.phone_url ? <div className="inbox-phone-address"><span>在 iPhone 的 Safari 打开</span><a href={devices.phone_url} target="_blank" rel="noreferrer">{devices.phone_url}<ArrowUpRight size={15} /></a></div>
      : <div className="notice">手机访问地址尚未就绪。电脑登录 Tailscale 并启用私有连接后，这里会显示地址。</div>}
    <button className="button" disabled={busy || !devices?.phone_url} onClick={async () => {
      setBusy(true); setError('')
      try { setPairing(await post('/inbox/pairings')) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
    }}>{busy ? '正在生成…' : pairing ? '生成新配对码' : '生成一次性配对码'}</button>
    {pairing && <div className="inbox-pair-code" role="status"><span>在手机输入这 8 位数字</span><strong>{pairing.code.slice(0, 4)} {pairing.code.slice(4)}</strong><small>有效至 {when(pairing.expires_at)}，使用一次后失效。</small></div>}
    <div className="inbox-meta-tags"><span className="inbox-chip lavender"><Smartphone size={13} />手机免密</span><span className="inbox-chip mint"><Clock3 size={13} />90 天有效</span></div>
    {!!devices?.items.length && <div className="inbox-devices"><h3>已配对设备</h3>{devices.items.map(device => <div key={device.id}>
      <span><b>{device.name}</b><small>{device.revoked ? '已撤销' : `有效至 ${when(device.expires_at)}`}</small></span>
      {!device.revoked && <button className="text-button" disabled={busy} onClick={async () => {
        setBusy(true); try { await post(`/inbox/devices/${device.id}/revoke`); await refresh() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
      }}>撤销配对</button>}</div>)}</div>}
  </section>
}

function InboxWorkRow({ work, onOpen }: { work: InboxWork; onOpen: () => void }) {
  const { text, tags } = splitTitleTags(work.title)
  return <button className="inbox-work-row" onClick={onOpen}>
    <span className="inbox-work-thumb" aria-hidden="true"><Cover title={work.title} contentType="video" size="thumb" /></span>
    <span className="inbox-work-main"><span className="inbox-work-title">{text}</span>{tags.length > 0 && <span className="title-tags inbox-hash-tags">{tags.map((tag, index) => <span className="title-tag" key={tag + index}>{tag}</span>)}</span>}<span className="inbox-row-tags"><span className="inbox-work-creator">{work.creator}</span><span className="inbox-chip subtle"><Clock3 size={12} />{when(work.submitted_at)}</span></span></span>
    <span className="inbox-work-side"><span className={`inbox-chip ${work.knowledge_done ? 'mint' : work.error ? 'amber' : 'sky'}`}>{work.knowledge_done ? `${work.knowledge_count} 条知识` : work.stage}</span><ChevronRight size={18} /></span>
  </button>
}

function Steps({ work }: { work: InboxWork }) {
  const steps = [
    { label: '获取素材', done: work.capture_done },
    { label: '知识入库', done: work.knowledge_done },
  ]
  return <ol className="inbox-steps" aria-label="学习阶段">{steps.map((step, index) => <li key={step.label} className={step.done ? 'done' : ''}>
    <span>{step.done ? <Check size={13} /> : index + 1}</span>{step.label}</li>)}</ol>
}

export function InboxPage({ embedded = false }: { embedded?: boolean } = {}) {
  const [session, setSession] = useState<InboxSession | null>(null), [loading, setLoading] = useState(true)
  const [error, setError] = useState(''), [pairError, setPairError] = useState(''), [code, setCode] = useState('')
  const [busy, setBusy] = useState(false), [text, setText] = useState(''), [message, setMessage] = useState('')
  const [tab, setTab] = useState<'submit' | 'learning' | 'setup'>('submit')
  const [data, setData] = useState<{ items: InboxWork[]; total: number; offset: number } | null>(null)
  const [offset, setOffset] = useState(0), [selected, setSelected] = useState(''), [detail, setDetail] = useState<InboxDetail | null>(null)
  const [refreshing, setRefreshing] = useState(false), [updated, setUpdated] = useState('')
  const requestVersion = useRef(0)

  useEffect(() => {
    let active = true
    async function enter() {
      try {
        let profile: InboxSession
        try { profile = await inboxApi<InboxSession>('/me') }
        catch (e) {
          if (!['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)) throw e
          await post('/auth/local'); profile = await inboxApi<InboxSession>('/me')
        }
        if (active) setSession(profile)
      } catch (e) { if (active && (!(e instanceof InboxError) || e.status !== 401)) setError((e as Error).message) }
      finally { if (active) setLoading(false) }
    }
    void enter()
    const previousTitle = document.title
    document.title = '学习收件箱 · Metis'
    const manifest = document.createElement('link'); manifest.rel = 'manifest'; manifest.href = new URL('./inbox.webmanifest?no-inline', import.meta.url).href
    document.head.appendChild(manifest)
    const meta = document.createElement('meta'); meta.name = 'apple-mobile-web-app-capable'; meta.content = 'yes'; document.head.appendChild(meta)
    return () => { active = false; manifest.remove(); meta.remove(); document.title = previousTitle }
  }, [])

  const refresh = useCallback(async () => {
    if (!session) return
    const version = ++requestVersion.current
    setRefreshing(true)
    try {
      const [list, work] = await Promise.all([
        inboxApi<{ items: InboxWork[]; total: number; offset: number }>(`/submissions?offset=${offset}`),
        selected ? inboxApi<InboxDetail>('/submissions/' + selected) : Promise.resolve(null),
      ])
      if (version !== requestVersion.current) return
      setData(list); setDetail(work); setError(''); setUpdated(new Date().toISOString())
    } catch (e) {
      if (version !== requestVersion.current) return
      if (e instanceof InboxError && e.status === 401) { setSession(null); setData(null); setDetail(null); setSelected(''); setError('配对已失效，请重新连接。') }
      else setError((e as Error).message)
    } finally { if (version === requestVersion.current) setRefreshing(false) }
  }, [session, offset, selected])
  useEffect(() => {
    if (!session) return
    const visible = () => { if (!document.hidden) void refresh() }
    void refresh(); const timer = setInterval(visible, 5000)
    document.addEventListener('visibilitychange', visible)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', visible); requestVersion.current++ }
  }, [session, refresh])

  async function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setMessage(''); setError('')
    try {
      const result = await inboxApi<{ work_id: string; existing: boolean }>('/submissions', { share_text: text })
      setText(''); setOffset(0); setSelected(result.work_id); setDetail(null); setTab('learning')
      setMessage(result.existing ? '这条作品已有记录，已为你打开。没有重复解析。' : '链接已收下，电脑会自动处理。')
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  const connection = <span className="inbox-connection"><span className={session ? 'online-dot' : 'inbox-dot-off'} />{session ? session.local ? '本机后台' : `${session.name}已连接` : '首次连接'}</span>
  return <div className={embedded ? 'inbox-page visual-page' : 'inbox-shell'}>
    {!embedded && <header className="inbox-header"><div className="inbox-brand"><span className="brand-stack"><MetisLogo markHeight={22} /><small>随手收藏，留下知识</small></span></div>
    <div className="inbox-header-actions">
      {session?.local ? <Link to="/learning" className="text-link">电脑工作台<ArrowUpRight size={14} /></Link> : session && <button className="icon-button" aria-label="断开手机配对" onClick={async () => {
        try { await inboxApi('/disconnect', {}); setSession(null); setData(null); setSelected(''); setDetail(null); setMessage(''); setCode('') } catch (e) { setError((e as Error).message) }
      }}><LogOut size={18} /></button>}
      <ThemeToggle />
    </div></header>}
    <main className="inbox-main">{embedded ? <div className="page-title inbox-title"><div className="page-title-copy"><h1>学习收件箱</h1></div>{connection}</div> : <div className="inbox-intro">{connection}<h1>学习收件箱</h1></div>}
      <ErrorBox error={error} />
      {loading ? <Skeleton /> : !session ? <section className="inbox-pair-panel inbox-zone">
        <div className="inbox-zone-head"><span className="inbox-kicker">PAIR</span><div className="inbox-zone-title"><span className="inbox-step-tile coral"><ShieldCheck size={20} /></span><h2>连接这台 iPhone</h2></div></div>
        <form onSubmit={async e => {
          e.preventDefault(); setBusy(true); setPairError('')
          try { setSession(await inboxApi<InboxSession>('/pair', { code, name: '我的 iPhone' })); setCode(''); setError('') }
          catch (e) { setPairError((e as Error).message) } finally { setBusy(false) }
        }}><label htmlFor="inbox-code">8 位配对码</label><input id="inbox-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{8}" minLength={8} maxLength={8} required value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 8))} placeholder="输入 8 位数字" />
          <ErrorBox error={pairError} /><button className="button primary" disabled={busy || code.length !== 8}>{busy ? '正在连接…' : '配对并进入'}<ArrowUpRight size={16} /></button></form>
        <div className="inbox-meta-tags"><span className="inbox-chip mint"><ShieldCheck size={13} />保持 Tailscale 连接</span><span className="inbox-chip subtle">电脑端可撤销</span></div></section> : <>
        <div className="inbox-tabs" role="tablist" aria-label="收件箱内容">{([['submit', '提交链接'], ['learning', '我的学习'], ...(session.local ? [['setup', '连接 iPhone']] : [])] as const).map(([id, label]) =>
          <button key={id} role="tab" id={`inbox-tab-${id}`} aria-controls={`inbox-panel-${id}`} aria-selected={tab === id} onClick={() => { setTab(id as typeof tab); setMessage('') }}>{label}{id === 'learning' && data ? <span className="inbox-tab-count">{data.total}</span> : null}</button>)}</div>
        {message && <div className="inbox-success" role="status"><Check size={17} />{message}</div>}
        {tab === 'submit' && <>
          <div className="inbox-submit-grid">
            <section className="inbox-compose inbox-zone" role="tabpanel" id="inbox-panel-submit" aria-labelledby="inbox-tab-submit">
              <div className="inbox-zone-head"><span className="inbox-kicker">SUBMIT</span><div className="inbox-zone-title"><span className="inbox-step-tile coral"><LinkIcon size={20} /></span><h2>把链接交给电脑</h2><span className="inbox-chip peach">链接 / 分享文案</span></div></div>
              <form onSubmit={submit}><label htmlFor="inbox-share">抖音链接或分享文案</label><textarea id="inbox-share" rows={5} maxLength={8000} required value={text} onChange={e => setText(e.target.value)} placeholder="粘贴抖音链接或分享文案…" />
                <button className="button primary inbox-send" disabled={busy || !text.trim()}><Send size={17} />{busy ? '正在提交…' : '发送并开始学习'}</button></form>
              <div className="inbox-meta-tags"><span className="inbox-chip peach"><Inbox size={13} />仅处理提交作品</span><span className="inbox-chip mint"><Clock3 size={13} />电脑保持在线</span><span className="inbox-chip lavender"><RefreshCw size={13} />MiniMax 解析</span></div>
            </section>
            <aside className="inbox-side">
              <section className="inbox-zone inbox-pipeline-card">
                <div className="inbox-zone-head"><span className="inbox-kicker">PIPELINE</span><h2>后台流程</h2></div>
                <ol className="inbox-pipeline">
                  <li><span className="inbox-step-tile coral"><Inbox size={18} /></span><b>收下链接</b><span className="inbox-chip subtle">01</span></li>
                  <li><span className="inbox-step-tile amber"><RefreshCw size={18} /></span><b>后台解析</b><span className="inbox-chip subtle">02</span></li>
                  <li><span className="inbox-step-tile mint"><BookOpen size={18} /></span><b>留下知识</b><span className="inbox-chip subtle">03</span></li>
                </ol>
              </section>
              <section className="inbox-zone inbox-tip-card">
                <span className="inbox-kicker">IPHONE</span>
                <details className="inbox-iphone-help"><summary>添加到主屏幕</summary><p>在 Safari 打开此页，点分享，再选「添加到主屏幕」。</p></details>
              </section>
            </aside>
          </div>
          <section className="inbox-zone inbox-recent" aria-label="最近提交">
            <div className="section-header">
              <h2>最近提交{data && <span className="muted">{data.total}</span>}</h2>
              {data && data.total > 0 && <button type="button" className="text-button" onClick={() => setTab('learning')}>查看全部<ArrowUpRight size={14} /></button>}
            </div>
            {!data ? <Skeleton /> : !data.items.length ? <Empty title="还没有提交记录">从上方粘贴第一条抖音链接，或到「我的学习」查看全部。</Empty> : <div className="inbox-recent-list">{data.items.slice(0, 5).map(work => <InboxWorkRow key={work.submission_id} work={work} onOpen={() => { setSelected(work.id); setDetail(null); setTab('learning') }} />)}</div>}
          </section>
        </>}
        {tab === 'setup' && session.local && <MobileSetup />}
        {tab === 'learning' && <section className="inbox-learning" role="tabpanel" id="inbox-panel-learning" aria-labelledby="inbox-tab-learning">
          <div className="inbox-list-heading"><div className="inbox-zone-title"><span className="inbox-kicker">MY LEARNING</span><h2>{selected ? '这条作品的学习情况' : '已提交的作品'}</h2></div><div className="inbox-list-tools">{updated && <span className="inbox-chip subtle"><Clock3 size={12} />{when(updated)} 更新</span>}<button className="icon-button" onClick={() => void refresh()} disabled={refreshing} aria-label="刷新学习记录"><RefreshCw size={18} className={refreshing ? 'inbox-spinning' : ''} /></button></div></div>
          {selected ? <><button className="text-button inbox-back" onClick={() => { setSelected(''); setDetail(null) }}><ArrowLeft size={15} />返回作品列表</button>{!detail ? <Skeleton /> : <article className="inbox-detail inbox-zone">
            <div className="inbox-detail-hero" aria-hidden="true"><Cover title={detail.title} contentType="video" size="card" /></div>
            <div className="inbox-detail-head"><div className="inbox-detail-tags"><span className="inbox-detail-creator"><span aria-hidden="true"><Avatar name={detail.creator} size={22} /></span>{detail.creator}</span><Badge tone={detail.knowledge_done ? 'success' : detail.error ? 'warning' : ''}>{stateName[detail.state] ?? detail.state}</Badge></div>
              <h3>{splitTitleTags(detail.title).text}</h3>{splitTitleTags(detail.title).tags.length > 0 && <span className="title-tags">{splitTitleTags(detail.title).tags.map((tag, index) => <span className="title-tag" key={tag + index}>{tag}</span>)}</span>}<SourceLink url={detail.source_url} /></div>
            <div className="inbox-detail-status"><p className="inbox-stage"><Clock3 size={16} />{detail.stage}</p><Steps work={detail} /></div>
            {detail.error && <ErrorBox error={detail.error} />}{detail.next_retry_at && <span className="inbox-chip subtle">下次重试 {when(detail.next_retry_at)}</span>}
            <div className="inbox-knowledge-heading"><span className="inbox-step-tile mint"><BookOpen size={18} /></span><div><span className="inbox-kicker">KNOWLEDGE</span><h2>已学到的知识</h2></div><span className="inbox-chip subtle">{detail.knowledge.length} 条</span></div>
            {detail.knowledge.length ? detail.knowledge.map(item => <article className="inbox-knowledge" key={item.id}><span className={`inbox-chip ${item.claim_kind === 'inference' ? 'lavender' : 'mint'}`}>{item.claim_kind === 'inference' ? 'AI 推论' : '原文观点'}</span><h3>{item.title}</h3><p>{item.summary}</p><details><summary>查看原文依据</summary><blockquote>{item.evidence}</blockquote></details></article>)
              : <Empty title={detail.error ? '学习暂未完成' : '等待知识入库'}>处理完成后，知识会自动出现在这里。</Empty>}
          </article>}</> : !data ? <Skeleton /> : !data.items.length ? <Empty title="还没有提交作品">先复制一条抖音链接，回到“提交链接”发送。</Empty> : <><div className="inbox-work-list">{data.items.map(work => <InboxWorkRow key={work.submission_id} work={work} onOpen={() => { setSelected(work.id); setDetail(null) }} />)}</div>
            <div className="inbox-pagination"><button className="button small" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 20))}>上一页</button><span className="inbox-chip subtle">共 {data.total} 条</span><button className="button small" disabled={offset + 20 >= data.total} onClick={() => setOffset(offset + 20)}>下一页</button></div></>}
        </section>}
      </>}
    </main></div>
}
