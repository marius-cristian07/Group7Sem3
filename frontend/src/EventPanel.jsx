import { useEffect, useRef, useState } from 'react'
import { api } from './api'

function consoleId() {
  // getRandomValues also works on the private HTTP test LAN.
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 15) | 64
  bytes[8] = (bytes[8] & 63) | 128
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-')
}

export default function EventPanel({session, desks}) {
  const [id] = useState(consoleId)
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
      if (manager && !visible()) presence(false).catch(() => {})
    }
    async function poll() {
      const start = performance.now()
      try {
        if (visible()) {
          if (manager && start - lastBeat >= 1900) { await presence(true); lastBeat = start }
          const snapshot = await api('events', {signal:AbortSignal.any([controller.signal,AbortSignal.timeout(2000)])})
          if (!controller.signal.aborted) {
            const rows = snapshot.items.map(event => ({...event, deadline:start + event.ttl_ms}))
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
      if (manager) presence(false).catch(() => {})
    }
  }, [manager, token, id])

  useEffect(() => {
    if (!manager || !events.length) return
    let frame = requestAnimationFrame(() => { frame = requestAnimationFrame(async () => {
      for (const event of events) {
        if (document.visibilityState !== 'visible' || event.deadline <= performance.now() ||
            receipts.current.has(event.event_id)) continue
        try {
          await api('events/' + event.event_id + '/delivered', {method:'POST', token,
            signal:AbortSignal.timeout(2000), body:{console_id:id, command_id:event.command_id}})
          receipts.current.add(event.event_id)
        } catch { /* Retry after the next rendered snapshot. */ }
      }
    }) })
    return () => cancelAnimationFrame(frame)
  }, [events, manager, token, id])
  return events.filter(e => e.deadline > now).map(e => <div role="alert" key={e.event_id} className="notice">
    Diagnostic warning · {desks.find(d => d.desk_id === e.desk_id && d.name !== d.desk_id)?.name || 'Office desk'}
  </div>)
}
