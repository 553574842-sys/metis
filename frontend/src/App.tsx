import { useEffect, useState } from 'react'
import { Route, Routes, Link, useLocation } from 'react-router-dom'
import { LogOut, ArrowRight, Bell, Search, Menu, X } from 'lucide-react'
import { ThemeToggle } from './theme'
import { MetisLogo } from './BrandLogo'
import { api, ApiError, post } from './api'
import { LearningPage } from './LearningPage'
import { InboxPage } from './InboxPage'
import { HookLabPage } from './HookLabPage'
import { SettingsPage } from './SettingsPage'
import { AccountAuthPage } from './AccountGate'
import { ErrorBox, Skeleton } from './components'
import { OverviewPage, AccountsPage, WorksPage, KnowledgePage, ReportsPage, SystemPage } from './pages'

import { WorkspaceNavigation } from './WorkspaceNavigation'
import { TopProgress } from './TopProgress'
import { clearDataCache } from './dataCache'
import { WorkspaceBack } from './navigation'

export default function App() {
  const { pathname } = useLocation()
  // On the desktop host, keep the inbox inside the same workspace shell as every other page.
  // Phones reach /inbox through Tailscale and keep the standalone pairing view.
  const localHost = typeof window !== 'undefined' && ['localhost', '127.0.0.1', '::1', '[::1]'].includes(window.location.hostname)
  return <><TopProgress />{pathname === '/inbox' && !localHost ? <InboxPage /> : <WorkspaceApp />}</>
}

type Profile = { name: string; source_mode: string; local_passwordless: boolean; account?: { email: string; name: string } | null }

