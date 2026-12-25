import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { AccountAuthPage } from './AccountGate'
import { SettingsPage } from './SettingsPage'
import { useData } from './hooks'
import { post } from './api'

vi.mock('./hooks', () => ({ useData: vi.fn() }))
vi.mock('./api', async importOriginal => ({ ...await importOriginal<typeof import('./api')>(), post: vi.fn() }))

const aiSettings = {
  provider: 'mock', base_url: '', text_model: '', vision_model: '', asr_model: '', embedding_model: '',
  embedding_base_url: '', embedding_provider: 'api', embedding_dimension: 96, cloud_calls_enabled: false,
  api_key_set: false, api_key_masked: '', embedding_api_key_set: false, embedding_api_key_masked: '', configured: true,
}

beforeEach(() => {
  vi.mocked(post).mockResolvedValue({})
  vi.mocked(useData).mockImplementation(path => ({ data: path === '/settings/ai' ? aiSettings : { items: [] }, error: '', loading: false, reload: vi.fn() }))
})
afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('偏好设置与账号页', () => {
  it('选择服务商预设后自动填入地址和模型，并可以保存和测试连接', async () => {
    render(<MemoryRouter><SettingsPage /></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('服务商'), { target: { value: 'deepseek' } })
    expect(screen.getByLabelText('API 地址')).toHaveValue('https://api.deepseek.com/v1')
    expect(screen.getByLabelText('文本模型')).toHaveValue('deepseek-chat')
    fireEvent.change(screen.getByLabelText('API Key'), { target: { value: 'sk-test-key' } })
    fireEvent.click(screen.getByRole('button', { name: /测试连接/ }))
    await waitFor(() => expect(post).toHaveBeenCalledWith('/settings/ai/test', expect.objectContaining({
      provider: 'compatible', base_url: 'https://api.deepseek.com/v1', api_key: 'sk-test-key', text_model: 'deepseek-chat',
    })))
    fireEvent.click(screen.getByRole('button', { name: /保存设置/ }))
    await waitFor(() => expect(post).toHaveBeenCalledWith('/settings/ai', expect.objectContaining({
      provider: 'compatible', base_url: 'https://api.deepseek.com/v1', api_key: 'sk-test-key', cloud_calls_enabled: true,
    })))
  })

  it('平台登录页展示登录状态和启用开关', () => {
    const platformData = { requests_enabled: true, douyin: { enabled: true, mode: 'browser', channel: 'msedge', node_path: 'node' }, xiaohongshu: { enabled: false, mode: 'mock', channel: 'msedge', node_path: 'node' } }
    const statusData = { items: [
      { platform: 'douyin', session_exists: true, session_saved_at: '2026-12-23T14:42:32Z', login_running: false, node_available: true, script_available: true },
      { platform: 'xiaohongshu', session_exists: false, session_saved_at: null, login_running: false, node_available: true, script_available: true },
    ] }
    const empty = { items: [] }
    vi.mocked(useData).mockImplementation(path => ({ data: path === '/settings/ai' ? aiSettings : path === '/settings/platforms' ? platformData
      : path === '/platforms/status' ? statusData : empty, error: '', loading: false, reload: vi.fn() }))
    render(<MemoryRouter><SettingsPage /></MemoryRouter>)
    fireEvent.click(screen.getByRole('tab', { name: '平台登录' }))
    expect(screen.getByLabelText('抖音登录')).toBeInTheDocument()
    expect(screen.getByText('已登录')).toBeInTheDocument()
    expect(screen.getByText('未登录')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /登录小红书/ })).toBeInTheDocument()
  })

  it('账号登录页提交邮箱密码并支持切换注册', async () => {
    const done = vi.fn()
    render(<AccountAuthPage onAuthenticated={done} />)
    fireEvent.change(screen.getByLabelText('邮箱'), { target: { value: 'demo@example.com' } })
    fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'secret-pass-123' } })
    fireEvent.click(screen.getByRole('button', { name: /^登录/ }))
    await waitFor(() => expect(post).toHaveBeenCalledWith('/account/login', { email: 'demo@example.com', password: 'secret-pass-123' }))
    expect(done).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('tab', { name: '注册' }))
    fireEvent.change(screen.getByLabelText('显示名称（可选）'), { target: { value: '小明' } })
    fireEvent.change(screen.getByLabelText('邮箱'), { target: { value: 'new@example.com' } })
    fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'long-enough-pass' } })
    fireEvent.click(screen.getByRole('button', { name: /注册并进入/ }))
    await waitFor(() => expect(post).toHaveBeenCalledWith('/account/register', { email: 'new@example.com', password: 'long-enough-pass', name: '小明' }))
  })
})