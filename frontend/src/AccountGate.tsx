import { useState } from 'react'
import { ArrowRight, Check } from 'lucide-react'
import { post } from './api'
import { MetisLogo } from './BrandLogo'
import { ErrorBox } from './components'

type Mode = 'login' | 'register'

export function AccountAuthPage({ onAuthenticated }: { onAuthenticated: () => void }) {
  const [mode, setMode] = useState<Mode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('')
    try {
      if (mode === 'register') await post('/account/register', { email, password, name })
      else await post('/account/login', { email, password })
      onAuthenticated()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }

  function switchMode(next: Mode) {
    setMode(next); setError('')
  }

  return <div className="login-page account-gate">
    <section className="login-story">
      <div className="brand"><MetisLogo stacked markHeight={54} /></div>
      <div><p className="login-kicker">你的个人知识工作台</p><h1>留下证据。<br />让知识持续积累。</h1><p>从创作者的文字、图像与声画中整理知识，<br />每一个结论，都有可以回溯的出处。</p></div>
      <small>抖音 / 小红书 · 个人私有知识库</small>
    </section>
    <section className="login-form">
      <div>
        <h2>{mode === 'login' ? '登录 Metis' : '注册 Metis 账号'}</h2>
        <p className="muted">{mode === 'login' ? '登录后作品和知识库保存在这台电脑上。' : '用邮箱注册一个账号，数据保存在本机。'}</p>
        <div className="account-tabs" role="tablist" aria-label="账号操作">
          <button type="button" role="tab" aria-selected={mode === 'login'} className={mode === 'login' ? 'selected' : ''} onClick={() => switchMode('login')}>登录</button>
          <button type="button" role="tab" aria-selected={mode === 'register'} className={mode === 'register' ? 'selected' : ''} onClick={() => switchMode('register')}>注册</button>
        </div>
        <form onSubmit={submit} key={mode}>
          {mode === 'register' && <><label htmlFor="account-name">显示名称（可选）</label><input id="account-name" value={name} onChange={e => setName(e.target.value)} maxLength={60} placeholder="怎么称呼你" autoComplete="nickname" /></>}
          <label htmlFor="account-email">邮箱</label>
          <input id="account-email" type="email" value={email} onChange={e => setEmail(e.target.value)} required autoComplete="email" placeholder="you@example.com" autoFocus />
          <label htmlFor="account-password">密码</label>
          <input id="account-password" type="password" value={password} onChange={e => setPassword(e.target.value)} required minLength={mode === 'register' ? 8 : 1} autoComplete={mode === 'register' ? 'new-password' : 'current-password'} placeholder={mode === 'register' ? '至少 8 位' : '输入密码'} />
          <ErrorBox error={error} />
          <button className="button primary w-full" disabled={busy}>{busy ? (mode === 'register' ? '正在注册…' : '正在登录…') : (mode === 'register' ? '注册并进入' : '登录')}<ArrowRight size={17} /></button>
        </form>
        <p className="login-note"><Check size={13} /> AI 密钥、作品与知识库都保存在本机；账号仅用于登录。</p>
      </div>
    </section>
  </div>
}