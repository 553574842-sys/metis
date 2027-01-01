import { useData } from './hooks'
import { rememberPlatforms, type PlatformInfo } from './platformLabels'

export type { PlatformInfo }

const fallback: PlatformInfo[] = [
  { id: 'douyin', label: '抖音', auth_kind: 'browser_session', adapter_kind: 'builtin_browser', implemented: true, manual_import: true, icon: 'douyin' },
  { id: 'xiaohongshu', label: '小红书', auth_kind: 'browser_session', adapter_kind: 'builtin_browser', implemented: true, manual_import: true, icon: 'xiaohongshu' },
]

export function usePlatforms(implementedOnly = true) {
  const registry = useData<{ items: PlatformInfo[] }>('/platforms/registry', 0, true, false)
  const items = registry.data?.items?.length ? registry.data.items : fallback
  rememberPlatforms(registry.data?.items)
  return { ...registry, items: implementedOnly ? items.filter(item => item.implemented) : items }
}
