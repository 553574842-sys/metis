import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { KnowledgePage, WorksPage } from './pages'
import { VideoSkills } from './Skills'
import type { VideoSkill } from './api'
import { useData } from './hooks'


vi.mock('./hooks', () => ({ useData: vi.fn() }))
const skill: VideoSkill = {
  status: 'pending', procedure: { executor:'reasoning', inputs:'照片',deliverable:'布光方案',checks:['冰块通透'],fallback:'补充照片',step_sources:['k1','k1'] },
  id: 'abc-123', work_id: 'video', work_title: '冰咖啡', title: '拍出通透的冰块', summary: '用逆光拍饮品',
  tags: ['布光'], steps: ['把杯子放到窗边', '调节角度'], use_when: '室内拍摄“咖啡”', origin: 'ai', platform: 'douyin',
  creator: '摄影笔记', source_mode: 'real', evidence: [{ id: 'k1', title: '打光', quote: '让光穿过冰块。' }]
}
afterEach(() => { cleanup(); vi.clearAllMocks() })

it('在知识中心筛选并展开 Skill，来源链接指向对应视频', () => {
  vi.mocked(useData).mockReturnValue({ data: { items: [skill], total: 1, tags: [{ label: '布光', count: 1 }] },
    reload: vi.fn(), loading: false, error: '' })
  render(<MemoryRouter initialEntries={['/knowledge?tab=skills']}><KnowledgePage /></MemoryRouter>)
  expect(screen.getByRole('tab', { name: 'Skill 库' })).toHaveAttribute('aria-selected', 'true')
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: '咖啡' } })
  fireEvent.click(screen.getByRole('button', { name: '搜索' }))
  fireEvent.change(screen.getByLabelText('功能标签'), { target: { value: '布光' } })
  const params = new URLSearchParams(vi.mocked(useData).mock.calls.at(-1)?.[0].split('?')[1])
  expect(params.get('tag')).toBe('布光')
  expect(params.get('q')).toBe('咖啡')
  fireEvent.click(screen.getByRole('button', {name:'步骤'}))
  expect(params.get('view')).toBe('verified')
  expect(screen.getByRole('link', {name:'下载技能包'})).toHaveAttribute('href','/api/v1/skills/abc-123/package')
  expect(screen.getByText('调节角度')).toBeVisible()
  expect(screen.getByRole('link', { name: /冰咖啡/ })).toHaveAttribute('href', '/works?work=video&work_tab=skills&skill_id=abc-123')
})

it('来源链接在视频详情展示同一条技能及原文', () => {
  const work = { id: 'video', creator_id: 'owner', creator: '摄影笔记', platform: 'douyin', title: '冰咖啡',
    body_text: '', hashtags: [], source_mode: 'real', analysis_mode: 'local', original_url: '', processing_state: 'completed',
    content_type: 'video', assets: [], segments: [], analysis: null, knowledge_items: [], jobs: [], skills: [skill] }
  vi.mocked(useData).mockImplementation(path => ({ data: path === '/works/video' ? work : { items: [], total: 0 },
    error: '', loading: false, reload: vi.fn() }))
  render(<MemoryRouter initialEntries={['/works?work=video&work_tab=skills&skill_id=abc-123']}><WorksPage /></MemoryRouter>)
  expect(screen.getByText('Skill · 1')).toHaveClass('selected')
  expect(screen.getByText(skill.title)).toBeVisible()
  expect(screen.queryByText(skill.evidence[0].quote)).toBeNull()
  fireEvent.click(screen.getByRole('button', {name:'步骤'}))
  fireEvent.click(screen.getByText('原文依据'))
  expect(screen.getByText(skill.evidence[0].quote)).toBeVisible()
  expect(screen.getByRole('link', {name: '查看全部 Skill'})).toHaveAttribute('href', '/knowledge?tab=skills')
})

it('只有带执行步骤的任务提供技能包，方法摘录不提供下载', () => {
  vi.mocked(useData).mockReturnValue({ data: { items: [{...skill,status:'reference',procedure:null}], total: 1, tags: [] }, reload:vi.fn(),loading:false,error:'' })
  render(<MemoryRouter initialEntries={['/knowledge?tab=skills&skill_view=reference']}><KnowledgePage /></MemoryRouter>)
  expect(screen.queryByRole('link', {name:'下载技能包'})).toBeNull()
  expect(screen.getByText('查看原文')).toBeVisible()
})

it('视频有 Skill 时不重复展示生成评估，试用和步骤互斥且保留输入', () => {
  render(<MemoryRouter><VideoSkills items={[skill]} analyzed workId="video" reload={vi.fn()}
    review={{action:'create',reason:'内部评估文字',distinctive:'内部方法说明'}} /></MemoryRouter>)
  expect(screen.queryByText('内部评估文字')).toBeNull()
  expect(screen.queryByText('内部方法说明')).toBeNull()
  expect(screen.queryByRole('textbox')).toBeNull()
  const trial = screen.getByRole('button', {name:'试用'})
  fireEvent.click(trial)
  fireEvent.change(screen.getByRole('textbox'), {target:{value:'新任务'}})
  fireEvent.click(screen.getByRole('button', {name:'步骤'}))
  expect(screen.queryByRole('textbox')).toBeNull()
  expect(screen.getByText('调节角度')).toBeVisible()
  fireEvent.click(trial)
  expect(screen.getByRole('textbox')).toHaveValue('新任务')
  expect(screen.queryByText('调节角度')).toBeNull()
})

it('未接工具时保留限制和步骤，隐藏不可用操作', () => {
  const external:VideoSkill = {...skill, status:'unsupported', procedure:{...skill.procedure!, executor:'external'}}
  render(<MemoryRouter><VideoSkills items={[external]} analyzed workId="video" reload={vi.fn()} /></MemoryRouter>)
  expect(screen.getByText('待接入工具')).toBeVisible()
  expect(screen.getByRole('button', {name:'步骤'})).toBeVisible()
  expect(screen.queryByRole('button', {name:'试用'})).toBeNull()
  expect(screen.queryByRole('link', {name:'下载技能包'})).toBeNull()
})