function WorkspaceApp() {
  const { pathname } = useLocation()
  const [user, setUser] = useState<Profile | null>(null)
  const [accountRequired, setAccountRequired] = useState(false)
  const [initializing, setInitializing] = useState(true)
  const [navigationOpen, setNavigationOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [connectionRevision, setConnectionRevision] = useState(0)
  useEffect(() => {
    let active = true, connecting = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let controller: AbortController | undefined
    async function enter() {
      if (!active || connecting) return
      connecting = true
      clearTimeout(timer)
      controller = new AbortController()
      const timeout = setTimeout(() => controller?.abort(), 15000)
      try {
        let profile: Profile | null = null
        let renewed = false
        const readProfile = () => api<Profile>('/auth/me', { signal: controller!.signal })
        try { profile = await readProfile() }
        catch (e) {
          if (!(e instanceof ApiError) || e.status !== 401) throw e
          const config = await api<{ required: boolean; server_configured: boolean }>('/account/config', { signal: controller!.signal })
          if (config.server_configured) {
            try { await api('/account/restore', { method: 'POST', signal: controller!.signal }); profile = await readProfile(); renewed = true }
            catch (restoreError) { if (!(restoreError instanceof ApiError)) throw restoreError }
          }
          if (!profile) {
            if (config.required) {
              if (active) { setAccountRequired(true); setUser(null); setError(''); setInitializing(false) }
              return
            }
            await api('/auth/local', { method: 'POST', signal: controller.signal })
            profile = await readProfile(); renewed = true
          }
        }
        if (active) {
          setAccountRequired(false); setUser(profile); setError(''); setInitializing(false)
          if (renewed) { clearDataCache(); window.dispatchEvent(new Event('atlas:session-restored')) }
        }
      } catch (e) {
        if (active) {
          if (e instanceof ApiError && [401, 403].includes(e.status)) {
            setUser(null); setInitializing(false) // Preserve the existing login flow for remote or password-protected access.
          } else {
            setError('后台连接中断，正在自动重连…')
            timer = setTimeout(() => void enter(), 5000)
          }
        }
      } finally { clearTimeout(timeout); connecting = false }
    }
    void enter()
    const reconnect = () => { if (document.visibilityState !== 'hidden') void enter() }
    window.addEventListener('atlas:unauthorized', reconnect)
    window.addEventListener('online', reconnect)
    window.addEventListener('focus', reconnect)
    return () => {
      active = false; clearTimeout(timer); controller?.abort()
      window.removeEventListener('atlas:unauthorized', reconnect)
      window.removeEventListener('online', reconnect)
      window.removeEventListener('focus', reconnect)
    }
  }, [connectionRevision])
  async function login(e: React.SubmitEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setError('')
    try { await post('/auth/login', { password }); clearDataCache(); setUser(await api('/auth/me')); setPassword('') }
    catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  if (initializing) return <div className="boot"><Skeleton /><ErrorBox error={error} />{error && <button className="button" onClick={() => setConnectionRevision(x => x + 1)}>立即重连</button>}</div>
  if (!user && accountRequired) return <AccountAuthPage onAuthenticated={() => { clearDataCache(); setInitializing(true); setConnectionRevision(x => x + 1) }} />
  if (!user) return <div className="login-page"><section className="login-story"><div className="brand"><MetisLogo stacked markHeight={54} /></div><div><p className="login-kicker">你的个人知识工作台</p><h1>留下证据。<br />让知识持续积累。</h1><p>从创作者的文字、图像与声画中整理知识，<br />每一个结论，都有可以回溯的出处。</p></div><small>抖音 / 小红书 · 个人私有知识库</small></section><section className="login-form"><div><h2>进入知识工作台</h2><p className="muted">使用本机初始化时生成的管理员密码。</p><form onSubmit={login}><label htmlFor="password">管理员密码</label><input id="password" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required autoFocus /><ErrorBox error={error} /><button className="button primary w-full" disabled={busy}>{busy ? '正在登录…' : '登录'}<ArrowRight size={17} /></button></form><p className="login-note">首次运行：执行 scripts/init.ps1；密码保存在项目的 .env 文件中。默认真实采集与付费 API 调用关闭。</p></div></section></div>
  return <div className={`app-shell v2${navigationOpen ? ' navigation-open' : ''}`}>
    <aside className="sidebar">
      <div className="sidebar-heading"><Link to="/" className="brand" aria-label="Metis 首页"><span className="brand-stack"><MetisLogo markHeight={26} /><small>创作者知识库</small></span></Link>
        <div className="sidebar-heading-actions">
          <ThemeToggle />
          <button className="icon-button mobile-nav-toggle" aria-label="主导航菜单" aria-expanded={navigationOpen} aria-controls="workspace-navigation" onClick={() => setNavigationOpen(!navigationOpen)}>{navigationOpen ? <X size={21} /> : <Menu size={21} />}</button>
        </div>
      </div>
      <div id="workspace-navigation" className="sidebar-content">
        <Link to="/knowledge" className="header-search" aria-label="搜索知识与观点" title="搜索知识与观点" onClick={() => setNavigationOpen(false)}><Search size={17} /><span>搜索知识与观点</span></Link>
        <WorkspaceNavigation onNavigate={() => setNavigationOpen(false)} />
        <div className="sidebar-bottom">
          <Link to="/system" className={`sidebar-mode ${user.source_mode}`} title={`${user.source_mode === 'mock' ? 'Mock 演示模式' : user.source_mode === 'local' ? '本机 AI 模式' : '云端 AI 模式'} · 查看接入状态`} aria-label={user.source_mode === 'mock' ? 'Mock 演示模式' : user.source_mode === 'local' ? '本机 AI 模式' : '云端 AI 模式'} onClick={() => setNavigationOpen(false)}><span className={`workspace-dot ${user.source_mode}`} /><span className="rail-label">{user.source_mode === 'mock' ? 'Mock 演示模式' : user.source_mode === 'local' ? '本机 AI 模式' : '云端 AI 模式'}</span></Link>
          <Link to="/system" aria-label="后台通知" title="后台通知" className="sidebar-icon-link" onClick={() => setNavigationOpen(false)}><Bell size={17} /></Link>
          {!user.local_passwordless && <button className="sidebar-logout" aria-label="退出登录" title="退出登录" onClick={async () => { try { await post('/auth/logout'); clearDataCache(); setUser(null) } catch(e) { setError((e as Error).message) } }}><LogOut size={17} /></button>}
        </div>
      </div>
    </aside>
    <div className="workspace"><main><WorkspaceBack /><ErrorBox error={error} /><div className="page-transition" key={pathname}><Routes>
      <Route path="/" element={<OverviewPage />} /><Route path="/accounts" element={<AccountsPage />} /><Route path="/works" element={<WorksPage />} /><Route path="/hook-lab" element={<HookLabPage />} />
      <Route path="/learning" element={<LearningPage />} /><Route path="/inbox" element={<InboxPage embedded />} /><Route path="/knowledge" element={<KnowledgePage />} /><Route path="/reports" element={<ReportsPage />} /><Route path="/settings" element={<SettingsPage />} /><Route path="/system" element={<SystemPage />} />
      <Route path="*" element={<div className="empty"><h1>页面不存在</h1><Link to="/">返回总览</Link></div>} />
    </Routes></div></main></div>
  </div>
}
