import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, ChevronDown, Copy, Download, Play, Search } from 'lucide-react'
import { api, apiResponse, platformName, post } from './api'
import type { VideoSkill, SkillReview, SkillTrial } from './api'
import { Empty, ErrorBox, Skeleton } from './components'
import { useData } from './hooks'
import { pageNumber, usePageQuery } from './navigation'

type Library = { total: number; items: VideoSkill[]; tags: { label: string; count: number }[] }
const pageSize = 18

const reviewLabels: Record<string,string> = {
  knowledge:'仅保留知识', wait:'待补充素材', create:'已生成 Skill', combined:'已合并',
  invalid:'依据不足', duplicate:'已有相同 Skill', supplement:'可补充已有 Skill', upgrade:'可更新已有 Skill'
}

function TextTrial({ base, reload, last }: { base:string; reload:()=>void; last?:SkillTrial['report'] }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<SkillTrial>()
  const [message, setMessage] = useState('')
  async function test(){
    setBusy(true)
    setMessage('')
    try{
      setResult(await post<SkillTrial>(base+'/evaluate',{text}))
      reload()
    } catch(e){setMessage((e as Error).message)}
    finally{setBusy(false)}
  }
  return <div className="skill-check">
    <textarea value={text} maxLength={3500} onChange={e=>setText(e.target.value)}
      aria-label="试跑素材" placeholder="输入任务和素材，留空自动出题" />
    <div className="skill-submit">
      <button className="button primary small" disabled={busy} onClick={test}>{busy ? '试用中…' : '开始对照'}</button>
      <small>将更新验证状态</small>
    </div>
    {message && <p role="alert">{message}</p>}
    {result ? <div className="skill-sections" aria-live="polite">
      <div><h4>{result.report.label || (result.report.passed ? '已通过' : '未通过')}</h4><p>{result.report.verdict.reason}</p></div>
      <details><summary>本次输入</summary><pre>{result.request}</pre></details>
      <div><h4>使用 Skill</h4><pre>{result.output || '未生成结果'}</pre></div>
      <details><summary>不使用 Skill</summary><pre>{result.baseline || '无对照结果'}</pre></details>
    </div> : last && <details><summary>上次试用</summary><p>{last.label}</p><p>{last.verdict.reason}</p></details>}
  </div>
}

