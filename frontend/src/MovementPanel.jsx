import { useRef, useState } from 'react'
import { api, requestId } from './api'

// move states where the desk is still busy
const active = ['warning','countdown','dispatch_reserved','moving','uncertain']
const labels = {
  warning:'Waiting for warning delivery', countdown:'Cancellation window open',
  dispatch_reserved:'Dispatch reserved. Cancellation is too late.', moving:'Target accepted. Waiting for the desk to settle.',
  completed:'Reached height', cancelled:'Cancelled before dispatch', blocked:'Movement blocked',
  failed:'Movement failed', uncertain:'Movement outcome uncertain. Manager review required.',
  reviewed:'Reviewed by a manager', no_op:'Already at target',
}
const tones = {
  warning:'info', countdown:'info', dispatch_reserved:'info', moving:'info', completed:'success', no_op:'success',
  reviewed:'success', cancelled:'plain', blocked:'danger', failed:'danger', uncertain:'warning',
}

// stand sit and other height buttons for your desk
// managers only see it to review an uncertain move
export default function MovementPanel({desk, manager, token, command, refresh, presets}) {
  const [target, setTarget] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(null)
  const [message, setMessage] = useState('')
  const retry = useRef(null)
  const current = command.data
  async function submit(action, height) {
    setBusy(action === 'move' ? height : action)
    setMessage('')
    try {
      if (action === 'move') {
        // the same height keeps the same request id so a retry is safe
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
    finally { setBusy(null) }
  }
  if (manager && current?.state !== 'uncertain') return null
  const heading = manager ? 'Movement review' : 'Desk movement'
  // no moves while busy without a pico or while another move is active
  const locked = busy !== null || !desk.warning_device || !desk.actionable || active.includes(current?.state)
  const hasPresets = Number.isFinite(presets?.sit_mm) && Number.isFinite(presets?.stand_mm)
  // the button for the opposite posture is highlighted
  const suggest = desk.status === 'seated' ? 'stand' : desk.status === 'standing' ? 'sit' : null
  return <section className="movement" aria-label={heading}>
    {manager && <h3>{heading}</h3>}
    {!manager && <>
      {!desk.warning_device && <p className="tag tone-warning">No warning device is connected, so this desk cannot move.</p>}
      {hasPresets && <div className="presets">
        {[['stand', 'Stand', presets.stand_mm], ['sit', 'Sit', presets.sit_mm]].map(([key, label, mm]) =>
          <button key={key} type="button" className={suggest === key ? 'preset' : 'preset secondary'} disabled={locked}
            aria-busy={busy === mm} onClick={() => submit('move', mm)}>
            {label} <span className="preset-mm">{mm} mm</span></button>)}
      </div>}
      <form className="other-height" onSubmit={e => {e.preventDefault(); submit('move', Number(target))}}>
        <label>{hasPresets ? 'Change height (mm)' : 'Target height (mm)'} <input type="number" step="1" min={desk.min_mm} max={desk.max_mm}
          required value={target} onChange={e => setTarget(e.target.value)} /></label>
        <button className="secondary" disabled={locked} aria-busy={busy !== null && busy === Number(target)}>Move</button>
      </form>
    </>}
    {command.failed && <p role="alert">Command status unavailable.</p>}
    {current && <>{['blocked', 'failed', 'uncertain'].includes(current.state) &&
      <p role="status" className={'command tag tone-' + tones[current.state]}>
      {labels[current.state]} · {current.target_mm} mm
      {current.reason && <> · {current.reason.replaceAll('_',' ')}</>}</p>}
      {current.state === 'blocked' && current.reason === 'receipt_timeout' &&
        <p className="meta">Desk device receipt {current.pico_receipt_at ? 'confirmed' : 'missing'}. Visible dashboard receipt {current.dashboard_receipt_at ? 'confirmed' : 'missing'}.</p>}
      {['warning','countdown'].includes(current.state) &&
        <button className="cancel" disabled={busy !== null} aria-busy={busy === 'cancel'} onClick={() => submit('cancel')}>Cancel move</button>}
      {current.state === 'uncertain' && manager && <>
        <p>First stable observation: {current.stable_mm ?? '—'} mm at {current.stable_since || '—'}.
          Latest: {current.observed_mm ?? '—'} mm at {current.observed_at || '—'} ({current.observed_status}).</p>
        <ul className="meta">{current.history.map(h => <li key={h.id}>{h.at} · {h.state} {h.reason?.replaceAll('_',' ')}</li>)}</ul>
        <label>Review note <input maxLength="1000" value={note} onChange={e => setNote(e.target.value)} /></label>
        <button disabled={busy !== null || !note.trim()} aria-busy={busy === 'reconcile'} onClick={() => submit('reconcile')}>Reconcile movement</button>
      </>}
    </>}
    {message && <p role="alert">{message}</p>}
  </section>
}
