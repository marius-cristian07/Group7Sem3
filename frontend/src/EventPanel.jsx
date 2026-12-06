import { useEffect, useRef, useState } from 'react'
import { api, requestId } from './api'

export default function EventPanel({session, desks}) {
  const [id] = useState(requestId)
  const [error, setError] = useState('')
  const [events, setEvents] = useState([])
  const [now, setNow] = useState(performance.now())
  const receipts = useRef(new Set())
  const manager = session.role === 'manager'
  const token = session.csrf_token
  useEffect(() => {
    const controller = new AbortController()
    let timer, lastBeat = -Infinity
    const visible = () => document.visibilityState === 'visible'
    const presence = show => api('events/heartbeat', {method:'POST', token, signal:AbortSignal.timeout(2000), body:{console_id:id,visible:show}})
    function visibility() {
      lastBeat = -Infinity
      if (!visible()) presence(false).catch(() => {})
    }
    async function poll() {
      const start = performance.now()
      try {
        if (visible()) {
          if (start - lastBeat >= 1900) { await presence(true); lastBeat = start }
          const snapshot = await api('events', {signal:AbortSignal.any([controller.signal,AbortSignal.timeout(2000)])})
          if (!controller.signal.aborted) {
            const rows = snapshot.items.map(event => ({...event, deadline:start + event.ttl_ms,
              cancelAt:event.cancel_until ? start + Date.parse(event.cancel_until) - Date.parse(snapshot.server_time) : null}))
            const active = new Set(rows.map(e => e.event_id))
            for (const key of receipts.current) if (!active.has(key)) receipts.current.delete(key)
            setEvents(rows)
          }
        }
      } catch { /* Keep the last snapshot until its server expiry. */ }
      if (!controller.signal.aborted) timer = setTimeout(poll, Math.max(0, 1000 - (performance.now()-start)))
    }
    poll()
    const clock = setInterval(() => setNow(performance.now()), 250)
    document.addEventListener('visibilitychange',visibility)
    return () => {
      controller.abort(); clearTimeout(timer); clearInterval(clock)
      document.removeEventListener('visibilitychange',visibility)
      presence(false).catch(() => {})
    }
  }, [manager, token, id])

  useEffect(() => {
    if (!events.length) return
    let frame = requestAnimationFrame(() => { frame = requestAnimationFrame(async () => {
      for (const event of events) {
        if ((!manager && !event.command_id) || document.visibilityState !== 'visible' || event.deadline <= performance.now() ||
            receipts.current.has(event.event_id)) continue
        try {
          await api('events/' + event.event_id + '/delivered', {method:'POST', token,
            signal:AbortSignal.timeout(2000), body:{console_id:id, command_id:event.command_id, operation_id:event.operation_id}})
          receipts.current.add(event.event_id)
        } catch { /* Retry after the next rendered snapshot. */ }
      }
    }) })
    return () => cancelAnimationFrame(frame)
  }, [events, manager, token, id])
  async function cancel(event) {
    try {
      await api((event.operation_id ? 'operations/' + event.operation_id : 'commands/' + event.command_id) + '/cancel', {method:'POST', token})
      setError('')
    } catch (e) { setError(e.message) }
  }
  const physical = desks.some(d => d.warning_device === 'physical')
  const shown = events.filter(e => e.deadline > now)
  if (!shown.length && !error) return null
  return <div className="alerts">{shown.map(e => <div role="alert" key={e.event_id} className="notice movement-warning">
    <div className="wrap alert-inner">
      <div className="alert-text">
        <h3>{e.operation_id ? 'Group movement warning' : 'Movement warning'}</h3>
        <p>{e.operation_id ? e.desks.map(d => d.name).join(', ') : desks.find(d => d.desk_id === e.desk_id && d.name !== d.desk_id)?.name || 'Office desk'}</p>
      </div>
      {(e.command_id || e.operation_id) && <p className="countdown">Target {e.target_mm} mm · {e.cancelAt === null ? 'Waiting for warning delivery' :
        <>Moves in <span className="seconds">{Math.max(0, Math.ceil((e.cancelAt - now) / 1000))}</span> s</>}</p>}
      {(e.command_id || e.operation_id) && <div className="alert-action">
        <button className="cancel" onClick={() => cancel(e)}>{e.operation_id ? "Cancel group movement" : "Cancel this movement"}</button>
        {physical && <span>or tap the button on the Pico</span>}
      </div>}
    </div>
  </div>)}{error && <p role="alert" className="wrap">{error}</p>}</div>
}
