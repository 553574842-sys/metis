import { useState } from 'react'
import { ChevronDown, Clapperboard, Copy, Flame, Lightbulb, Smile, Sparkles, Tag, Timer } from 'lucide-react'
import { post } from './api'
import { useData } from './hooks'
import { ErrorBox, Status } from './components'
import { InfoTip, PlatformIcon } from './visual'

type Adaptation = { xiaohongshu: { title: string; hook: string; body_tip: string; hashtags: string[] }; shipinhao: { hook: string; spoken_opening: string; caption_tip: string } }
type Rewrite = { angle: string; hook_example: string; suitable_platforms: string[]; adaptations: Adaptation }
type Output = {
  hook: { hook_type: string; hook_text: string; strength: number; why_it_works: string; optimization: string }
  script_structure: { section: string; time_estimate: string; content: string; role: string; retention_note: string }[]
  style_tags: { presentation: string[]; content_type: string[]; emotion: string[] }
  viral_reasons: { reason: string; evidence: string }[]
  rewrite_directions: Rewrite[]
  limitations: string[]
  full_text?: string
  full_text_label?: string
  full_text_kind?: string
}
type HookLab = { id: string; status: string; provider: string; model: string; error: string | null; source_stale: boolean; output: Output }
type Response = { enabled: boolean; supported: boolean; hook_lab: HookLab | null }

const hookTypes: Record<string, string> = { curiosity_gap: '好奇心缺口', shocking_stat: '震惊数据', bold_claim: '大胆断言', question: '提问', visual_hook: '视觉钩子', pattern_interrupt: '反常规打断', other: '其他' }
const roles: Record<string, string> = { hook: '钩子', problem: '问题 / 背景', solution: '方案 / 揭示', proof: '证明 / 例子', cta: '行动引导', other: '其他' }
const presentations: Record<string, string> = { talking_head: '口播出镜', voiceover: '旁白配音', text_on_screen: '屏幕文字', skit: '情景剧', montage: '混剪', screencast: '录屏', interview: '访谈', image_text: '图文笔记', other: '其他' }
const contentTypes: Record<string, string> = { educational: '知识科普', entertainment: '娱乐', storytelling: '讲故事', review: '测评', tutorial: '教程', hot_take: '观点评论', news: '资讯', other: '其他' }

function spanWeight(time: string) {
  const numbers = (time.match(/\d+(?:\.\d+)?/g) ?? []).map(Number)
  if (numbers.length >= 2) return Math.max(1, numbers[1] - numbers[0])
  if (numbers.length === 1) return Math.max(1, numbers[0])
  return 10
}

