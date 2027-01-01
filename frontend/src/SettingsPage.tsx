import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Check, KeyRound, LogOut, PlugZap, RefreshCw, Save, SlidersHorizontal, Smartphone, UserRound } from 'lucide-react'
import { dateTime, post } from './api'
import { useData } from './hooks'
import { Badge, ErrorBox, PageTitle, Skeleton } from './components'
import { PlatformIcon } from './visual'
import { usePlatforms } from './platforms'
import { SectionTabs } from './SectionTabs'
import { DouyinAuthDialog, douyinCliStatusLabel } from './PlatformAuth'
import type { DouyinCliState } from './PlatformAuth'

type SkillStage = 'generation' | 'execution' | 'review'
type SkillStageConfig = {mode: 'inherit' | 'local' | 'compatible'; base_url?:string; model?:string; api_key?:string; api_key_set?:boolean}
type SkillStages = Partial<Record<SkillStage,SkillStageConfig>>
const skillStages: [SkillStage,string][] = [['generation','判断与生成'],['execution','独立执行'],['review','质量评审']]

type AiSettings = {
  skill_models?: SkillStages
  provider: string
  base_url: string
  text_model: string
  vision_model: string
  asr_model: string
  embedding_model: string
  embedding_base_url: string
  embedding_provider: string
  embedding_dimension: number
  cloud_calls_enabled: boolean
  api_key_set: boolean
  api_key_masked: string
  embedding_api_key_set: boolean
  embedding_api_key_masked: string
  configured: boolean
}

type PlatformConfig = { enabled: boolean; mode: string; channel: string; node_path: string; auth_kind?: string; label?: string }
type PlatformSettings = {
  requests_enabled: boolean
  douyin: PlatformConfig
  xiaohongshu: PlatformConfig
} & Record<string, PlatformConfig | boolean>

type PlatformStatus = {
  platform: string
  session_exists: boolean
  session_saved_at: string | null
  login_running: boolean
  node_available: boolean
  script_available: boolean
}

type Profile = { name: string; source_mode: string; local_passwordless: boolean; account?: { email: string; name: string } | null }

type Preset = {
  key: string
  label: string
  provider: string
  base_url: string
  text_model?: string
  vision_model?: string
  asr_model?: string
  embedding_model?: string
  embedding_base_url?: string
  embedding_provider?: string
}

