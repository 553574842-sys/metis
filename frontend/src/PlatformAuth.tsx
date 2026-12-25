import { useEffect, useRef, useState } from 'react'
import { KeyRound, QrCode, RefreshCw } from 'lucide-react'
import { post } from './api'
import { useData } from './hooks'
import { Badge, ErrorBox, Modal } from './components'
import { PlatformIcon } from './visual'

export type PlatformStatus = {
  platform: string
  session_exists: boolean
  session_saved_at: string | null
  login_running: boolean
  node_available: boolean
  script_available: boolean
}

export type DouyinCliState = {
  available: boolean; logged_in: boolean; expires_at?: string; continuation?: boolean; active?: boolean; error?: string
  latest?: { state: string; new_count: number; known_count: number; error?: string }
}

export function douyinCliStatusLabel(data: DouyinCliState | null | undefined): { label: string; state: 'muted' | 'warn' | 'ok' } {
  if (!data) return { label: '检查中', state: 'muted' }
  if (!data.available) return { label: '不可用', state: 'warn' }
  if (data.logged_in) return { label: '已授权', state: 'ok' }
  if (data.expires_at && new Date(data.expires_at).getTime() < Date.now()) return { label: '授权已过期', state: 'warn' }
  return { label: '未授权', state: 'muted' }
}

/** 抖音官方 CLI 收藏授权：展示二维码并轮询登录结果。 */
export function DouyinAuthDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [qr, setQr] = useState('')
  const [status, setStatus] = useState<'loading' | 'pending' | 'done'>('loading')
  const [startError, setStartError] = useState(''), [fail, setFail] = useState('')
  const doneRef = useRef(onDone)
  doneRef.current = onDone
  async function begin() {
    setStatus('loading'); setStartError(''); setFail('')
    try {
      const result = await post<{ qr_image_url: string }>('/douyin-cli/auth/start')
      setQr(result.qr_image_url); setStatus('pending')
    } catch (e) { setStartError((e as Error).message) }
  }
  useEffect(() => { void begin() }, [])
  useEffect(() => {
    if (status !== 'pending') return
    const timer = setInterval(async () => {
      try {
        const result = await post<{ logged_in: boolean }>('/douyin-cli/auth/complete')
        if (result.logged_in) { setStatus('done'); doneRef.current() }
      } catch (e) { setFail((e as Error).message) }
    }, 1500)
    return () => clearInterval(timer)
  }, [status])
  return <Modal title="授权抖音收藏" onClose={onClose}>
    <div className="auth-dialog">
      {status !== 'done' && <div className="auth-dialog-qr">
        {qr ? <img src={qr} alt="抖音授权二维码" width={220} height={220} /> : <div className="auth-qr-placeholder"><QrCode size={44} /><span>{startError || '正在获取二维码…'}</span></div>}
      </div>}
      {status === 'done'
        ? <p className="auth-dialog-status" role="status">授权成功，正在更新状态…</p>
        : <>
          <p className="auth-dialog-guide">打开抖音 App → 扫一扫 → 扫描二维码并确认授权。</p>
          <ErrorBox error={startError ? '' : fail} />
          <div className="modal-actions">
            <button type="button" className="button" onClick={() => void begin()} disabled={status === 'loading'}><RefreshCw size={15} />重新获取二维码</button>
            <button type="button" className="button primary" onClick={onClose}>完成</button>
          </div>
        </>}
    </div>
  </Modal>
}

/** 总览页首次使用引导：只在有平台未授权时出现，全部完成后自动消失。 */
export function PlatformAuthGuide() {
  const platforms = useData<{ items: PlatformStatus[] }>('/platforms/status', 5000)
  const douyinCli = useData<DouyinCliState>('/douyin-cli/status', 5000)
  const [busy, setBusy] = useState(''), [message, setMessage] = useState(''), [fail, setFail] = useState('')
  const [authOpen, setAuthOpen] = useState(false)
  const douyin = platforms.data?.items.find(item => item.platform === 'douyin')
  const xhs = platforms.data?.items.find(item => item.platform === 'xiaohongshu')
  const cli = douyinCliStatusLabel(douyinCli.data)
  const steps: { key: string; platform?: 'douyin' | 'xiaohongshu'; title: string; label: string; state: 'muted' | 'warn' | 'ok' }[] = []
  if (xhs && !xhs.session_exists) steps.push({ key: 'xhs', platform: 'xiaohongshu', title: '小红书', label: xhs.login_running ? '等待登录' : '未登录', state: xhs.login_running ? 'warn' : 'muted' })
  if (douyin && !douyin.session_exists) steps.push({ key: 'douyin', platform: 'douyin', title: '抖音', label: douyin.login_running ? '等待登录' : '未登录', state: douyin.login_running ? 'warn' : 'muted' })
  if (douyinCli.data?.available && !douyinCli.data.logged_in) steps.push({ key: 'cli', title: '抖音收藏同步', label: cli.label, state: cli.state })
  async function login(platform: 'douyin' | 'xiaohongshu') {
    setBusy(platform); setFail(''); setMessage('')
    try {
      const result = await post<{ message: string }>(`/platforms/${platform}/login`, {})
      setMessage(result.message)
      setTimeout(() => { platforms.reload() }, 2000)
    } catch (e) { setFail((e as Error).message) }
    finally { setBusy('') }
  }
  if (!steps.length) {
    return authOpen ? <DouyinAuthDialog onClose={() => setAuthOpen(false)} onDone={() => { douyinCli.reload(); setAuthOpen(false) }} /> : null
  }
  return <section className="panel auth-guide" aria-label="平台授权">
    <div className="auth-guide-head">
      <span className="panel-icon-tile"><KeyRound size={17} /></span>
      <h2>完成平台授权</h2>
      <Badge tone="warning">{steps.length} 项待完成</Badge>
    </div>
    <div className="auth-guide-list">
      {steps.map(step => <div className="auth-guide-row" key={step.key}>
        {step.platform ? <PlatformIcon platform={step.platform} size={20} /> : <span className="auth-guide-ico" aria-hidden="true"><QrCode size={18} /></span>}
        <b>{step.title}</b>
        <span className="sync-status" data-state={step.state}>{step.label}</span>
        <div className="auth-guide-action">
          {step.key === 'cli'
            ? <button type="button" className="button small accent-button" onClick={() => setAuthOpen(true)}>授权抖音收藏</button>
            : <button type="button" className="button small accent-button" disabled={busy === step.key || step.label === '等待登录'} onClick={() => void login(step.platform!)}>{busy === step.key || step.label === '等待登录' ? '等待登录…' : `登录${step.title}`}</button>}
        </div>
      </div>)}
    </div>
    {message && <p className="auth-guide-message" role="status">{message}</p>}
    <ErrorBox error={fail} />
    {authOpen && <DouyinAuthDialog onClose={() => setAuthOpen(false)} onDone={() => { douyinCli.reload(); setAuthOpen(false) }} />}
  </section>
}
