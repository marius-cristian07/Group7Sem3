import { useRef, useState } from 'react'
import { api, requestId } from './api'

export default function GroupMovement({ desks, groupIds, setGroupIds, token, onRun }) {
  const [height, setHeight] = useState(1150)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  const retry = useRef(null)
  const ids = desks.map(d => d.desk_id).filter(id => groupIds.includes(id)).sort()
  const all = ids.length === desks.length

  async function submit(event) {
    event.preventDefault()
    if (busy || !ids.length) return
    const body = {scope: {desk_ids: ids}, target_mm: height}
    const fingerprint = JSON.stringify(body)
    if (retry.current?.fingerprint !== fingerprint) {
      retry.current = {fingerprint, id: requestId()}
    }
    setBusy(true)
    setMessage(null)
    try {
      const result = await api('group-moves', {method: 'POST', token,
        body: {...body, client_request_id: retry.current.id}})
      retry.current = null
      onRun(result.run_id)
      setMessage({ok: true, text: 'Requested. Follow it under Recent runs.'})
    } catch (error) {
      setMessage({ok: false, text: error.code === 'active_user_changed'
        ? 'Another sign-in took control of the shared Pico. Sign out and sign in again, then request the movement.'
        : error.message})
    } finally {
      setBusy(false)
    }
  }

  return <section className="group-bar" aria-label="Manager group controls">
    <form className="group-form" onSubmit={submit}>
      <label className="check"><input type="checkbox" checked={all}
        ref={node => { if (node) node.indeterminate = ids.length > 0 && !all }}
        onChange={e => setGroupIds(e.target.checked ? desks.map(d => d.desk_id) : [])} />
        Select all</label>
      <span className="meta selection">{ids.length ? ids.length + ' selected' : 'Tick desks on the plan to move them together'}</span>
      <label className="inline">Target (mm) <input type="number" min="680" max="1320" required
        value={height} onChange={e => setHeight(e.target.valueAsNumber || '')} /></label>
      <button disabled={busy || !ids.length} aria-busy={busy}>
        {ids.length ? `Move ${ids.length} desk${ids.length > 1 ? 's' : ''}` : 'Move desks'}</button>
    </form>
    {message && <p role="alert" className={message.ok ? 'tone-success-text' : ''}>{message.text}</p>}
  </section>
}