const presets: Preset[] = [
  { key: 'mock', label: 'Mock 演示模式（不调用 AI）', provider: 'mock', base_url: '' },
  { key: 'deepseek', label: 'DeepSeek', provider: 'compatible', base_url: 'https://api.deepseek.com/v1', text_model: 'deepseek-chat' },
  { key: 'ark', label: '火山方舟（豆包）', provider: 'compatible', base_url: 'https://ark.cn-beijing.volces.com/api/v3' },
  { key: 'dashscope', label: '阿里云百炼（通义）', provider: 'compatible', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', text_model: 'qwen-plus', vision_model: 'qwen-vl-plus', embedding_model: 'text-embedding-v3' },
  { key: 'openai', label: 'OpenAI', provider: 'compatible', base_url: 'https://api.openai.com/v1', text_model: 'gpt-4o-mini', vision_model: 'gpt-4o', asr_model: 'whisper-1', embedding_model: 'text-embedding-3-small' },
  { key: 'minimax', label: 'MiniMax', provider: 'minimax', base_url: 'https://api.minimaxi.com/v1', text_model: 'MiniMax-M3', vision_model: 'MiniMax-M3', asr_model: 'asr-1.0', embedding_model: 'embo-01', embedding_base_url: 'https://api.minimaxi.com/v1' },
  { key: 'local', label: '本机 Ollama（进阶）', provider: 'local', base_url: 'http://127.0.0.1:11434', embedding_provider: 'local' },
  { key: 'custom', label: '自定义（OpenAI 兼容）', provider: 'compatible', base_url: '' },
]

function presetFor(settings: AiSettings): string {
  const found = presets.find(item => item.provider === settings.provider && (item.provider === 'compatible' || item.provider === 'mock' || item.provider === 'local' ? item.base_url === settings.base_url || !item.base_url : true))
  if (found) return found.key
  if (settings.provider === 'openai') return 'custom'
  return 'custom'
}

type FormState = {
  skill_models: SkillStages
  preset: string
  provider: string
  base_url: string
  api_key: string
  text_model: string
  vision_model: string
  asr_model: string
  embedding_model: string
  embedding_base_url: string
  embedding_api_key: string
  embedding_provider: string
  embedding_dimension: number
  cloud_calls_enabled: boolean
  clear_api_key: boolean
  clear_embedding_api_key: boolean
  api_key_set: boolean
  api_key_masked: string
  embedding_api_key_set: boolean
  embedding_api_key_masked: string
  configured: boolean
}

function formFrom(settings: AiSettings): FormState {
  return {
    skill_models: settings.skill_models ?? {}, preset: presetFor(settings), provider: settings.provider, base_url: settings.base_url,
    api_key: '', text_model: settings.text_model, vision_model: settings.vision_model, asr_model: settings.asr_model,
    embedding_model: settings.embedding_model, embedding_base_url: settings.embedding_base_url, embedding_api_key: '',
    embedding_provider: settings.embedding_provider, embedding_dimension: settings.embedding_dimension,
    cloud_calls_enabled: settings.cloud_calls_enabled, clear_api_key: false, clear_embedding_api_key: false,
    api_key_set: settings.api_key_set, api_key_masked: settings.api_key_masked,
    embedding_api_key_set: settings.embedding_api_key_set, embedding_api_key_masked: settings.embedding_api_key_masked,
    configured: settings.configured,
  }
}

function payloadFrom(form: FormState) {
  return {
    skill_models: form.skill_models, provider: form.provider, base_url: form.base_url, api_key: form.api_key,
    text_model: form.text_model, vision_model: form.vision_model, asr_model: form.asr_model,
    embedding_model: form.embedding_model, embedding_base_url: form.embedding_base_url,
    embedding_api_key: form.embedding_api_key, embedding_provider: form.embedding_provider,
    embedding_dimension: form.embedding_dimension, cloud_calls_enabled: form.cloud_calls_enabled,
    clear_api_key: form.clear_api_key, clear_embedding_api_key: form.clear_embedding_api_key,
  }
}


export function SettingsPage() {
  const [tab, setTab] = useState<'ai' | 'platforms' | 'account'>('ai')
  return <div className="works-page settings-page visual-page">
    <PageTitle title="偏好设置" />
    <SectionTabs label="设置与系统视图" items={[{ to: '/settings', label: '基础设置', active: true }, { to: '/system', label: '运行与系统', active: false }]} />
    <div className="tabs primary-tabs visual-tabs page-tabs" role="tablist" aria-label="设置分类">
      {([['ai', 'AI 模型', SlidersHorizontal], ['platforms', '平台登录', Smartphone], ['account', '账号', UserRound]] as const).map(([key, label, Icon]) => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'selected' : ''} onClick={() => setTab(key)}><Icon size={16} />{label}</button>)}
    </div>
    {tab === 'ai' && <AiSettingsPanel />}
    {tab === 'platforms' && <PlatformSettingsPanel />}
    {tab === 'account' && <AccountPanel />}
  </div>
}

