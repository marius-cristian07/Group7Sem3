import { useEffect, useState } from 'react'
import { api } from './api'
import { stamp } from './CleaningPanel'

export default function OperationResults({desks, token, selected, setSelected}) {
  const [runs,setRuns] = useState([])
  const [detail,setDetail] = useState(null)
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
        const id=selected || list.items[0]?.run_id
        const result=id ? await api('cleaning-runs/'+id,options) : null
        if (!controller.signal.aborted) {setDetail(result); setRuns(list.items)}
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
  if (!detail) return error ? <p role="alert">{error}</p> : null
  return <article className="cleaning" aria-label="Operation results"><h2>Operation results</h2>{error && <p role="alert">{error}</p>}<select aria-label="View run" value={selected || detail.run_id} onChange={e=>setSelected(e.target.value)}>
      {runs.map(r=><option key={r.run_id} value={r.run_id}>{stamp(r.start_at)} · {r.run_id.slice(0,8)}</option>)}</select>
      <p>Started {stamp(detail.start_at)}{detail.return_at && ' · Return '+stamp(detail.return_at)} {detail.reason?.replaceAll('_',' ')}</p>
      {detail.reason==='return_decision_required' && <button disabled={busy} onClick={()=>send('cleaning-runs/'+detail.run_id+'/return')}>Authorize overdue return</button>}
      <ul className="run-results">{detail.desks.map(d=><li key={d.desk_id}><strong>{desks.find(row=>row.desk_id===d.desk_id)?.name || d.desk_id}</strong>
        <div>{(detail.return_at?['raise','return']:['raise']).map(leg=><div key={leg} className="result-leg"><span>{leg==='raise' && !detail.return_at?'Move':leg} · {d[leg].state} {d[leg].reason?.replaceAll('_',' ')}</span>
          {['warning','countdown'].includes(d[leg].state) && <button className="cancel" disabled={busy} onClick={()=>send('commands/'+d[leg].command_id+'/cancel')}>Cancel desk</button>}</div>)}</div></li>)}</ul>
    </article>
}
