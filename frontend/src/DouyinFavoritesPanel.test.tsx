import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { DouyinFavoritesPanel } from './DouyinFavoritesPanel'
import { useData } from './hooks'
import { post } from './api'
vi.mock('./hooks', () => ({ useData: vi.fn() }))
vi.mock('./api', async original => ({ ...await original<typeof import('./api')>(), post: vi.fn() }))
afterEach(() => { cleanup(); vi.clearAllMocks() })
it('continues a saved page with the selected learning mode', async () => {
  const reload = vi.fn()
  vi.mocked(useData).mockReturnValue({ data: { available: true, logged_in: true, continuation: true, active: false }, error: '', loading: false, reload })
  vi.mocked(post).mockResolvedValue({ job_id: 'job' })
  render(<DouyinFavoritesPanel />)
  fireEvent.change(screen.getByLabelText('收藏学习方式'), { target: { value: 'deep' } })
  fireEvent.click(screen.getByRole('button', { name: '继续同步更早收藏' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/douyin-cli/sync-favorites', { processing_mode: 'deep' }))
  expect(reload).toHaveBeenCalledOnce()
})
