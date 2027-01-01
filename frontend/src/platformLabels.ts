export type PlatformInfo = {
  id: string
  label: string
  auth_kind: string
  adapter_kind: string
  implemented: boolean
  manual_import: boolean
  icon: string
  external_tools?: { name: string; version: string; license: string; optional: boolean }[]
  notes?: string
}

let labels: Record<string, string> = { douyin: '抖音', xiaohongshu: '小红书', shipinhao: '视频号' }

export function rememberPlatforms(items: PlatformInfo[] | undefined) {
  if (!items?.length) return
  labels = { ...labels, ...Object.fromEntries(items.map(item => [item.id, item.label])) }
}

export function platformLabel(value: string) {
  return labels[value] ?? value
}
