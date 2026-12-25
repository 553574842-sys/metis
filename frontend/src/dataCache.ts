// Small in-memory SWR cache for GET responses. Survives route changes within the tab,
// cleared whenever the signed-in session changes or is invalidated.
const MAX_ENTRIES = 80
const cache = new Map<string, unknown>()

export function readCache<T>(path: string): T | undefined {
  if (!cache.has(path)) return undefined
  const value = cache.get(path)
  cache.delete(path)
  cache.set(path, value)
  return value as T
}

export function writeCache<T>(path: string, value: T) {
  cache.delete(path)
  cache.set(path, value)
  while (cache.size > MAX_ENTRIES) cache.delete(cache.keys().next().value as string)
}

export function clearDataCache() {
  cache.clear()
}
