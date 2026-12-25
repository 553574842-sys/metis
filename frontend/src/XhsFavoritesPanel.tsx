import { useState } from 'react'
import { api, post } from './api'
import { useData } from './hooks'
import { Badge, ErrorBox } from './components'
import { PlatformIcon } from './visual'

type Session = { session_exists: boolean; session_saved_at: string | null; verified: boolean; logged_in: boolean; checked?: string; error?: string; nickname?: string }
type LatestScan = { id: string; scan_type: string; status: string; discovered_count: number; known_count: number; started_at: string | null; finished_at: string | null; error: string | null }
type Collection = { creator_id: string; display_name: string; kind: string; board_id: string | null; tracking_state: string; latest_scan: LatestScan | null; work_count: number; parsed_count: number; breakdown_completed: number; breakdown_pending: number }
type AutoSettings = { enabled: boolean; env_enabled: boolean; preference: boolean; hook_lab_enabled: boolean }
type Status = { session: Session; collections: Collection[]; totals: { collections: number; work_count: number; parsed_count: number; new_in_latest_scan: number; breakdown_completed: number; breakdown_pending: number }; auto_breakdown: AutoSettings; platform_requests_enabled: boolean; adapter_mode: string }
type Board = { board_id: string; name: string; note_count: number | null }

export function XhsFavoritesPanel() {
  const status = useData<Status>('/xhs/favorites/status', 5000)
  const [busy, setBusy] = useState(''), [error, setError] = useState(''), [message, setMessage] = useState(''), [loginHint, setLoginHint] = useState('')
  const [verified, setVerified] = useState<Session | null>(null)
  const [boards, setBoards] = useState<Board[] | null>(null)
  const data = status.data
  const session = verified ?? data?.session
  const auto = data?.auto_breakdown
  const collections = data?.collections ?? []
  async function run(key: string, action: () => Promise<void>) {
    setBusy(key); setError(''); setMessage('')
    try { await action() } catch (e) { setError((e as Error).message) } finally { setBusy('') }
  }
  async function sync(kind: 'favorites' | 'board', board?: Board) {
    await run(kind === 'board' ? 'board:' + board?.board_id : 'favorites', async () => {
      await post('/xhs/favorites/sync', board
        ? { kind, board_id: board.board_id, display_name: board.name }
        : { kind })
      setMessage('已排队同步')
      status.reload()
    })
  }
  async function loadBoards() {
    await run('boards', async () => {
      const result = await api<{ items: Board[] }>('/xhs/favorites/boards')
      setBoards(result.items)
    })
  }
  async function login() {
    await run('login', async () => {
      const result = await post<{ message: string }>('/platforms/xiaohongshu/login', {})
      setLoginHint(result.message)
      setTimeout(() => { status.reload() }, 2000)
    })
  }
  async function verify() {
    await run('verify', async () => {
      setVerified(await api<Session>('/xhs/favorites/status?verify=true'))
      status.reload()
    })
  }
  async function toggleAuto() {
    if (!auto) return
    await run('auto', async () => {
      await post<AutoSettings>('/xhs/favorites/auto-breakdown', { enabled: !auto.enabled })
      status.reload()
    })
  }
  const sessionText = !session ? '检查中' : !session.session_exists ? '未登录'
    : session.verified ? (session.logged_in ? '已登录' + (session.nickname ? ' · ' + session.nickname : '') : '登录已失效')
      : '已保存登录会话'
  const sessionState = !session || !session.session_exists ? 'muted' : session.verified ? (session.logged_in ? 'ok' : 'warn') : 'ok'
  return <div className="sync-seg" aria-label="小红书收藏同步">
    <span className="sync-platform-icon xhs" aria-hidden="true"><PlatformIcon platform="xiaohongshu" size={22} /></span>
    <b className="sync-name">小红书收藏</b>
    <span className="sync-status" data-state={sessionState}>{sessionText}</span>
    <div className="sync-controls">
      {!session?.session_exists
        ? <button type="button" className="button small accent-button" disabled={busy !== ''} onClick={() => void login()}>{busy === 'login' ? '正在打开…' : loginHint ? '等待登录…' : '登录小红书'}</button>
        : <>
          <button className="button small" disabled={busy !== ''} onClick={() => void verify()}>{busy === 'verify' ? '检查中…' : '验证'}</button>
          <button className="button small" aria-expanded={Boolean(boards)} disabled={busy !== ''} onClick={() => void loadBoards()}>{busy === 'boards' ? '读取中…' : '收藏专辑'}</button>
          <button className="button small accent-button" disabled={busy !== ''} onClick={() => void sync('favorites')}>{busy === 'favorites' ? '排队中…' : '同步我的收藏'}</button>
          {auto?.env_enabled && <span className="sync-auto">
            <span>自动拆解</span>
            <button type="button" className="switch" aria-label={auto.enabled ? '关闭自动拆解' : '开启自动拆解'} aria-pressed={auto.enabled} disabled={busy !== ''} onClick={() => void toggleAuto()}><span className="switch-thumb" /></button>
          </span>}
        </>}
    </div>
    {loginHint && !session?.session_exists && <span className="sync-message" role="status">{loginHint}</span>}
    {auto && collections.length > 0 && <div className="sync-stats">{collections.map(item => <span className="sync-collection" key={item.creator_id}>
      {item.kind === 'board' && <b>{item.display_name}</b>}
      <span>作品 {item.work_count}</span>
      {(item.latest_scan?.discovered_count ?? 0) > 0 && <span>本次新增 {item.latest_scan!.discovered_count}</span>}
      <span>已拆解 {item.breakdown_completed}/{item.work_count}</span>
      {item.breakdown_pending > 0 && <span>待拆解 {item.breakdown_pending}</span>}
      {item.latest_scan && ['queued', 'running', 'waiting'].includes(item.latest_scan.status) && <Badge tone="subtle">扫描中</Badge>}
      {item.latest_scan?.error && <span className="muted">{item.latest_scan.error}</span>}
    </span>)}</div>}
    {boards && <div className="sync-boards">
      {boards.length ? boards.map(board => <span key={board.board_id}>
        <span>{board.name || board.board_id}{board.note_count !== null && <small> · {board.note_count}</small>}</span>
        <button className="button small" disabled={busy !== ''} onClick={() => void sync('board', board)}>{busy === 'board:' + board.board_id ? '排队中…' : '同步该专辑'}</button>
      </span>) : <span className="muted">没有收藏专辑</span>}
    </div>}
    {message && <span className="sync-message" role="status">{message}</span>}
    <ErrorBox error={error || status.error} />
  </div>
}