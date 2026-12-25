// Global pending counter for route/data loading feedback. Only initial loads and
// explicit reloads register here, so background polling never flashes the bar.
let pending = 0
const listeners = new Set<(count: number) => void>()

function emit() {
  for (const listener of listeners) listener(pending)
}

export function pendingLoads() {
  return pending
}

export function subscribeLoads(listener: (count: number) => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

export function startLoad() {
  pending += 1
  emit()
  let finished = false
  return () => {
    if (finished) return
    finished = true
    pending = Math.max(0, pending - 1)
    emit()
  }
}
