import { useEffect, useState } from 'react'
import { api } from './api'
import { stamp } from './CleaningPanel'

export default function OperationResults({desks, token, selected}) {
  const [runs,setRuns] = useState([])
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [revision,refresh] = useState(0)
  useEffect(()=>{
    const controller=new AbortController()
    let timer
    async function poll() {
      try {
        const options={signal:controller.signal}
        const list=await api('cleaning-runs',options)
        const results=await Promise.all(list.items.map(run=>api('cleaning-runs/'+run.run_id,options)))
        if (!controller.signal.aborted) {setRuns(results); setError('')}
      } catch(e) {if (!controller.signal.aborted) setError(e.message)}
      finally {if (!controller.signal.aborted) timer=setTimeout(poll,1500)}
    }
    poll()
    return ()=>{controller.abort(); clearTimeout(timer)}
  },[selected,revision])
  async function send(path) {
    setBusy(true)
    setError('')
    try {
      await api(path,{method:'POST',token})
      refresh(n=>n+1)
    } catch (e) {setError(e.message)}
    finally {setBusy(false)}
  }
  if (!runs.length && !error) return null
  return <article className="cleaning" aria-label="Operation results"><h2>Operation results</h2>
    {error && <p role="alert">{error}</p>}
    {runs.map(detail=><section key={detail.run_id}>
      <p>Started {stamp(detail.start_at)}{detail.return_at && ' · Return '+stamp(detail.return_at)} {detail.reason?.replaceAll('_',' ')}</p>
      {detail.reason==='return_decision_required' && <button disabled={busy} onClick={()=>send('cleaning-runs/'+detail.run_id+'/return')}>Authorize overdue return</button>}
      <ul>{detail.desks.map(d=><li key={d.desk_id}><strong>{desks.find(row=>row.desk_id===d.desk_id)?.name || d.desk_id}</strong>
        {(detail.return_at?['raise','return']:['raise']).map(leg=><div key={leg}>{leg==='raise' && !detail.return_at?'Move':leg} · {d[leg].state} {d[leg].reason?.replaceAll('_',' ')}
          {d[leg].state==='completed' && <span> / Requested {d[leg].target_mm} mm / Observed {d[leg].observed_mm ?? 'unknown'} mm / {stamp(d[leg].settled_at)}</span>}
          {['warning','countdown'].includes(d[leg].state) && <button disabled={busy} onClick={()=>send('commands/'+d[leg].command_id+'/cancel')}>Cancel desk</button>}</div>)}</li>)}</ul>
    </section>)}
  </article>
}
