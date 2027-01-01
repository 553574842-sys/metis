import { describe, expect, it } from 'vitest'
import { platformLabel, rememberPlatforms } from './platformLabels'

describe('平台名称来自注册表', () => {
  it('未知平台显示原始标识，而不是小红书', () => {
    expect(platformLabel('douyin')).toBe('抖音')
    expect(platformLabel('xiaohongshu')).toBe('小红书')
    expect(platformLabel('youtube')).toBe('youtube')
    rememberPlatforms([{ id: 'youtube', label: 'YouTube', auth_kind: 'none', adapter_kind: 'oss_wrapper', implemented: false, manual_import: true, icon: 'youtube' }])
    expect(platformLabel('youtube')).toBe('YouTube')
  })
})