function SkillCard({ skill, reload, inWork = false }: { skill: VideoSkill; reload: () => void; inWork?: boolean }) {
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const [panel, setPanel] = useState<'trial' | 'guide' | null>(null)
  const { procedure: p } = skill
  const zoom = p?.executor === 'zoom_sequence'
  const base = '/skills/' + encodeURIComponent(skill.id)
  async function copy() {
    try {
      const data = await api<{instructions: string}>(base)
      await navigator.clipboard.writeText(data.instructions)
      setMessage(zoom ? '已复制说明，脚本请下载技能包。' : '已复制说明')
    } catch { setMessage('复制失败，请下载技能包。') }
  }
  async function render(files: File[]) {
    if (!files.length) return
    if (files.length < 2 || files.length > 24) return setMessage('请选择 2–24 张连续扩图。')
    const body = new FormData()
    files.sort((a,b) => a.name.localeCompare(b.name, 'zh', { numeric: true }))
    files.forEach(f => body.append('pictures', f))
    setBusy(true)
    setMessage('正在校验并渲染 ' + files.length + ' 张图片…')
    try {
      const response = await apiResponse(base + '/render', {method: 'POST', body})
      const url = URL.createObjectURL(await response.blob())
      const a = document.createElement('a')
      a.href = url
      a.download = 'infinite-zoom.mp4'
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 60000)
      setMessage('已开始下载视频。')
      reload()
    } catch (e) { setMessage((e as Error).message) }
    finally { setBusy(false) }
  }
  const status = { verified: '已验证', pending: '待验证', unsupported: '待接入工具', reference: '方法摘录' }[skill.status]
  const evidence = [...new Map(skill.evidence.map(e => [e.quote, e])).values()]
  const source = [platformName(skill.platform), skill.creator, skill.work_title].filter(Boolean).join(' · ')
  const expanded = panel === 'guide'
  const trial = panel === 'trial'
  const tags = expanded ? skill.tags : skill.tags.slice(0, 2)
  return <article className="skill-card" data-open={!!panel}>
    <div className="skill-intro">
      <h3 title={skill.title}>{skill.title}</h3>
      {skill.summary !== skill.title && <p className="skill-synopsis">{skill.summary}</p>}
    </div>
    {(inWork || tags.length > 0 || skill.status === 'unsupported') && <div className="skill-labels">
      {(inWork || skill.status === 'unsupported') && <small>{status}</small>}
      {tags.map(tag => <span key={tag}>{tag}</span>)}
    </div>}
    <div className="skill-actions">
      {p?.executor === 'reasoning' && <button type="button" className="skill-run" aria-expanded={trial}
        onClick={() => setPanel(trial ? null : 'trial')}><Play size={14}/>试用</button>}
      {zoom && <>
        <input type="file" multiple accept="image/png,image/jpeg,image/webp" ref={picker} hidden onChange={e => {
          const files = Array.from(e.target.files || [])
          e.target.value = ''
          void render(files)
        }}/>
        <button type="button" className="skill-run" disabled={busy} onClick={() => picker.current?.click()}>{busy ? '生成中…' : '生成视频'}</button>
      </>}
      <button type="button" className="skill-toggle" onClick={() => setPanel(expanded ? null : 'guide')}
        aria-expanded={expanded}>{p ? '步骤' : '查看原文'}<ChevronDown size={16}/></button>
      <div className="skill-tools">
        {p && p.executor !== 'external' && <>
          <button type="button" aria-label="复制说明" title="复制说明" onClick={copy}><Copy size={16}/></button>
          <a href={'/api/v1' + base + '/package'} download aria-label="下载技能包" title="下载技能包"><Download size={16}/></a>
        </>}
        {!inWork && <Link title={source} aria-label={'查看来源：' + source}
          to={'/works?work=' + encodeURIComponent(skill.work_id) + (p ? '&work_tab=skills&skill_id=' + encodeURIComponent(skill.id) : '')}>
          <ArrowUpRight size={17}/>
        </Link>}
      </div>
    </div>
    {zoom && <small>选 2–24 张图片，按由近到远的顺序编号。</small>}
    {message && <p role="status">{message}</p>}
    {p?.executor === 'reasoning' && <div className="skill-trial" hidden={!trial}>
      <TextTrial base={base} reload={reload} last={p.last_evaluation}/>
    </div>}
    {expanded && <div className="skill-sections">
      {p && <>
        <div><h4>需要准备</h4><p>{p.inputs}</p></div>
        <div><h4>输出</h4><p>{p.deliverable}</p></div>
        <ol>{skill.steps.map((step, i) => <li key={i} title={skill.evidence.find(e => e.id === p.step_sources[i])?.quote}>{step}</li>)}</ol>
      </>}
      {evidence.length > 0 && <details open={!p}>
        <summary>原文依据</summary>
        {evidence.map(item => <blockquote key={item.id}>{item.quote}</blockquote>)}
      </details>}
      {!inWork && <small>{source}</small>}
    </div>}
  </article>
}

export function VideoSkills({ items, analyzed, workId, reload, review }: { review?: SkillReview | null; items: VideoSkill[]; analyzed: boolean; workId: string; reload: () => void }) {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function extract() {
    setBusy(true)
    setMessage('')
    try {
      const result = await post<{added: string[]; review:SkillReview}>('/works/' + workId + '/skills')
      if (result.added.length) setMessage('已生成 ' + result.added.length + ' 个 Skill')
      reload()
    } catch (e) { setMessage((e as Error).message) }
    finally { setBusy(false) }
  }
  const [params] = usePageQuery()
  const first = params.get('skill_id')
  const section = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!first) return
    const frame = requestAnimationFrame(() => section.current?.scrollIntoView?.({ block: 'start' }))
    return () => cancelAnimationFrame(frame)
  }, [first])
  const ordered = first ? [...items.filter(s => s.id === first), ...items.filter(s => s.id !== first)] : items
  return <section ref={section} aria-label="本视频的 Skill" className="detail-content visual-detail-content video-skills">
    <Link to="/knowledge?tab=skills" className="text-link">查看全部 Skill <ArrowUpRight size={14} /></Link>
    {ordered.length ? ordered.map(skill => <SkillCard key={skill.id} skill={skill} reload={reload} inWork />) :
      <div className="skill-empty">
        <p>{review ? reviewLabels[review.action] || '暂无 Skill' : analyzed ? '尚未评估' : '等待视频分析'}</p>
        {review?.target_title && <span>{review.target_title}</span>}
      </div>}
    {analyzed && (!review || ['wait','invalid'].includes(review.action)) &&
      <div><button className="button small" disabled={busy} onClick={extract}>{busy ? '评估中…' : review ? '重新评估' : '评估 Skill'}</button></div>}
    {message && !busy && <p role="status">{message}</p>}
  </section>
}

