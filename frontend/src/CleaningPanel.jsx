import { useEffect, useRef, useState } from 'react'
import { api, requestId } from './api'

const initial = {scope:{all:true}, timezone:'Europe/Copenhagen', weekdays:[1,2,3,4,5],
  start_local:'18:00', end_local:'06:00', raise_mm:1150, return_mm:720, active:true}
const days = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun']
const stamp = value => value ? new Date(value).toLocaleString('en-GB',{timeZone:'Europe/Copenhagen'}) : '—'

export default function CleaningPanel({desks, token}) {
  const [form,setForm] = useState(initial)
  const [editing,setEditing] = useState('')
  const [schedules,setSchedules] = useState([])
  const [runs,setRuns] = useState([])
  const [selected,setSelected] = useState('')
  const [detail,setDetail] = useState(null)
  const [preview,setPreview] = useState(null)
  const [scope,setScope] = useState('')
  const [height,setHeight] = useState(1150)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [revision,refresh] = useState(0)
  const retry = useRef({})
  const zones = [...new Set(desks.map(d=>d.zone))]
  const scopeOptions = <><option value="">All desks</option>{zones.map(z=><option key={z}>{z}</option>)}</>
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
  return <article className="cleaning" aria-label="Manager group controls">
    <h2>Group movement</h2>
    <form onSubmit={e=>{e.preventDefault(); send('group-moves',{scope:scope?{zone:scope}:{all:true},target_mm:height},'POST',true)}}>
      <label>Move desks in <select value={scope} onChange={e=>setScope(e.target.value)}>{scopeOptions}</select></label>
      <label>Group target (mm) <input type="number" min="680" max="1320" required value={height} onChange={e=>setHeight(e.target.valueAsNumber || '')}/></label>
      <button disabled={busy}>Request group movement</button>
    </form>
    <h2>Cleaning schedules</h2>
    <label>Schedule <select value={editing} onChange={e=>{
      const s=schedules.find(row=>row.schedule_id===e.target.value)
      setEditing(e.target.value)
      if (s) {const {schedule_id,preview,...settings}=s; setForm(settings)} else setForm(initial)
    }}><option value="">New schedule</option>{schedules.map(s=><option key={s.schedule_id} value={s.schedule_id}>
      {s.scope.zone || 'All desks'} · {s.start_local}–{s.end_local} · {s.weekdays.map(d=>days[d-1]).join(', ')}{s.active?'':' (disabled)'}
    </option>)}</select></label>
    <form onSubmit={e=>{e.preventDefault(); send(editing?'schedules/'+editing:'schedules',form,editing?'PUT':'POST')}}>
      <label>Cleaning scope <select value={form.scope.zone || ''} onChange={e=>field('scope',e.target.value?{zone:e.target.value}:{all:true})}>{scopeOptions}</select></label>
      <fieldset><legend>Weekdays</legend>{days.map((d,i)=><label key={d}><input type="checkbox" checked={form.weekdays.includes(i+1)}
        onChange={e=>field('weekdays',e.target.checked?[...form.weekdays,i+1].sort():form.weekdays.filter(x=>x!==i+1))}/>{d} </label>)}</fieldset>
      {[['start_local','Start'],['end_local','End']].map(([key,label])=><label key={key}>{label} (Copenhagen) <input required type="time" value={form[key]} onChange={e=>field(key,e.target.value)}/></label>)}
      {[['raise_mm','Raise'],['return_mm','Return']].map(([key,label])=><label key={key}>{label} height (mm) <input required type="number" min="680" max="1320" value={form[key]} onChange={e=>field(key,e.target.valueAsNumber || '')}/></label>)}
      <label><input type="checkbox" checked={form.active} onChange={e=>field('active',e.target.checked)}/> Enabled</label>
      <p>{preview ? 'Next window (Copenhagen) '+stamp(preview.start_utc)+' – '+stamp(preview.end_utc)+(preview.adjustment?' · '+preview.adjustment:'') : 'Choose valid weekdays, times and heights.'}</p>
      <button disabled={busy || !preview}>Save schedule</button>
    </form>
    {editing && <><button disabled={busy} onClick={()=>send('cleaning-runs',{schedule_id:editing},'POST',true)}>Run now</button>
      <button disabled={busy || !schedules.find(s=>s.schedule_id===editing)?.active} onClick={()=>send('schedules/'+editing,undefined,'DELETE')}>Disable schedule</button></>}
    {error && <p role="alert">{error}</p>}
    {detail && <section><h3>Operation results</h3><select aria-label="View run" value={selected || detail.run_id} onChange={e=>setSelected(e.target.value)}>
      {runs.map(r=><option key={r.run_id} value={r.run_id}>{stamp(r.start_at)} · {r.run_id.slice(0,8)}</option>)}</select>
      <p>Started {stamp(detail.start_at)}{detail.return_at && ' · Return '+stamp(detail.return_at)} {detail.reason?.replaceAll('_',' ')}</p>
      {detail.reason==='return_decision_required' && <button disabled={busy} onClick={()=>send('cleaning-runs/'+detail.run_id+'/return')}>Authorize overdue return</button>}
      <ul>{detail.desks.map(d=><li key={d.desk_id}><strong>{desks.find(row=>row.desk_id===d.desk_id)?.name || d.desk_id}</strong>
        {(detail.return_at?['raise','return']:['raise']).map(leg=><div key={leg}>{leg==='raise' && !detail.return_at?'Move':leg} · {d[leg].state} {d[leg].reason?.replaceAll('_',' ')}
          {['warning','countdown'].includes(d[leg].state) && <button disabled={busy} onClick={()=>send('commands/'+d[leg].command_id+'/cancel')}>Cancel desk</button>}</div>)}</li>)}</ul>
    </section>}
  </article>
}
