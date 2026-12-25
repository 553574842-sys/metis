import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { XhsFavoritesPanel } from './XhsFavoritesPanel'
import { useData } from './hooks'
import { api, post } from './api'

vi.mock('./hooks', () => ({ useData: vi.fn() }))
vi.mock('./api', async () => ({
  ...await vi.importActual('./api'),
  api: vi.fn(),
  post: vi.fn(),
}))
const reload = vi.fn()

const status = {
  session: { session_exists: true, session_saved_at: '2026-12-23T10:00:00Z', verified: false, logged_in: false },
  collections: [{
    creator_id: 'c1', display_name: '我的小红书收藏', kind: 'favorites', board_id: null, tracking_state: 'tracking',
    latest_scan: { id: 's1', scan_type: 'incremental', status: 'completed', discovered_count: 2, known_count: 5, started_at: '2026-12-23T10:00:00Z', finished_at: '2026-12-23T10:05:00Z', error: null },
    work_count: 7, parsed_count: 7, breakdown_completed: 5, breakdown_pending: 2,
  }],
  totals: { collections: 1, work_count: 7, parsed_count: 7, new_in_latest_scan: 2, breakdown_completed: 5, breakdown_pending: 2 },
  auto_breakdown: { enabled: true, env_enabled: true, preference: true, hook_lab_enabled: true },
  platform_requests_enabled: true, adapter_mode: 'browser',
}

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(useData).mockImplementation(() => ({ data: status, error: '', loading: false, reload }))
  vi.mocked(post).mockResolvedValue({ status: 'queued', created: false } as never)
  vi.mocked(api).mockResolvedValue({ items: [{ board_id: '0123456789abcdef01234567', name: '巴黎机位', note_count: 3 }] } as never)
})

describe('小红书收藏同步面板', () => {
  it('展示登录状态、扫描新增与自动拆解进度', () => {
    render(<XhsFavoritesPanel />)
    expect(screen.getByText('已保存登录会话')).toBeInTheDocument()
    expect(screen.getByText('作品 7')).toBeInTheDocument()
    expect(screen.getByText('本次新增 2')).toBeInTheDocument()
    expect(screen.getByText('已拆解 5/7')).toBeInTheDocument()
    expect(screen.getByText('待拆解 2')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '关闭自动拆解' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('一键同步我的收藏并切换自动拆解开关', async () => {
    render(<XhsFavoritesPanel />)
    fireEvent.click(screen.getByRole('button', { name: '同步我的收藏' }))
    await waitFor(() => expect(post).toHaveBeenCalledWith('/xhs/favorites/sync', { kind: 'favorites' }))
    fireEvent.click(screen.getByRole('button', { name: '关闭自动拆解' }))
    await waitFor(() => expect(post).toHaveBeenCalledWith('/xhs/favorites/auto-breakdown', { enabled: false }))
  })

  it('读取收藏专辑并同步指定专辑', async () => {
    render(<XhsFavoritesPanel />)
    fireEvent.click(screen.getByRole('button', { name: '收藏专辑' }))
    await waitFor(() => expect(api).toHaveBeenCalledWith('/xhs/favorites/boards'))
    expect(await screen.findByText('巴黎机位')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '同步该专辑' }))
    await waitFor(() => expect(post).toHaveBeenCalledWith('/xhs/favorites/sync', {
      kind: 'board', board_id: '0123456789abcdef01234567', display_name: '巴黎机位',
    }))
  })
})