export function HookLabPanel({ workId, onChange }: { workId: string; onChange?: () => void }) {
  const result = useData<Response>(`/works/${workId}/hook-lab`, 8000)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const item = result.data?.hook_lab
  const active = ['queued', 'running', 'waiting'].includes(item?.status ?? '')
  async function start() {
    setBusy(true); setError('')
    try { await post(`/works/${workId}/hook-lab`); result.reload(); onChange?.() }
    catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  const output = item?.status === 'completed' ? item.output : null
  const canStart = Boolean(result.data?.enabled && result.data?.supported) && !active
  const strength = output ? Math.max(0, Math.min(5, output.hook.strength)) : 0
  return <section className="reflection-panel hook-lab-panel" aria-label="爆款拆解">
    <div className="section-header hook-panel-head"><h3><span className="hook-panel-icon"><Flame size={16} /></span>爆款拆解</h3>
      <div className="hook-panel-actions">
        <InfoTip label="拆解说明">使用已配置 AI 的文字模型，会增加文字分析调用。未采集播放、点赞、评论、转发数据，不计算互动率；以下为内容结构层面的拆解与推论。</InfoTip>
        {item && <Status value={item.status} />}
        {item && output && <span className="hook-provider-chip" title={`${item.provider}${item.model ? ' · ' + item.model : ''}`}>{item.provider === 'mock' ? 'Mock' : 'AI'}</span>}
        {canStart && <button className="button small primary" disabled={busy} onClick={() => void start()}>{busy ? '正在排队…' : item?.source_stale ? '按当前解析重新拆解' : item ? '重新拆解' : '开始爆款拆解'}</button>}
      </div>
    </div>
    <ErrorBox error={error || result.error} />
    {result.data && !result.data.enabled && <p className="muted text-sm">爆款拆解尚未启用（HOOK_LAB_ENABLED=false）。</p>}
    {result.data && !result.data.supported && <p className="muted text-sm">先完成作品解析，再进行爆款拆解。</p>}
    {item && item.status !== 'completed' && !active && item.error && <p role="status" className="muted text-sm">{item.error}</p>}
    {item?.source_stale && <p className="notice">以下结果基于旧解析版本，可点击“按当前解析重新拆解”。</p>}
    {output && <>
      <article className="knowledge-detail hook-card">
        <div className="hook-card-head">
          <h4>Hook 分析</h4>
          <span className="hook-strength-label">{hookTypes[output.hook.hook_type] ?? output.hook.hook_type} · 强度 {output.hook.strength}/5</span>
          <span className="hook-gauge" aria-hidden="true">{[1, 2, 3, 4, 5].map(level => <i key={level} className={level <= strength ? 'is-on' : ''} />)}</span>
        </div>
        <blockquote className="hook-quote">{output.hook.hook_text}</blockquote>
        <div className="hook-insights">
          <div className="hook-insight"><span className="insight-icon is-why"><Lightbulb size={16} /></span><div><small>为什么能让人停下来</small><p>{output.hook.why_it_works}</p></div></div>
          <div className="hook-insight"><span className="insight-icon is-tip"><Sparkles size={16} /></span><div><small>可优化空间</small><p>{output.hook.optimization}</p></div></div>
        </div>
      </article>

      <div className="analysis-section hook-structure">
        <h4>脚本结构</h4>
        <div className="script-track" role="list" aria-label="脚本分段">
          {output.script_structure.map((section, index) => <div className={`script-seg role-${section.role}`} role="listitem" key={index}
            style={{ flexGrow: spanWeight(section.time_estimate), flexBasis: 0 }} title={`${section.section} · ${section.time_estimate}`}>
            <span className="script-seg-fill" />
          </div>)}
        </div>
        <div className="script-cards">
          {output.script_structure.map((section, index) => <article className={`script-card role-${section.role}`} key={index}>
            <div className="script-card-head"><span className="script-role-dot" /><b>{section.section}</b>
              <span className="script-role">{roles[section.role] ?? section.role}</span><small>{section.time_estimate}</small>
              {section.retention_note && <span className="script-note" role="img" aria-label={`节奏提示：${section.retention_note}`} title={section.retention_note}><Timer size={12} /></span>}
            </div>
            <p>{section.content}</p>
          </article>)}
        </div>
      </div>

      <div className="analysis-section hook-tags">
        <div className="tag-row" title="呈现方式"><span className="tag-row-icon"><Clapperboard size={15} /></span>{output.style_tags.presentation.map(x => <span className="visual-chip" key={x}>{presentations[x] ?? x}</span>)}</div>
        <div className="tag-row" title="内容类型"><span className="tag-row-icon"><Tag size={15} /></span>{output.style_tags.content_type.map(x => <span className="visual-chip" key={x}>{contentTypes[x] ?? x}</span>)}</div>
        <div className="tag-row" title="情绪基调"><span className="tag-row-icon"><Smile size={15} /></span>{output.style_tags.emotion.map(x => <span className="visual-chip is-soft" key={x}>{x}</span>)}</div>
      </div>

      <div className="analysis-section hook-reasons">
        <h4>为什么能爆</h4>
        <div className="reason-grid">{output.viral_reasons.map((reason, index) => <article className="reason-card" key={index}>
          <span className="reason-index">{String(index + 1).padStart(2, '0')}</span>
          <div><b>{reason.reason}</b>{reason.evidence && <p>{reason.evidence}</p>}</div>
        </article>)}</div>
      </div>

      <div className="analysis-section hook-rewrites">
        <h4>改写方向</h4>
        <div className="rewrite-list">{output.rewrite_directions.map((direction, index) => <details className="hook-rewrite" key={index} open={index === 0}>
          <summary>
            <span className="rewrite-angle"><span className="rewrite-index">{index + 1}</span><b>{direction.angle}</b></span>
            <span className="rewrite-platforms">{direction.suitable_platforms.map(p => <PlatformIcon key={p} platform={p} size={18} />)}</span>
            <ChevronDown className="rewrite-chevron" size={16} aria-hidden="true" />
          </summary>
          <div className="rewrite-body">
            <blockquote className="rewrite-example">{direction.hook_example}</blockquote>
            <div className="hook-platforms">
              <section className="hook-platform is-xhs">
                <h5><PlatformIcon platform="xiaohongshu" size={20} /><span>小红书</span></h5>
                <div className="platform-field"><small>标题</small><p className="rewrite-title">{direction.adaptations.xiaohongshu.title}</p></div>
                <div className="platform-field"><small>开头钩子</small><p>{direction.adaptations.xiaohongshu.hook}</p></div>
                <div className="platform-field"><small>正文建议</small><p>{direction.adaptations.xiaohongshu.body_tip}</p></div>
                {direction.adaptations.xiaohongshu.hashtags.length > 0 && <div className="platform-tags">{direction.adaptations.xiaohongshu.hashtags.map(tag => <span key={tag}>{tag}</span>)}</div>}
              </section>
              <section className="hook-platform is-shipinhao">
                <h5><PlatformIcon platform="shipinhao" size={20} /><span>视频号</span></h5>
                <div className="platform-field"><small>开头钩子</small><p>{direction.adaptations.shipinhao.hook}</p></div>
                <div className="platform-field"><small>口播开场</small><p>{direction.adaptations.shipinhao.spoken_opening}</p></div>
                <div className="platform-field"><small>字幕 / 配文</small><p>{direction.adaptations.shipinhao.caption_tip}</p></div>
              </section>
            </div>
          </div>
        </details>)}</div>
      </div>

      {output.full_text ? <details className="knowledge-detail hook-fulltext" aria-label={output.full_text_label || '完整文案'}>
        <summary><span>{output.full_text_label || '完整文案'}</span><ChevronDown size={16} aria-hidden="true" /></summary>
        <div className="hook-fulltext-body">
          <button className="button small" onClick={async () => { try { await navigator.clipboard.writeText(output.full_text || ''); setCopied(true) } catch { setCopied(false) } }}><Copy size={13} />{copied ? '已复制' : '复制文案'}</button>
          <pre className="preserve">{output.full_text}</pre>
        </div>
      </details> : output.full_text_kind === 'missing' && <p className="notice">{output.full_text_label || '完整文案'}：未获取到转写或正文。</p>}

      {Boolean(output.limitations.length) && <details className="hook-limitations"><summary>分析边界<ChevronDown size={14} aria-hidden="true" /></summary><ul>{output.limitations.map((note, index) => <li key={index}>{note}</li>)}</ul></details>}
    </>}
  </section>
}
