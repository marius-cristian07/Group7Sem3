import { useEffect, useRef, useState } from 'react'
import { api, requestId } from './api'

const initial = {scope:{all:true}, timezone:'Europe/Copenhagen', weekdays:[1,2,3,4,5],
  start_local:'18:00', end_local:'06:00', raise_mm:1150, return_mm:720, active:true}
const days = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun']
export const stamp = value => value ? new Date(value).toLocaleString('en-GB',{timeZone:'Europe/Copenhagen'}) : '—'

export default function CleaningPanel({token, setSelected}) {
  const [form,setForm] = useState(initial)
  const [editing,setEditing] = useState('')
  const [schedules,setSchedules] = useState([])
  const [preview,setPreview] = useState(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [revision,refresh] = useState(0)
  const retry = useRef({})
  function field(key,value) { setForm(old=>({...old,[key]:value})) }
  useEffect(()=>{
    const controller = new AbortController()
    api('schedules',{signal:controller.signal}).then(v=>setSchedules(v.items)).catch(e=>{if (!controller.signal.aborted) setError(e.message)})
    return ()=>controller.abort()
  },[revision])
  useEffect(()=>{
    const controller = new AbortController()
    const timer=setTimeout(()=>api('schedules/preview',{method:'POST',token,body:form,signal:controller.signal})
      .then(setPreview).catch(()=>{if (!controller.signal.aborted) setPreview(null)}),200)
    return ()=>{clearTimeout(timer); controller.abort()}
  },[form,token])
  async function send(path,body,method='POST',idempotent=false) {
    setBusy(true); setError('')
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
      if (method === 'DELETE') field('active', false)
      refresh(r=>r+1)
    } catch(e) {setError(e.message)}
    finally {setBusy(false)}
  }
  return <article className="cleaning" aria-label="Cleaning schedules">
    <h2>Cleaning schedules</h2>
    <label>Schedule <select value={editing} onChange={e=>{
      const s=schedules.find(row=>row.schedule_id===e.target.value)
      setEditing(e.target.value)
      if (s) {const {schedule_id,preview,...settings}=s; setForm({...settings, scope:{all:true}})} else setForm(initial)
    }}><option value="">New schedule</option>{schedules.map(s=><option key={s.schedule_id} value={s.schedule_id}>
      {s.scope.zone || 'All desks'} · {s.start_local}–{s.end_local} · {s.weekdays.map(d=>days[d-1]).join(', ')}{s.active?'':' (disabled)'}
    </option>)}</select></label>
    <form onSubmit={e=>{e.preventDefault(); send(editing?'schedules/'+editing:'schedules',form,editing?'PUT':'POST')}}>
      <fieldset><legend>Weekdays</legend>{days.map((d,i)=><label key={d}><input type="checkbox" checked={form.weekdays.includes(i+1)}
        onChange={e=>field('weekdays',e.target.checked?[...form.weekdays,i+1].sort():form.weekdays.filter(x=>x!==i+1))}/>{d} </label>)}</fieldset>
      {[['start_local','Start'],['end_local','End']].map(([key,label])=><label key={key}>{label} (Copenhagen) <input required type="time" value={form[key]} onChange={e=>field(key,e.target.value)}/></label>)}
      {[['raise_mm','Raise'],['return_mm','Return']].map(([key,label])=><label key={key}>{label} height (mm) <input required type="number" min="680" max="1320" value={form[key]} onChange={e=>field(key,e.target.valueAsNumber || '')}/></label>)}
      <label><input type="checkbox" checked={form.active} onChange={e=>field('active',e.target.checked)}/> Enabled</label>
      <p>{preview ? 'Next window (Copenhagen) '+stamp(preview.start_utc)+' – '+stamp(preview.end_utc)+(preview.adjustment?' · '+preview.adjustment:'') : 'Choose valid weekdays, times and heights.'}</p>
      <button disabled={busy || !preview}>Save schedule</button>
    </form>
    {editing && <div className="schedule-actions"><button disabled={busy} onClick={()=>send('cleaning-runs',{schedule_id:editing},'POST',true)}>Run now</button>
      <button className="secondary" disabled={busy || !schedules.find(s=>s.schedule_id===editing)?.active} onClick={()=>send('schedules/'+editing,undefined,'DELETE')}>Disable schedule</button></div>}
    {error && <p role="alert">{error}</p>}
  </article>
}
