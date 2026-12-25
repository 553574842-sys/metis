import { useState } from 'react'
import { post, dateTime } from './api'
import { useData } from './hooks'
import { ErrorBox } from './components'
import { PlatformIcon } from './visual'

type Status = { available: boolean; logged_in: boolean; expires_at?: string; continuation?: boolean; active?: boolean; error?: string; latest?: { state: string; new_count: number; known_count: number; error?: string } }

export function DouyinFavoritesPanel() {
  const { data, reload } = useData<Status>('/douyin-cli/status', 5000)
  const [busy, setBusy] = useState(false), [error, setError] = useState('')
  const [mode, setMode] = useState('text')
  async function sync() {
    setBusy(true); setError('')
    try { await post('/douyin-cli/sync-favorites', { processing_mode: mode }); reload() }
    catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  const status = !data ? '检查中' : !data.available ? '不可用' : data.logged_in ? '已授权' : '未授权'
  const state = !data ? 'muted' : !data.available ? 'warn' : data.logged_in ? 'ok' : 'muted'
  const latest = data?.latest
  return <div className="sync-seg" aria-label="抖音收藏同步">
    <span className="sync-platform-icon douyin" aria-hidden="true"><PlatformIcon platform="douyin" size={22} /></span>
    <b className="sync-name">抖音收藏</b>
    <span className="sync-status" data-state={state} title={data?.expires_at ? '授权到期 ' + dateTime(data.expires_at) : undefined}>{status}</span>
    <div className="sync-controls">
      <select aria-label="收藏学习方式" value={mode} onChange={e => setMode(e.target.value)}>
        <option value="text">文本</option>
        <option value="deep">深度</option>
      </select>
      <button className="button small accent-button" disabled={busy || !data?.available || data.active} onClick={sync}>
        {busy || data?.active ? '同步中…' : data?.continuation ? '继续同步更早收藏' : '同步最新收藏'}
      </button>
    </div>
    {latest && <span className="sync-latest">
      {latest.state === 'completed' ? `上次同步 新增 ${latest.new_count} · 已有 ${latest.known_count}`
        : latest.error ? latest.error : '已排队'}
    </span>}
    <ErrorBox error={error || data?.error || ''} />
  </div>
}