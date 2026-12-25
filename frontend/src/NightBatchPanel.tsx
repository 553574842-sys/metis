import { useState } from 'react'
import { Moon, Square } from 'lucide-react'
import { post } from './api'
import { useData } from './hooks'
import { Badge, ErrorBox } from './components'

type Batch = {
  id: string; creator: string; phase: string; maximum: number; selected: number; completed: number
  knowledge_count: number; failed: number
  deadline: string; sleep_prevention_active: boolean; last_error_message: string | null
}

export function NightBatchPanel() {
  const { data, error, reload } = useData<{ items: Batch[] }>('/night-batches', 5000)
  const [busy, setBusy] = useState(false), [failure, setFailure] = useState('')
  const batch = data?.items[0]
  if (!batch) return error ? <ErrorBox error={error} /> : null
  const active = !['stopped', 'time_limit'].includes(batch.phase) && batch.phase !== 'finished'
  if (!active) return null
  const phase = ({ selecting: '选取中', processing: '处理中', paused: '已暂停', stopped: '已停止', time_limit: '已到时', finished: '已完成' } as Record<string, string>)[batch.phase] ?? batch.phase
  async function stop() {
    setBusy(true); setFailure('')
    try { await post('/night-batches/' + batch!.id + '/stop'); reload() }
    catch (reason) { setFailure((reason as Error).message) }
    finally { setBusy(false) }
  }
  return <section className="panel compact-batch" aria-label="夜间视频批次">
    <div className="section-header"><h2><Moon size={16} />夜间采集 · {batch.creator}</h2>
      <div className="actions"><Badge>{phase}</Badge>
        <button className="button small" disabled={busy} onClick={stop}><Square size={13} />停止</button></div>
    </div>
    <div className="sync-progress"><span>已完成 {batch.completed}/{batch.selected}</span><span>知识 {batch.knowledge_count}</span>{batch.failed > 0 && <span>失败 {batch.failed}</span>}</div>
    <ErrorBox error={failure || error || batch.last_error_message || ''} />
  </section>
}