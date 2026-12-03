import { useRef, useState } from 'react'
import { api, requestId } from './api'

const active = ['warning','countdown','dispatch_reserved','moving','uncertain']
const labels = {
  warning:'Waiting for warning delivery', countdown:'Cancellation window open',
  dispatch_reserved:'Dispatch reserved. Cancellation is too late.', moving:'Target accepted. Waiting for the desk to settle.',
  completed:'Completed at the observed target', cancelled:'Cancelled before dispatch', blocked:'Movement blocked',
  failed:'Movement failed', uncertain:'Movement outcome uncertain. Manager review required.',
  reviewed:'Reviewed by a manager', no_op:'Already at target',
}

export default function MovementPanel({desk, manager, token, command, refresh}) {
  const [target, setTarget] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const retry = useRef(null)
  const current = command.data
  async function submit(action) {
    setBusy(true)
    setMessage('')
    try {
      if (action === 'move') {
        const height = Number(target)
        if (retry.current?.height !== height) retry.current = {height, id:requestId()}
        await api('desks/' + encodeURIComponent(desk.desk_id) + '/move', {method:'POST', token,
          body:{target_mm:height, client_request_id:retry.current.id}})
        retry.current = null
      } else {
        await api('commands/' + current.command_id + '/' + action, {method:'POST', token,
          body:action === 'reconcile' ? {note} : undefined})
      }
      refresh()
    } catch (e) { setMessage(e.message) }
    finally { setBusy(false) }
  }
  if (manager && current?.state !== 'uncertain') return null
  const heading = manager ? 'Movement review' : 'Desk movement'
  return <section aria-label={heading}><h3>{heading}</h3>
    {!manager && <>
      <p>{desk.warning_device === 'physical' ? 'Physical Pico warning. Tap its button to cancel during the countdown.'
        : desk.warning_device === 'mock' ? 'Simulated Pico warning. Use the dashboard to cancel this desk.'
        : 'Connect a warning device to this desk before requesting movement.'}</p>
      <form onSubmit={e => {e.preventDefault(); submit('move')}}>
        <label>Target height (mm) <input type="number" step="1" min={desk.min_mm} max={desk.max_mm}
          required value={target} onChange={e => setTarget(e.target.value)} /></label>{' '}
        <button disabled={busy || !desk.warning_device || !desk.actionable || active.includes(current?.state)}>Request movement</button>
      </form>
    </>}
    {command.failed && <p role="alert">Command status unavailable.</p>}
    {current && <><p role="status">{labels[current.state]} · {current.target_mm} mm
      {current.reason && <> · {current.reason.replaceAll('_',' ')}</>}</p>
      {current.state === 'completed' && <p>Observed {current.observed_mm ?? 'unknown'} mm / {current.settled_at}</p>}
      {['warning','blocked'].includes(current.state) && (current.state === 'warning' || current.reason === 'receipt_timeout') &&
        <p>Desk device receipt {current.pico_receipt_at ? 'confirmed' : 'missing'}. Visible dashboard receipt {current.dashboard_receipt_at ? 'confirmed' : 'missing'}.</p>}
      {['warning','countdown'].includes(current.state) &&
        <button disabled={busy} onClick={() => submit('cancel')}>Cancel requested movement</button>}
      {current.state === 'uncertain' && manager && <>
        <p>First stable observation: {current.stable_mm ?? '—'} mm at {current.stable_since || '—'}.
          Latest: {current.observed_mm ?? '—'} mm at {current.observed_at || '—'} ({current.observed_status}).</p>
        <ul>{current.history.map(h => <li key={h.id}>{h.at} · {h.state} {h.reason?.replaceAll('_',' ')}</li>)}</ul>
        <label>Review note <input maxLength="1000" value={note} onChange={e => setNote(e.target.value)} /></label>{' '}
        <button disabled={busy || !note.trim()} onClick={() => submit('reconcile')}>Reconcile movement</button>
      </>}
    </>}
    {message && <p role="alert">{message}</p>}
  </section>
}
