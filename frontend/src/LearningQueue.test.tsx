import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { LearningProgressPanel } from './LearningQueue'
import type { LearningStatus } from './LearningQueue'
import { useData } from './hooks'

vi.mock('./hooks', () => ({ useData: vi.fn() }))
afterEach(() => { cleanup(); vi.clearAllMocks() })

const work = { id: 'w1', platform_work_id: '12345678901', creator_id: 'c1', creator: '设计博主', title: '科技企业字母设计案例', content_type: 'video', source_url: 'https://www.douyin.com/video/12345678901', state: 'completed', knowledge_count: 1, brain_state: 'running' }
const data: LearningStatus = {
  generated_at: '2026-10-18T07:00:00Z', refresh_seconds: 5,
  run: { id: 'topic', title: '科技 LOGO 学习', phase: 'visual_review', phase_label: '核对视频画面', snapshot_at: null, has_inventory: true, record_warning: null },
  runs: [{ id: 'topic', title: '科技 LOGO 学习' }, { id: 'other', title: '其他学习任务' }],
  creators: [{ id: 'c1', name: '设计博主', profile_url: '', inventoried: 126, videos: 126, images: 0, selected: 13, completed: 11, knowledge_count: 81 }],
  counts: { inventoried: 126, reviewed: 126, review_total: 126, pending_review: 20, excluded: 104, selected: 13, completed: 11, failed: 1, knowledge: 81, brain_completed: 2, brain_total: 11 },
  activities: [{ ...work, stage: '转写视频音轨', live: true, observed_at: '2026-10-18T07:00:00Z', job_id: 'job1' },
    { ...work, id: 'brain-activity', platform_work_id: '12345678903', stage: '同步神经元知识', live: true, observed_at: '2026-10-18T07:00:00Z', job_id: 'job2' },
    { ...work, id: null, platform_work_id: '12345678902', stage: '最近核对视频画面', live: false, observed_at: '2026-10-18T06:59:00Z', job_id: null }],
  works: [work], pending_review: [{ ...work, id: null, platform_work_id: '12345678902' }],
  knowledge: { total: 1, offset: 0, limit: 12, items: [] },
}

const richWorks = [work,
  { ...work, id: 'capture', title: '待采集作品', state: 'pending_capture', brain_state: 'not_started' },
  { ...work, id: 'analyze', title: '待解析作品', state: 'pending_analysis', brain_state: 'not_started' },
  { ...work, id: 'retry', title: '失败后重试作品', state: 'failed_retryable', brain_state: 'not_started', next_retry_at: '2026-10-22T16:41:50Z', error: '等待服务恢复' },
  { ...work, id: 'sync', title: '待同步作品', brain_state: 'queued' },
  { ...work, id: 'blocked', title: '已暂停作品', state: 'failed_retryable', next_retry_at: null, error: '等待确认已导入的片段' },
  { ...work, id: 'done', title: '已完成作品', brain_state: 'completed' },
]

