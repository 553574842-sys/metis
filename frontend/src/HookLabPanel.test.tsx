import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { HookLabPanel } from './HookLabPanel'
import { useData } from './hooks'
import { post } from './api'

vi.mock('./hooks', () => ({ useData: vi.fn() }))
vi.mock('./api', async () => ({ ...await vi.importActual('./api'), post: vi.fn() }))
const reload = vi.fn()

const completed = {
  id: 'h1', status: 'completed', provider: 'openai', model: 'text-model', error: null, source_stale: false,
  output: {
    hook: { hook_type: 'question', hook_text: '为什么你的笔记没人看？', strength: 4, why_it_works: '首句直接点名痛点，适合目标读者快速对号入座。', optimization: '把人群再具体化。' },
    script_structure: [
      { section: 'Hook', time_estimate: '0-3s', content: '抛出问题', role: 'hook', retention_note: '前 3 秒给出冲突。' },
      { section: '正文', time_estimate: '3-30s', content: '给出方法', role: 'solution', retention_note: '信息密度适中。' },
    ],
    style_tags: { presentation: ['image_text'], content_type: ['educational'], emotion: ['好奇'] },
    viral_reasons: [{ reason: '标题用提问制造好奇缺口。', evidence: '依据标题原文。' }],
    rewrite_directions: [{
      angle: '换成职场新人视角', hook_example: '刚做小红书的新人，第一条笔记为什么没人看？', suitable_platforms: ['xiaohongshu', 'shipinhao'],
      adaptations: {
        xiaohongshu: { title: '新号第一条笔记为什么没人看', hook: '别再直接发产品图了', body_tip: '先说结论，再列三步。', hashtags: ['#小红书运营'] },
        shipinhao: { hook: '为什么你的第一条视频没人看完？', spoken_opening: '大家好，今天讲一个新号常见的问题。', caption_tip: '配文一句话总结。' },
      },
    }],
    limitations: ['未提供互动数据，不计算互动率。'],
    full_text: '这是一段完整的视频口播文案，从开头一直写到结尾。', full_text_label: '完整视频文案（语音转写）', full_text_kind: 'transcript',
  },
}

afterEach(cleanup)

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(post).mockResolvedValue({})
  vi.mocked(useData).mockImplementation(() => ({ data: { enabled: true, supported: true, hook_lab: null }, error: '', loading: false, reload }))
})

describe('爆款拆解', () => {
  it('针对当前作品排队生成拆解', async () => {
    render(<HookLabPanel workId="work1" />)
    fireEvent.click(screen.getByRole('button', { name: '开始爆款拆解' }))
    await waitFor(() => expect(post).toHaveBeenCalledExactlyOnceWith('/works/work1/hook-lab'))
  })

  it('展示 Hook、脚本结构、爆款原因和小红书 / 视频号改写适配', () => {
    vi.mocked(useData).mockImplementation(() => ({ data: { enabled: true, supported: true, hook_lab: completed }, error: '', loading: false, reload }))
    render(<HookLabPanel workId="work1" />)
    expect(screen.getByText(/提问 · 强度 4\/5/)).toBeInTheDocument()
    expect(screen.getAllByText(/为什么你的笔记没人看|为什么你的笔记没人看？/).length).toBeGreaterThan(0)
    expect(screen.getByText('标题用提问制造好奇缺口。')).toBeInTheDocument()
    expect(screen.getByText('新号第一条笔记为什么没人看')).toBeInTheDocument()
    expect(screen.getByText('大家好，今天讲一个新号常见的问题。')).toBeInTheDocument()
    expect(screen.getByText('未提供互动数据，不计算互动率。')).toBeInTheDocument()
    expect(screen.getByText('完整视频文案（语音转写）')).toBeInTheDocument()
    expect(screen.getByText('这是一段完整的视频口播文案，从开头一直写到结尾。')).toBeInTheDocument()
  })

  it('未完成解析时不显示拆解按钮', () => {
    vi.mocked(useData).mockImplementation(() => ({ data: { enabled: true, supported: false, hook_lab: null }, error: '', loading: false, reload }))
    render(<HookLabPanel workId="work1" />)
    expect(screen.queryByRole('button', { name: '开始爆款拆解' })).not.toBeInTheDocument()
    expect(screen.getByText('先完成作品解析，再进行爆款拆解。')).toBeInTheDocument()
  })
})
