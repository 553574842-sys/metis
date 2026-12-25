import { useEffect, useState } from 'react'
import { Moon, Sun } from 'lucide-react'

export type Theme = 'light' | 'dark'

const STORAGE_KEY = 'metis-theme'

export function systemTheme(): Theme {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return 'light'
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function resolveInitialTheme(): Theme {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY)
    if (saved === 'light' || saved === 'dark') return saved
  } catch { /* storage unavailable */ }
  return systemTheme()
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

function readStoredTheme(): Theme | null {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY)
    return saved === 'light' || saved === 'dark' ? saved : null
  } catch { return null }
}

export function useTheme() {
  const [theme, setThemeState] = useState<Theme>(() => resolveInitialTheme())

  useEffect(() => {
    applyTheme(theme)
  }, [theme])

  // Follow OS appearance only while the user has not chosen a manual override.
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => {
      if (!readStoredTheme()) setThemeState(media.matches ? 'dark' : 'light')
    }
    media.addEventListener?.('change', onChange)
    return () => media.removeEventListener?.('change', onChange)
  }, [])

  const setTheme = (next: Theme) => {
    applyTheme(next)
    try { window.localStorage.setItem(STORAGE_KEY, next) } catch { /* ignore */ }
    setThemeState(next)
  }

  return { theme, setTheme }
}

export function ThemeToggle() {
  const { theme, setTheme } = useTheme()
  return (
    <div className="theme-toggle" role="group" aria-label="外观模式">
      <button
        type="button"
        className={theme === 'light' ? 'selected' : ''}
        aria-label="浅色模式"
        aria-pressed={theme === 'light'}
        title="浅色模式"
        onClick={() => setTheme('light')}
      ><Sun size={16} aria-hidden="true" /></button>
      <button
        type="button"
        className={theme === 'dark' ? 'selected' : ''}
        aria-label="深色模式"
        aria-pressed={theme === 'dark'}
        title="深色模式"
        onClick={() => setTheme('dark')}
      ><Moon size={15} aria-hidden="true" /></button>
    </div>
  )
}
