import { useEffect, useState } from 'react'
import { api } from './api'
import { stamp } from './CleaningPanel'

// what happened to each desk in plain words
// a known reason says more than the state so it wins
const because = {
  already_at_target: 'Already at that height',
  warning_device_busy: "Didn't move because the Pico was busy",
  device_offline_or_unmapped: "Didn't move because the desk isn't connected",
  receipt_timeout: "Didn't move because the warning wasn't seen in time",
  raise_not_completed: 'Not lowered because it never went up',
  intervening_change: 'Left alone because someone moved it in the meantime',
  missed_raise: 'Skipped because the start time was missed',
  manager_unavailable: 'Skipped because no manager was signed in',
  nonexistent_start: "Skipped because that start time doesn't exist that day",
  browser_cancel: 'Cancelled before it moved', device_cancel: 'Cancelled before it moved',
  settle_timeout: 'Not sure it moved. Check the desk', observations_interrupted: 'Not sure it moved. Check the desk',
  reservation_without_result: 'Not sure it moved. Check the desk',
  manager_reconciled: 'Checked by a manager',
}
// the fallback text for each move state
const outcome = {
  pending: 'Waiting to start', warning: 'Warning whoever is at the desk', countdown: 'About to move',
  dispatch_reserved: 'Moving now', moving: 'Moving now', completed: 'Reached the height',
  no_op: 'Already at that height', cancelled: 'Cancelled before it moved', blocked: "Didn't move",
  failed: 'Stopped by a desk error', uncertain: 'Not sure it moved. Check the desk',
  reviewed: 'Checked by a manager', skipped: 'Skipped',
}
const deskStates = ['stale', 'offline', 'unknown', 'moving', 'error']
export function describe(state, reason) {
  if (state === 'failed') return outcome.failed
  if (because[reason]) return because[reason]
  if (deskStates.includes(reason)) return "Didn't move because the desk was " + reason
  return outcome[state] ?? state.replaceAll('_', ' ')
}
const tones = {blocked: 'danger', failed: 'danger', uncertain: 'warning', skipped: 'warning'}
// notes about the whole run
const runNotes = {
  return_decision_required: 'The return is overdue. Approve it to lower the desks.',
  return_authorized: 'Return approved.',
  missed_raise: 'Skipped because the start time was missed.',
  manager_unavailable: 'Skipped because no manager was signed in.',
  adjusted_return: 'The return time was adjusted to fit the day.',
}
const legName = {raise: 'Up', return: 'Back down'}

// the recent moves panel that shows each desk of a group move or cleaning run
// refreshes every one and a half seconds
export default function OperationResults({desks, token, selected, setSelected}) {
  const [runs,setRuns] = useState(null)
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
        if (!controller.signal.aborted) {setDetail(result); setRuns(list.items); setError('')}
      } catch(e) {if (!controller.signal.aborted) setError(e.message)}
      finally {if (!controller.signal.aborted) timer=setTimeout(poll,1500)}
    }
    poll()
    return ()=>{controller.abort(); clearTimeout(timer)}
  },[selected,revision])
  async function send(path) {
    setBusy(path)
    setError('')
    try {
      await api(path,{method:'POST',token})
      refresh(n=>n+1)
    } catch (e) {setError(e.message)}
    finally {setBusy(false)}
  }
  return <section className="runs" aria-label="Operation results">
    <header className="section-head"><h2>Recent moves</h2>
      {runs?.length > 1 && <select aria-label="View run" value={selected || detail?.run_id || ''} onChange={e=>setSelected(e.target.value)}>
        {runs.map(r=><option key={r.run_id} value={r.run_id}>{stamp(r.start_at)}</option>)}</select>}
    </header>
    {error && <p role="alert">{error}</p>}
    {!detail ? (runs ? <p className="empty">No group moves or cleaning runs yet. They show here from the moment they start.</p>
      : !error && <p className="meta">Loading runs…</p>)
    : <>
      {detail.reason && <p className={detail.reason === 'return_decision_required' ? 'tone-warning-text' : 'meta'}>{runNotes[detail.reason] ?? detail.reason.replaceAll('_',' ')}</p>}
      {detail.reason==='return_decision_required' && <button disabled={!!busy} aria-busy={busy==='cleaning-runs/'+detail.run_id+'/return'}
        onClick={()=>send('cleaning-runs/'+detail.run_id+'/return')}>Authorize overdue return</button>}
      <ul className="run-results">{detail.desks.map(d=><li key={d.desk_id}><strong>{desks.find(row=>row.desk_id===d.desk_id)?.name || d.desk_id}</strong>
        <div>{(detail.return_at?['raise','return']:['raise']).map(leg=><div key={leg} className="result-leg">
          <span><span className="leg-name">{detail.return_at ? legName[leg] : 'Move'}</span>{' '}
            <span className={tones[d[leg].state] ? 'tone-' + tones[d[leg].state] + '-text' : ''}>{describe(d[leg].state, d[leg].reason)}</span></span>
          {['warning','countdown'].includes(d[leg].state) && <button className="cancel" disabled={!!busy}
            aria-busy={busy==='commands/'+d[leg].command_id+'/cancel'} onClick={()=>send('commands/'+d[leg].command_id+'/cancel')}>Cancel desk</button>}</div>)}</div></li>)}</ul>
    </>}
  </section>
}
