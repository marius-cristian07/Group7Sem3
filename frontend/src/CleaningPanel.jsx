import { useEffect, useRef, useState } from 'react'
import { api, requestId } from './api'

// a new schedule starts as weekdays from six in the evening to six in the morning
const initial = {scope:{all:true}, timezone:'Europe/Copenhagen', weekdays:[1,2,3,4,5],
  start_local:'18:00', end_local:'06:00', raise_mm:1150, return_mm:720, active:true}
const days = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun']
// shows a time in copenhagen time
export const stamp = value => value ? new Date(value).toLocaleString('en-GB',{timeZone:'Europe/Copenhagen',
  weekday:'short', day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'}) : '—'

// managers create edit enable disable and delete cleaning schedules
export default function CleaningPanel({token, setSelected}) {
  const [form,setForm] = useState(initial)
  const [editing,setEditing] = useState('')
  const [schedules,setSchedules] = useState(null)
  const [preview,setPreview] = useState(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [revision,refresh] = useState(0)
  const [confirming,setConfirming] = useState('')
  const retry = useRef({})
  function field(key,value) { setForm(old=>({...old,[key]:value})) }
  useEffect(()=>{
    const controller = new AbortController()
    api('schedules',{signal:controller.signal}).then(v=>setSchedules(v.items)).catch(e=>{if (!controller.signal.aborted) setError(e.message)})
    return ()=>controller.abort()
  },[revision])
  useEffect(()=>{
    const controller = new AbortController()
    // asks for the next window shortly after the form stops changing
    const timer=setTimeout(()=>api('schedules/preview',{method:'POST',token,body:form,signal:controller.signal})
      .then(setPreview).catch(()=>{if (!controller.signal.aborted) setPreview(null)}),200)
    return ()=>{clearTimeout(timer); controller.abort()}
  },[form,token])
  useEffect(()=>{
    // delete asks once
    // the first press arms it for five seconds and the second deletes
    if (!confirming) return
    const timer=setTimeout(()=>setConfirming(''),5000)
    return ()=>clearTimeout(timer)
  },[confirming])
  // sends a change and reuses the same request id if the same change is retried
  async function send(path,body,method='POST',idempotent=false) {
    setBusy(path+method); setError('')
    const fingerprint=JSON.stringify([path,body])
    try {
      if (idempotent) {
        retry.current[fingerprint] ||= requestId()
        body={...body,client_request_id:retry.current[fingerprint]}
      }
      const result=await api(path,{method,token,body})
      delete retry.current[fingerprint]
      if (result?.run_id) setSelected(result.run_id)
      if (result?.schedule_id) setEditing(result.schedule_id)
      if (method === 'PUT' && body) field('active', body.active)
      if (method === 'DELETE') {setEditing(''); setForm(initial); setConfirming('')}
      refresh(r=>r+1)
    } catch(e) {setError(e.message)}
    finally {setBusy(false)}
  }
  const list = schedules ?? []
  const current = list.find(s=>s.schedule_id===editing)
  const save = editing ? ['schedules/'+editing,'PUT'] : ['schedules','POST']
  return <section className="cleaning" aria-label="Cleaning schedules">
    <header className="section-head"><h2>Cleaning schedules</h2></header>
    <p className="meta">{!schedules ? (error ? null : 'Loading schedules…') : list.length
      ? list.filter(s=>s.active).length + ' of ' + list.length + ' active.'
      : 'None yet. A schedule raises every desk for the cleaners and returns it afterwards.'}</p>
    {list.length > 0 && <div className="schedule-pick"><label>Schedule <select value={editing} onChange={e=>{
      const s=list.find(row=>row.schedule_id===e.target.value)
      setEditing(e.target.value)
      setConfirming('')
      if (s) {const {schedule_id,preview,...settings}=s; setForm({...settings, scope:{all:true}})} else setForm(initial)
    }}><option value="">New schedule</option>{list.map(s=><option key={s.schedule_id} value={s.schedule_id}>
      {s.scope.zone || 'All desks'} · {s.start_local}–{s.end_local} · {s.weekdays.map(d=>days[d-1]).join(', ')}{s.active?'':' (disabled)'}
    </option>)}</select></label>
      {current && <>
        <button className={current.active ? 'secondary' : ''} disabled={!!busy} aria-busy={busy==='schedules/'+editing+'PUT'}
          onClick={()=>{
            const {schedule_id,preview,...settings}=current
            send('schedules/'+editing,{...settings,scope:{all:true},active:!current.active},'PUT')
          }}>{current.active ? 'Disable schedule' : 'Enable schedule'}</button>
        <button className="cancel" disabled={!!busy} aria-busy={busy==='schedules/'+editing+'DELETE'}
          onClick={()=>confirming===editing ? send('schedules/'+editing,undefined,'DELETE') : setConfirming(editing)}>
          {confirming===editing ? 'Confirm delete' : 'Delete schedule'}</button>
      </>}
    </div>}
    <section className="schedule-edit" aria-label={editing ? 'Edit schedule' : 'New schedule'}>
      <h3>{editing ? 'Edit schedule' : 'New schedule'}</h3>
      <form key={editing} className="schedule-form" onSubmit={e=>{e.preventDefault(); send(save[0],form,save[1])}}>
        <fieldset className="days"><legend>Days</legend>{days.map((d,i)=><label key={d} className="day"><input type="checkbox" checked={form.weekdays.includes(i+1)}
          onChange={e=>field('weekdays',e.target.checked?[...form.weekdays,i+1].sort():form.weekdays.filter(x=>x!==i+1))}/>{d}</label>)}</fieldset>
        {[['start_local','Starts'],['end_local','Ends']].map(([key,label])=><label key={key}>{label} <input required type="time" value={form[key]} onChange={e=>field(key,e.target.value)}/></label>)}
        {[['raise_mm','Raise to (mm)'],['return_mm','Return to (mm)']].map(([key,label])=><label key={key}>{label} <input required type="number" min="680" max="1320" value={form[key]} onChange={e=>field(key,e.target.valueAsNumber || '')}/></label>)}
        <button disabled={!!busy || !preview} aria-busy={busy===save[0]+save[1]}>Save schedule</button>
        <p className="preview">{preview ? 'Next: '+stamp(preview.start_utc)+' – '+stamp(preview.end_utc)+(preview.adjustment?' ('+preview.adjustment+')':'')
          : <span className="tone-warning-text">Choose at least one day, valid times and heights.</span>}</p>
      </form>
    </section>
    {error && <p role="alert">{error}</p>}
  </section>
}