describe('资料库顶部的学习进度面板', () => {
  it('展示进度摘要和队列数量，任务列表默认收起', () => {
    const reload = vi.fn()
    vi.mocked(useData).mockReturnValue({ data, error: '', loading: false, reload })
    render(<MemoryRouter><LearningProgressPanel /></MemoryRouter>)
    const panel = within(screen.getByRole('region', { name: '学习进度' }))
    expect(panel.getByText('学习进度')).toBeInTheDocument()
    expect(panel.getByText('已入库作品').parentElement).toHaveTextContent('已入库作品11 / 13')
    expect(panel.getByText('已生成知识').parentElement).toHaveTextContent('已生成知识81')
    expect(panel.getByText('待画面确认').parentElement).toHaveTextContent('待画面确认20')
    expect(panel.getByRole('tab', { name: '队列 1' })).toHaveAttribute('aria-selected', 'false')
    expect(panel.getByRole('tab', { name: '需处理 0' })).toBeInTheDocument()
    expect(panel.getByRole('tab', { name: '已完成 0' })).toBeInTheDocument()
    expect(panel.getByText(/处理中 1/)).toBeInTheDocument()
    expect(panel.queryByText('转写视频音轨')).not.toBeInTheDocument()
    fireEvent.click(panel.getByRole('button', { name: '刷新学习进度' }))
    expect(reload).toHaveBeenCalledOnce()
  })

  it('点开队列页签后列出等待、重试与运行中的任务，并可收起', () => {
    vi.mocked(useData).mockReturnValue({ data: { ...data, works: richWorks }, error: '', loading: false, reload: vi.fn() })
    render(<MemoryRouter><LearningProgressPanel /></MemoryRouter>)
    const panel = within(screen.getByRole('region', { name: '学习进度' }))
    fireEvent.click(panel.getByRole('tab', { name: '队列 4' }))
    expect(panel.getByRole('tab', { name: '队列 4' })).toHaveAttribute('aria-selected', 'true')
    expect(panel.getByText('等待采集素材')).toBeInTheDocument()
    expect(panel.getByText('等待内容解析')).toBeInTheDocument()
    expect(panel.getByText('等待处理重试')).toBeInTheDocument()
    expect(panel.getByText('转写视频音轨')).toBeInTheDocument()
    expect(panel.getByText('下次重试 00:41:50')).toBeInTheDocument()
    expect(panel.queryByText(/脑图|神经元/)).not.toBeInTheDocument()
    expect(panel.getByRole('link', { name: '失败后重试作品' })).toHaveAttribute('href', '/works?work=retry')
    expect(panel.queryByText('已暂停作品')).not.toBeInTheDocument()
    expect(panel.queryByText('待同步作品')).not.toBeInTheDocument()
    expect(panel.queryByText('已完成作品')).not.toBeInTheDocument()
    fireEvent.click(panel.getByRole('tab', { name: '需处理 1' }))
    expect(panel.getByRole('link', { name: '已暂停作品' })).toBeInTheDocument()
    expect(panel.getByText('等待确认已导入的片段')).not.toBeVisible()
    fireEvent.click(panel.getByText('查看原因'))
    expect(panel.getByText('等待确认已导入的片段')).toBeVisible()
    fireEvent.click(panel.getByRole('tab', { name: '已完成 2' }))
    expect(panel.getByRole('link', { name: '已完成作品' })).toBeInTheDocument()
    expect(panel.getAllByText('知识已入库').length).toBeGreaterThan(0)
    fireEvent.click(panel.getByRole('button', { name: '收起' }))
    expect(panel.queryByText('已完成作品')).not.toBeInTheDocument()
    expect(panel.getByRole('tab', { name: '已完成 2' })).toHaveAttribute('aria-selected', 'false')
  })

  it('需处理任务每页最多 8 条', () => {
    vi.mocked(useData).mockReturnValue({ data: { ...data, activities: [], works: Array.from({ length: 10 }, (_, i) =>
      ({ ...work, id: `failed-${i}`, title: `暂停作品${i + 1}`, state: 'failed_retryable', next_retry_at: null })) }, error: '', loading: false, reload: vi.fn() })
    render(<MemoryRouter><LearningProgressPanel /></MemoryRouter>)
    const panel = within(screen.getByRole('region', { name: '学习进度' }))
    fireEvent.click(panel.getByRole('tab', { name: '需处理 10' }))
    expect(panel.getAllByRole('listitem')).toHaveLength(8)
    expect(panel.getByText('1–8 / 10')).toBeInTheDocument()
    fireEvent.click(panel.getByRole('button', { name: '下一页' }))
    expect(panel.getAllByRole('listitem')).toHaveLength(2)
    expect(panel.getByRole('link', { name: '暂停作品10' })).toBeInTheDocument()
  })

  it('空队列给出状态说明，切换学习任务会按 run_id 重新读取', () => {
    vi.mocked(useData).mockReturnValue({ data: { ...data, activities: [], works: [] }, error: '', loading: false, reload: vi.fn() })
    render(<MemoryRouter><LearningProgressPanel /></MemoryRouter>)
    const panel = within(screen.getByRole('region', { name: '学习进度' }))
    expect(vi.mocked(useData).mock.calls[0][0]).toContain('run_id=all&')
    fireEvent.click(panel.getByRole('tab', { name: '队列 0' }))
    expect(panel.getByText('当前没有处理或等待的任务')).toBeVisible()
    fireEvent.change(panel.getByRole('combobox', { name: '选择学习任务' }), { target: { value: 'other' } })
    expect(vi.mocked(useData).mock.calls.at(-1)?.[0]).toContain('run_id=other&')
  })
})