export function SkillLibrary() {
  const [params, update] = usePageQuery()
  const q = params.get('skill_q') || '', tag = params.get('skill_tag') || ''
  const offset = pageNumber(params.get('skill_offset'))
  const [text, setText] = useState(q)
  useEffect(() => { setText(q) }, [q])
  const views = { verified: '已验证', pending: '待验证', reference: '方法摘录' }
  const requested = params.get('skill_view')
  const view = requested === 'pending' || requested === 'reference' ? requested : 'verified'
  const path = '/skills?' + new URLSearchParams({ q, tag, view, offset: String(offset), limit: String(pageSize) })
  const { data, error, reload } = useData<Library>(path, 30000, true, false)
  const filtered = !!(q || tag || offset)
  return <section className="skill-library" aria-label="Skill 库">
    <div className="skill-controls">
      <nav className="skill-views" aria-label="技能状态">
        {Object.entries(views).map(([key,label]) => <button key={key} type="button" aria-pressed={view === key}
          onClick={() => update({ skill_view: key, skill_tag: null, skill_offset: null })}>{label}</button>)}
      </nav>
      <div className="skill-bar">
        <form className="skill-find" role="search" onSubmit={event => {
          event.preventDefault()
          if (text.trim() === q && !offset) reload()
          else update({ skill_q: text.trim(), skill_offset: null })
        }}>
          <Search size={17} aria-hidden="true" />
          <input type="search" value={text} aria-label="搜索 Skill" maxLength={200} placeholder="搜索 Skill" onChange={e => setText(e.target.value)} />
          <button className="button primary small" type="submit">搜索</button>
        </form>
        <select aria-label="功能标签" value={tag} onChange={e => update({ skill_tag: e.target.value, skill_offset: null })}>
          <option value="">全部标签</option>
          {tag && !data?.tags.some(t => t.label === tag) && <option value={tag}>{tag}</option>}
          {data?.tags.map(t => <option key={t.label} value={t.label}>{t.label}（{t.count}）</option>)}
        </select>
        {filtered && <button type="button" className="text-link" onClick={() => {
          setText(''); update({ skill_q: null, skill_tag: null, skill_offset: null })
        }}>清除筛选</button>}
      </div>
    </div>
    <ErrorBox error={error} />
    {!data ? !error && <Skeleton /> : data.items.length ? <>
      <div className="skill-grid">{data.items.map(skill => <SkillCard key={skill.id} skill={skill} reload={reload} />)}</div>
      {(offset > 0 || data.total > pageSize) && <nav className="pagination" aria-label="Skill 分页">
        <span>{offset + 1}–{offset + data.items.length} / {data.total}</span>
        <button className="button small" disabled={!offset} onClick={() => update({skill_offset: Math.max(0, offset - pageSize)})}>上一页</button>
        <button className="button small" disabled={offset + data.items.length >= data.total} onClick={() => update({skill_offset: offset + pageSize})}>下一页</button>
      </nav>}
    </> : filtered ? <Empty title="没有匹配的 Skill" /> :
      <Empty title={view === 'reference' ? '暂无方法摘录' : '暂无' + views[view] + '的 Skill'}>
        {view === 'verified' && <button className="text-link" onClick={() => update({ skill_view:'pending' })}>查看待验证</button>}
      </Empty>}
  </section>
}
