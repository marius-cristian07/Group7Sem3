import { useRef, useState } from 'react'
import { api, requestId } from './api'

export default function GroupMovement({ desks, groupIds, setGroupIds, token, onRun }) {
  const [height, setHeight] = useState(1150)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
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
    setMessage('')
    try {
      const result = await api('group-moves', {method: 'POST', token,
        body: {...body, client_request_id: retry.current.id}})
      retry.current = null
      onRun(result.run_id)
      setMessage('Request recorded. See operation results below.')
    } catch (error) {
      setMessage(error.code === 'active_user_changed'
        ? 'Another sign-in took control of the shared Pico. Sign out and sign in again, then request the movement.'
        : error.message)
    } finally {
      setBusy(false)
    }
  }

  return <article aria-label="Manager group controls">
    <h2>Group movement</h2>
    <p>Choose desks using the checkboxes on the floor plan.</p>
    <form className="group-form" onSubmit={submit}>
      <div className="selection">
      <label><input type="checkbox" checked={all}
        ref={node => { if (node) node.indeterminate = ids.length > 0 && !all }}
        onChange={e => setGroupIds(e.target.checked ? desks.map(d => d.desk_id) : [])} />
        Select all desks</label>
      <span>{ids.length} selected</span></div>
      <label>Group target (mm) <input type="number" min="680" max="1320" required
        value={height} onChange={e => setHeight(e.target.valueAsNumber || '')} /></label>
      <button disabled={busy || !ids.length}>Request group movement</button>
    </form>
    {message && <p role="alert">{message}</p>}
  </article>
}
