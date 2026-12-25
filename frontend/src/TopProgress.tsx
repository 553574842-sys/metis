import { useEffect, useState } from 'react'
import { pendingLoads, subscribeLoads } from './loading'

export function TopProgress() {
  const [count, setCount] = useState(pendingLoads)
  const [visible, setVisible] = useState(false)
  useEffect(() => subscribeLoads(setCount), [])
  const active = count > 0
  useEffect(() => {
    if (!active) { setVisible(false); return }
    // Avoid flashing the bar for requests that finish almost immediately.
    const timer = setTimeout(() => setVisible(true), 110)
    return () => clearTimeout(timer)
  }, [active])
  return <div className={`top-progress${visible && active ? ' visible' : ''}`} role={active ? 'progressbar' : undefined} aria-label={active ? '正在加载' : undefined} aria-hidden={!active}>
    <span />
  </div>
}