function AiSettingsPanel() {
  const { data, error, reload } = useData<AiSettings>('/settings/ai', 0, true, false)
  const [form, setForm] = useState<FormState | null>(null)
  const [busy, setBusy] = useState(''), [message, setMessage] = useState(''), [fail, setFail] = useState(''), [test, setTest] = useState<{ ok: boolean; message: string; latency_ms: number } | null>(null)
  useEffect(() => { if (data) setForm(formFrom(data)) }, [data])
  if (!form) return <><ErrorBox error={error} />{!data ? <Skeleton /> : null}</>
  const current = form
  const update = (values: Partial<FormState>) => setForm(previous => previous ? { ...previous, ...values } : previous)
  function choosePreset(key: string) {
    const preset = presets.find(item => item.key === key)
    if (!preset) return
    setTest(null); setMessage(''); setFail('')
    update({
      preset: key, provider: preset.provider, base_url: preset.base_url,
      text_model: preset.text_model ?? '', vision_model: preset.vision_model ?? '', asr_model: preset.asr_model ?? '',
      embedding_model: preset.embedding_model ?? '', embedding_base_url: preset.embedding_base_url ?? '',
      embedding_provider: preset.embedding_provider ?? 'api', api_key: '', embedding_api_key: '',
      clear_api_key: preset.provider !== 'mock' && Boolean(current.api_key_set),
      clear_embedding_api_key: false, api_key_set: false, api_key_masked: '',
      embedding_api_key_set: false, embedding_api_key_masked: '',
      cloud_calls_enabled: preset.provider !== 'mock',
    })
  }
  async function save(event: FormEvent) {
    event.preventDefault(); setBusy('save'); setMessage(''); setFail(''); setTest(null)
    try { await post('/settings/ai', payloadFrom(current)); setMessage('AI 设置已保存，新的解析任务会使用新配置。'); reload() }
    catch (e) { setFail((e as Error).message) }
    finally { setBusy('') }
  }
  async function runTest() {
    setBusy('test'); setMessage(''); setFail(''); setTest(null)
    try { setTest(await post<{ ok: boolean; message: string; latency_ms: number }>('/settings/ai/test', payloadFrom(current))) }
    catch (e) { setFail((e as Error).message) }
    finally { setBusy('') }
  }
  const keyPlaceholder = form.api_key_set && !form.clear_api_key ? `已保存 ${form.api_key_masked}，留空保持不变` : '请输入 API Key'
  const embedKeyPlaceholder = form.embedding_api_key_set && !form.clear_embedding_api_key ? `已保存 ${form.embedding_api_key_masked}，留空保持不变` : '默认使用上方 API Key'
  return <>
    <ErrorBox error={error || fail} />
    {message && <div className="success-message" role="status"><Check size={16} />{message}</div>}
    <form className="panel settings-form visual-settings-panel" onSubmit={save}>
      <div className="section-header">
        <div className="panel-heading-with-icon"><span className="panel-icon-tile"><SlidersHorizontal size={18} /></span><h2>AI 模型配置</h2></div>
        <Badge tone={form.configured ? 'success' : 'subtle'}>{form.configured ? '已配置' : '未配置'}</Badge>
      </div>
      <div className="settings-form-body">
        <label>服务商<select aria-label="服务商" value={form.preset} onChange={e => choosePreset(e.target.value)}>{presets.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
        {form.provider !== 'mock' && <>
          <div className="form-grid">
            <label>API 地址<input aria-label="API 地址" type="url" value={form.base_url} onChange={e => update({ base_url: e.target.value })} placeholder="https://…/v1" required /></label>
            <label>API Key<input aria-label="API Key" type="password" autoComplete="off" value={form.api_key} onChange={e => update({ api_key: e.target.value, clear_api_key: false })} placeholder={keyPlaceholder} /></label>
          </div>
          <div className="form-grid">
            <label>文本模型（必填）<input aria-label="文本模型" value={form.text_model} onChange={e => update({ text_model: e.target.value })} placeholder="例如 deepseek-chat / qwen-plus / 方舟 Endpoint ID" /></label>
            <label>视觉模型（图片 / 视频画面）<input aria-label="视觉模型" value={form.vision_model} onChange={e => update({ vision_model: e.target.value })} placeholder="可选，如 qwen-vl-plus" /></label>
          </div>
          <div className="form-grid">
            <label>语音转写模型<input aria-label="语音转写模型" value={form.asr_model} onChange={e => update({ asr_model: e.target.value })} placeholder="可选，如 whisper-1" /></label>
            <label>向量模型<input aria-label="向量模型" value={form.embedding_model} onChange={e => update({ embedding_model: e.target.value })} placeholder="可选，留空则用本地哈希向量" /></label>
          </div>
          <details className="settings-advanced">
            <summary>高级设置（向量服务、云端调用）</summary>
            <div className="form-grid">
              <label>向量服务地址（可选）<input aria-label="向量服务地址" type="url" value={form.embedding_base_url} onChange={e => update({ embedding_base_url: e.target.value })} placeholder="留空使用上方 API 地址" /></label>
              <label>向量服务 Key（可选）<input aria-label="向量服务 Key" type="password" autoComplete="off" value={form.embedding_api_key} onChange={e => update({ embedding_api_key: e.target.value, clear_embedding_api_key: false })} placeholder={embedKeyPlaceholder} /></label>
            </div>
            <div className="form-grid">
              <label>向量来源<select aria-label="向量来源" value={form.embedding_provider} onChange={e => update({ embedding_provider: e.target.value })}><option value="api">API（兼容 Embedding 接口）</option><option value="local">本机模型（fastembed）</option></select></label>
              <label>向量维度<input aria-label="向量维度" type="number" min={1} max={2000} value={form.embedding_dimension} onChange={e => update({ embedding_dimension: Number(e.target.value) || 96 })} /></label>
            </div>
            <label className="settings-check"><input type="checkbox" checked={form.cloud_calls_enabled} onChange={e => update({ cloud_calls_enabled: e.target.checked })} />启用云端 AI 调用（会产生服务商费用）</label>
          </details>
        </>}
        {form.provider !== 'mock' && <details>
          <summary>Skill 分阶段模型</summary>
          <p>视频理解沿用上方配置。以下阶段可单独指定服务。远程接口需要启用云端调用，会发送对应阶段的材料并可能产生费用。执行和评审使用同一模型时，合格结果仍需复核。</p>
          {skillStages.map(([role,label])=>{
            const row: SkillStageConfig = current.skill_models[role] ?? {mode:'inherit'}
            const change=(next:SkillStageConfig)=>update({skill_models:{...current.skill_models,[role]:next}})
            return <fieldset key={role} style={{minWidth:0,border:'0',padding:'12px 0'}}>
              <legend>{label}</legend>
              <div className="form-grid">
                <label>模型来源<select aria-label={label+'模型来源'} value={row.mode} onChange={e=>change({mode:e.target.value as SkillStageConfig['mode']})}>
                  <option value="inherit">沿用内容理解的文本模型</option><option value="local">本机 Ollama</option><option value="compatible">兼容 Chat Completions 的 API</option>
                </select></label>
                {row.mode!=='inherit' && <label>模型名称<input required aria-label={label+'模型名称'} value={row.model??''} onChange={e=>change({...row,model:e.target.value})}/></label>}
              </div>
              {row.mode!=='inherit' && <div className="form-grid">
                <label>接口地址<input aria-label={label+'接口地址'} required type="url" placeholder={row.mode==='local'?'http://127.0.0.1:11434':'https://…/v1'} value={row.base_url??''} onChange={e=>change({...row,base_url:e.target.value,api_key:'',api_key_set:false})}/></label>
                {row.mode==='compatible' && <label>专用密钥<input aria-label={label+'专用密钥'} type="password" autoComplete="off" value={row.api_key??''} placeholder={row.api_key_set?'已保存，留空沿用':'远程服务必填'} onChange={e=>change({...row,api_key:e.target.value})}/></label>}
              </div>}
            </fieldset>
          })}
          <p>切回沿用并保存会清除对应的独立配置。下方连接测试仅检查主模型。</p>
        </details>}
        <div className="actions settings-actions">
          <button type="button" className="button" disabled={Boolean(busy)} onClick={() => void runTest()}><PlugZap size={15} />{busy === 'test' ? '测试中…' : '测试连接'}</button>
          <button className="button primary" disabled={Boolean(busy)}><Save size={15} />{busy === 'save' ? '保存中…' : '保存设置'}</button>
        </div>
        {test && <p className={test.ok ? 'success-message' : 'error'} role="status">{test.message}{test.ok && test.latency_ms ? `（${test.latency_ms} ms）` : ''}</p>}
      </div>
    </form>
  </>
}

function PlatformSettingsPanel() {
  const settings = useData<PlatformSettings>('/settings/platforms', 0, true, false)
  const status = useData<{ items: PlatformStatus[] }>('/platforms/status', 3000)
  const douyinCli = useData<DouyinCliState>('/douyin-cli/status', 5000)
  const saved = useData<{ items: { platform: string; status: string; last_sync_at?: string; new_count?: number; known_count?: number; message?: string }[] }>('/platforms/saved-sync', 5000)
  const xhsSaved = useData<{ collections: { latest_scan: { finished_at: string | null; status: string; discovered_count: number } | null }[] }>('/xhs/favorites/status', 5000)
  const [busy, setBusy] = useState(''), [message, setMessage] = useState(''), [fail, setFail] = useState(''), [authOpen, setAuthOpen] = useState(false)
  const cliStatus = douyinCliStatusLabel(douyinCli.data)
  const catalog = usePlatforms()
  const platforms = catalog.items.filter(item => item.auth_kind === 'browser_session' || item.auth_kind === 'none').map(item => item.id)
  const platformLabels = Object.fromEntries(catalog.items.map(item => [item.id, item.label]))
  async function update(platform: string, values: Record<string, unknown>) {
    setBusy(platform); setFail('')
    try { await post('/settings/platforms', { platform, ...values }); settings.reload() }
    catch (e) { setFail((e as Error).message) }
    finally { setBusy('') }
  }
  function saveTwitterCookies(platform: string, enabled: boolean) {
    const auth = (document.querySelector('[aria-label="X auth_token"]') as HTMLInputElement | null)?.value.trim() || ''
    const ct0 = (document.querySelector('[aria-label="X ct0"]') as HTMLInputElement | null)?.value.trim() || ''
    if (auth && ct0) void update(platform, { auth_token: auth, ct0, enabled })
  }
  async function syncSaved(platform: string) {
    setBusy(platform); setFail(''); setMessage('')
    try {
      if (platform === 'douyin') await post('/douyin-cli/sync-favorites', { processing_mode: 'text' })
      else if (platform === 'xiaohongshu') await post('/xhs/favorites/sync', { kind: 'favorites' })
      else await post(`/platforms/${platform}/saved-sync`, { processing_mode: 'text' })
      setMessage('已排队同步自己的收藏')
      saved.reload(); douyinCli.reload(); xhsSaved.reload()
    } catch (e) { setFail((e as Error).message) }
    finally { setBusy('') }
  }
  async function login(platform: string, channel: string) {
    setBusy(platform); setFail(''); setMessage('')
    try {
      const result = await post<{ started: boolean; message: string }>(`/platforms/${platform}/login`, { channel })
      setMessage(result.message); status.reload(); settings.reload()
    } catch (e) { setFail((e as Error).message) }
    finally { setBusy('') }
  }
  return <>
    <ErrorBox error={settings.error || status.error || fail} />
    {message && <div className="success-message" role="status"><Check size={16} />{message}</div>}
    {!settings.data ? <Skeleton /> : <div className="platform-grid">
      {platforms.map(platform => {
        const config = (settings.data![platform] || { enabled: false, mode: 'mock', channel: 'msedge', node_path: 'node' }) as PlatformConfig
        const spec = catalog.items.find(item => item.id === platform)
        const cookieOnly = platform === 'twitter'
        const linkOnly = platform === 'wechat_mp'
        const feedOnly = spec?.auth_kind === 'none' && !cookieOnly
        const needsLogin = spec?.auth_kind === 'browser_session' && !linkOnly
        const state = status.data?.items.find(item => item.platform === platform)
        const logged = Boolean(state?.session_exists)
        const cookieSet = Boolean((config as PlatformConfig & { cookie_file_set?: boolean }).cookie_file_set)
        const badge = cookieOnly ? (cookieSet ? '已保存 Cookie' : '未配置 Cookie') : linkOnly || feedOnly ? (config.enabled ? '已启用' : '未启用') : logged ? '已登录' : state?.login_running ? '等待登录' : '未登录'
        const badgeTone = cookieOnly ? (cookieSet ? 'success' : 'subtle') : linkOnly || feedOnly ? (config.enabled ? 'success' : 'subtle') : logged ? 'success' : state?.login_running ? 'warning' : 'subtle'
        return <section className="panel platform-card" key={platform} aria-label={needsLogin ? `${platformLabels[platform]}登录` : `${platformLabels[platform]}采集`}>
          <div className="section-header">
            <div className="platform-card-title"><span className="platform-card-icon"><PlatformIcon platform={platform} size={22} /></span><h2>{platformLabels[platform]}</h2></div>
            <Badge tone={badgeTone}>{badge}</Badge>
          </div>
          <div className="platform-card-body">
            {platform === 'youtube' ? <p className="notice">使用 yt-dlp 读取公开频道。若出现登录确认或 403，可填写你自己导出的 Cookie 文件路径。系统不会处理验证码。</p> : cookieOnly ? <p className="notice">使用你自己登录后的 Cookie，只保存在本机。遇到限流、锁定或只读账号时停止。不使用付费 API。</p> : linkOnly ? <p className="notice">粘贴单篇公开文章链接后，用本机浏览器打开。遇到验证页会停止。不支持按公众号列出历史文章。</p> : feedOnly ? <p className="notice">公开订阅源，无需登录。启用后可添加节目主页并增量更新单集。</p> : !state?.node_available && <p className="notice">未找到 Node.js，登录功能暂不可用。请安装 Node.js 或配置路径。</p>}
            {platform === 'youtube' && <label>Cookie 文件路径（可选）<input aria-label="YouTube Cookie 文件路径" placeholder="runtime/youtube-cookies.txt" onBlur={e => void update(platform, { cookie_file: e.target.value, enabled: config.enabled })} /></label>}
            {platform === 'reddit' && <label>PRAW client_id（可选）<input aria-label="Reddit client_id" placeholder="免费 script 应用的 client_id" onBlur={e => void update(platform, { client_id: e.target.value, enabled: config.enabled })} /></label>}
            {['bilibili', 'tiktok', 'instagram'].includes(platform) && <p className="notice">使用项目自己的本机浏览器登录。遇到验证、风控或限流时停止，不采集评论。媒体和字幕由 yt-dlp 读取当前会话能打开的页面。</p>}
            {platform === 'instagram' && <label><input aria-label="使用可选 instaloader 列出主页" type="checkbox" checked={Boolean((config as PlatformConfig & { instaloader?: boolean }).instaloader)} onChange={e => void update(platform, { instaloader: e.target.checked, enabled: config.enabled })} /> 可选：用 instaloader 列出主页</label>}
            {cookieOnly && <>
              <label>auth_token<input aria-label="X auth_token" type="password" autoComplete="off" onBlur={() => saveTwitterCookies(platform, config.enabled)} /></label>
              <label>ct0<input aria-label="X ct0" type="password" autoComplete="off" onBlur={() => saveTwitterCookies(platform, config.enabled)} /></label>
            </>}
            <div className="platform-card-row">
              {(needsLogin || linkOnly) && <label>浏览器<select aria-label={`${platformLabels[platform]}浏览器`} value={config.channel || 'msedge'} disabled={busy === platform} onChange={e => void update(platform, { channel: e.target.value, enabled: config.enabled })}><option value="msedge">Microsoft Edge</option><option value="chrome">Google Chrome</option><option value="chromium">内置 Chromium</option></select></label>}
              <span className="sync-auto"><span>启用采集</span><button type="button" className="switch" aria-label={config.enabled ? `关闭${platformLabels[platform]}采集` : `开启${platformLabels[platform]}采集`} aria-pressed={config.enabled} disabled={busy === platform} onClick={() => void update(platform, { enabled: !config.enabled, channel: config.channel })}><span className="switch-thumb" /></button></span>
            </div>
            {platform === 'douyin' && <div className="platform-card-row platform-cli-row">
              <span className="platform-cli-label">收藏同步授权<span className="sync-status" data-state={cliStatus.state} title={douyinCli.data?.expires_at ? '授权到期 ' + dateTime(douyinCli.data.expires_at) : undefined}>{cliStatus.label}</span></span>
              {douyinCli.data?.available && <button type="button" className="button small" onClick={() => setAuthOpen(true)}>{douyinCli.data.logged_in ? '重新授权收藏' : '授权抖音收藏'}</button>}
            </div>}
            {['douyin', 'xiaohongshu', 'youtube', 'bilibili', 'twitter', 'instagram', 'tiktok', 'reddit'].includes(platform) && <div className="platform-card-row">
              <button type="button" className="button small" disabled={busy === platform} onClick={() => void syncSaved(platform)}>同步我的收藏</button>
              <span className="muted text-sm">{savedLabel(platform, saved.data?.items, douyinCli.data, xhsSaved.data)}</span>
            </div>}
            {needsLogin && <div className="actions">
              <button className="button primary" disabled={busy === platform || !state?.node_available} onClick={() => void login(platform, config.channel)}><KeyRound size={15} />{busy === platform ? '正在打开…' : logged ? '重新登录' : `登录${platformLabels[platform]}`}</button>
              <button className="button" onClick={() => status.reload()}><RefreshCw size={15} />刷新状态</button>
            </div>}
          </div>
        </section>
      })}
    </div>}
    {authOpen && <DouyinAuthDialog onClose={() => setAuthOpen(false)} onDone={() => { douyinCli.reload(); setAuthOpen(false) }} />}
  </>
}

function savedLabel(platform: string, items: { platform: string; status: string; last_sync_at?: string; new_count?: number; known_count?: number; message?: string }[] | undefined, douyin: DouyinCliState | null | undefined, xhs: { collections: { latest_scan: { finished_at: string | null; status: string; discovered_count: number } | null }[] } | null | undefined) {
  if (platform === 'douyin') {
    const latest = douyin?.latest
    if (!latest) return '尚未同步收藏'
    return latest.state === 'completed' ? `上次同步 新增 ${latest.new_count} · 已有 ${latest.known_count}` : latest.error || latest.state
  }
  if (platform === 'xiaohongshu') {
    const scan = xhs?.collections?.[0]?.latest_scan
    if (!scan) return '尚未同步收藏'
    return `${scan.status}${scan.finished_at ? ' · ' + dateTime(scan.finished_at) : ''} · 新增 ${scan.discovered_count}`
  }
  const row = items?.find(item => item.platform === platform)
  if (!row || row.status === 'never') return '尚未同步收藏'
  if (row.status === 'failed') return row.message || '同步失败'
  return `上次同步 ${row.last_sync_at ? dateTime(row.last_sync_at) : ''} · 新增 ${row.new_count ?? 0} · 已有 ${row.known_count ?? 0}`
}

function AccountPanel() {
  const { data, error, reload } = useData<Profile>('/auth/me', 0, true, false)
  const [busy, setBusy] = useState(false), [fail, setFail] = useState('')
  async function logout() {
    setBusy(true); setFail('')
    try { await post('/account/logout'); window.location.assign('/') }
    catch (e) { setFail((e as Error).message) }
    finally { setBusy(false) }
  }
  return <>
    <ErrorBox error={error || fail} />
    {!data ? <Skeleton /> : <section className="panel settings-form visual-settings-panel">
      <div className="section-header"><div className="panel-heading-with-icon"><span className="panel-icon-tile"><UserRound size={18} /></span><h2>Metis 账号</h2></div></div>
      <div className="settings-form-body">
        {data.account ? <>
          <div className="account-details"><div><span>邮箱</span><b>{data.account.email}</b></div><div><span>显示名称</span><b>{data.account.name}</b></div></div>
          <div className="actions"><button className="button" disabled={busy} onClick={() => void logout()}><LogOut size={15} />{busy ? '正在退出…' : '退出账号'}</button></div>
        </> : <>
          <div className="actions"><Badge tone="subtle">本机模式</Badge><button className="button" onClick={reload}><RefreshCw size={15} />刷新</button></div>
        </>}
      </div>
    </section>}
  </>
}