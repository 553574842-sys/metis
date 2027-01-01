import { useState } from 'react'
import type { ReactNode } from 'react'
import { FileText, Heart, Image as ImageIcon, Info, Music2, Play, Video } from 'lucide-react'
import { splitTitleTags } from './titleTags'

export function shortTitle(title: string): string {
  const { text } = splitTitleTags(title)
  const clean = (text || title || '未命名作品').replace(/\s+/g, ' ').trim()
  return clean.length > 32 ? clean.slice(0, 31).trimEnd() + '…' : clean
}

function hashHue(value: string): number {
  let hash = 0
  for (let i = 0; i < value.length; i++) hash = (hash * 31 + value.charCodeAt(i)) % 360
  return hash
}

const platformMeta: Record<string, { label: string; className: string; Icon: typeof Music2 }> = {
  douyin: { label: '抖音', className: 'is-douyin', Icon: Music2 },
  xiaohongshu: { label: '小红书', className: 'is-xhs', Icon: Heart },
  shipinhao: { label: '视频号', className: 'is-shipinhao', Icon: Play },
  youtube: { label: 'YouTube', className: 'is-other', Icon: Play },
  bilibili: { label: 'B站', className: 'is-other', Icon: Play },
  twitter: { label: 'X', className: 'is-other', Icon: FileText },
  instagram: { label: 'Instagram', className: 'is-other', Icon: ImageIcon },
  tiktok: { label: 'TikTok', className: 'is-other', Icon: Music2 },
  wechat_mp: { label: '微信公众号', className: 'is-other', Icon: FileText },
  xiaoyuzhou: { label: '小宇宙', className: 'is-other', Icon: Music2 },
  apple_podcasts: { label: 'Apple Podcasts', className: 'is-other', Icon: Music2 },
  reddit: { label: 'Reddit', className: 'is-other', Icon: FileText },
}

export function PlatformIcon({ platform, size = 18 }: { platform: string; size?: number }) {
  const meta = platformMeta[platform]
  const Icon = meta?.Icon ?? Video
  const label = meta?.label ?? platform
  return <span className={`platform-icon ${meta?.className ?? 'is-other'}`} style={{ width: size, height: size }}
    role="img" aria-label={label} title={label}>
    <Icon size={Math.round(size * 0.58)} strokeWidth={2.4} aria-hidden="true" />
  </span>
}

export function Avatar({ name, size = 24 }: { name: string; size?: number }) {
  const clean = (name || '未知').replace('演示 · ', '').trim()
  const hue = 232 + (hashHue(clean) % 44)
  return <span className="visual-avatar" style={{ width: size, height: size, fontSize: Math.round(size * 0.44),
    background: `hsl(${hue} 40% 52%)` }}
    title={clean} aria-label={clean} role="img">{clean.slice(0, 1)}</span>
}

const typeIcons: Record<string, typeof Video> = { video: Video, image: ImageIcon, image_text: ImageIcon, text: FileText, article: FileText }

export function Cover({ src, title = '', platform, contentType = 'video', size = 'card', className = '' }: {
  src?: string | null; title?: string; platform?: string; contentType?: string; size?: 'card' | 'thumb' | 'banner' | 'mini'; className?: string
}) {
  const [failed, setFailed] = useState(false)
  const hue = 232 + (hashHue(title || 'metis') % 48)
  const Icon = typeIcons[contentType] ?? FileText
  const showImage = Boolean(src) && !failed
  const style = { background: `hsl(${hue} 26% 34%)` }
  return <span className={`cover cover-${size} ${className}`.trim()} style={style}>
    {showImage ? <img src={src!} alt="" loading="lazy" onError={() => setFailed(true)} /> :
      <span className="cover-fallback" aria-hidden="true"><Icon size={size === 'card' || size === 'banner' ? 28 : 18} strokeWidth={1.5} /></span>}
    {platform && <span className="cover-platform"><PlatformIcon platform={platform} size={size === 'mini' ? 12 : 16} /></span>}
  </span>
}

export type DotTone = 'success' | 'pending' | 'danger' | 'muted' | 'info'

export function StatusDot({ tone, label }: { tone: DotTone; label: string }) {
  return <span className={`status-dot is-${tone}`} role="img" aria-label={label} title={label} />
}

export function stateTone(state: string): DotTone {
  if (state === 'completed') return 'success'
  if (state === 'failed_retryable' || state === 'failed') return 'danger'
  if (state === 'pending_capture' || state === 'pending_analysis') return 'muted'
  return 'pending'
}

export function InfoTip({ children, label = '说明' }: { children: ReactNode; label?: string }) {
  const [open, setOpen] = useState(false)
  return <span className={`info-tip${open ? ' is-open' : ''}`} onMouseLeave={() => setOpen(false)}>
    <button type="button" className="info-tip-btn" aria-label={label} title={label} aria-expanded={open}
      onClick={event => { event.stopPropagation(); setOpen(value => !value) }} onBlur={() => setOpen(false)}>
      <Info size={14} aria-hidden="true" />
    </button>
    <span className="info-tip-pop" role="tooltip">{children}</span>
  </span>
}

export function IconButton({ label, onClick, children, className = '', disabled = false }: {
  label: string; onClick?: () => void; children: ReactNode; className?: string; disabled?: boolean
}) {
  return <button type="button" className={`icon-button visual-icon-button ${className}`.trim()} aria-label={label} title={label}
    disabled={disabled} onClick={onClick}>{children}</button>
}
