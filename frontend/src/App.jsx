import { useEffect, useState } from 'react'
import OperationResults from './OperationResults'
import GroupMovement from './GroupMovement'
import CleaningPanel from './CleaningPanel'
import MovementPanel from './MovementPanel'
import EventPanel from './EventPanel'
import AccountPanel, { Login, Ownership } from './AccountPanel'
import { api, fetchDesks, fetchErrors } from './api'
import FloorPlan, { deskName, Timestamp } from './FloorPlan'

// Each request settles before the next refresh. Switching desks cancels its old detail requests.
function useRefresh(load, id, revision = 0) {
  const [result, setResult] = useState({ id, data: null, failed: false })
  useEffect(() => {
    if (!id) return
    const controller = new AbortController()
    let timer
    async function refresh() {
      const start = performance.now()
      const request = new AbortController()
      try {
        const signal = AbortSignal.any([controller.signal, request.signal, AbortSignal.timeout(3000)])
        const data = await load(id, signal)
        if (!controller.signal.aborted) setResult({ id, data, failed: false })
      } catch {
        if (!controller.signal.aborted) {
          setResult(old => ({ id, data: old.id === id ? old.data : null, failed: true }))
        }
      } finally {
        request.abort()
        if (!controller.signal.aborted) timer = setTimeout(refresh, Math.max(0, 1000 - (performance.now() - start)))
      }
    }
    refresh()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [load, id, revision])
  return result.id === id ? result : { data: null, failed: false }
}

const loadCommand = (id, signal) => api('commands/' + id, {signal})
const loadFloor = (_, signal) => fetchDesks(signal)

export function DeskDetail({ desk, errors, manager, children }) {
  const flags = [[desk.position_lost, 'Position lost'], [desk.overload_up, 'Upward overload'],
    [desk.overload_down, 'Downward overload'], [desk.anti_collision, 'Anti-collision']]
  const active = flags.filter(([on]) => on).map(([, name]) => name)
  return (
    <article aria-label={'Details for ' + deskName(desk)}>
      <div className="card-title"><h2>{deskName(desk)}</h2><span className="zone">{desk.zone}</span></div>
      <dl>
        {manager && <div><dt>Desk ID</dt><dd className="id">{desk.desk_id}</dd></div>}
        <div><dt>Last observation</dt><dd><Timestamp value={desk.last_seen_at} /></dd></div>
        <div><dt>Last known height</dt><dd>{desk.height_mm ?? '—'} mm</dd></div>
        <div><dt>Last source status</dt><dd>{desk.source_status ?? 'Unknown'}</dd></div>
        <div><dt>Last known speed</dt><dd>{desk.speed_mm_s ?? '—'} mm/s</dd></div>
        <div><dt>Activations / sit–stand changes</dt><dd>{desk.activations ?? '—'} / {desk.sit_stand_count ?? '—'}</dd></div>
        <div><dt>Last observed safety flags</dt><dd>{active.join(', ') || (desk.last_seen_at ? 'None' : 'Unknown')}</dd></div>
      </dl>
      {children}
      {manager && <section className="history"><h3>Historical errors</h3>
        {errors.failed && <p role="status">Historical errors are unavailable.</p>}
        {errors.data ? (errors.data.length ? <ul>{errors.data.map(e =>
            <li key={[e.generation, e.source_time_s, e.error_code].join('/')}>
              <strong>E{e.error_code}</strong> · source {e.source_time_s} s · generation {e.generation}
              <br />First observed <Timestamp value={e.first_observed_at} />
            </li>)}</ul> : <p>No recorded errors.</p>)
          : !errors.failed && <p>Loading historical errors...</p>}
      </section>}
    </article>
  )
}

export function Dashboard({ session, onLogout }) {
  const [revision, setRevision] = useState(0)
  const refresh = () => setRevision(n => n + 1)
  const floor = useRefresh(loadFloor, 'floor', revision)
  const manager = session.role === 'manager'
  const [selected, setSelected] = useState(null)
  const [groupIds, setGroupIds] = useState([])
  const [runId, setRunId] = useState('')
  const desks = floor.data?.items ?? []
  const desk = desks.find(d => d.desk_id === selected) ?? desks[0]
  const canMove = manager || desk?.claimed_by_me
  const command = useRefresh(loadCommand, canMove ? desk?.latest_command_id : null, revision)
  const errors = useRefresh(fetchErrors, manager ? desk?.desk_id : null)
  const degraded = floor.failed || floor.data?.monitoring === 'degraded'
  const online = floor.data?.monitoring === 'online'
  let status = 'Connecting'
  if (degraded) status = floor.failed ? 'API unavailable' : 'Monitoring interrupted'
  else if (online) status = 'Receiving readings'
  return (
    <>
      <header><span className="brand-mark" aria-hidden="true">▥</span>SmartOffice</header>
      <main>
        <div className="page-title"><h1>Office floor plan</h1>
          <span role="status" className={'signal ' + (degraded ? 'warning' : online ? 'online' : '')}>{status}</span>
        </div>
        {desk && <p aria-label="Warning device">{desk.warning_device
          ? (desk.warning_device === 'mock' ? 'Simulated Pico' : 'Physical USB Pico') + (floor.failed || !desk.warning_device_online ? ' offline' : ' online')
          : 'No warning device configured'}</p>}
        {desks.filter(d => d.claimed_by_me).map(d => <section key={d.desk_id} aria-label="Sitting timer">
          <strong>Time at sitting height while claimed</strong>{' · '}
          {d.sitting ? Math.floor(d.sitting.seconds / 60) + ' min ' + (d.sitting.seconds % 60) + ' s' : 'No active sitting episode'}
          {d.sitting?.reminder && <p role="status">{{
            pending: 'Sitting reminder due. Waiting for the desk device.',
            delivered: 'Sitting reminder delivered. Tap to acknowledge or hold for one second to snooze.',
            acknowledge: 'Reminder acknowledged for this sitting episode.',
            snooze: 'Reminder snoozed for ten minutes.',
          }[d.sitting.reminder]}</p>}
        </section>)}
        <EventPanel session={session} desks={desks} />
        {degraded && <p className="notice">{floor.data?.diagnostic || 'Showing the last available desk data.'}</p>}
        {desks.length > 0 && <FloorPlan desks={desks} selected={desk.desk_id} onSelect={setSelected}
          groupIds={manager ? groupIds : null} onToggle={id => setGroupIds(ids =>
            ids.includes(id) ? ids.filter(key => key !== id) : [...ids, id])} />}
        {manager && desks.length > 0 && <GroupMovement desks={desks} groupIds={groupIds}
          setGroupIds={setGroupIds} token={session.csrf_token} onRun={setRunId} />}
        {manager && <OperationResults desks={desks} token={session.csrf_token} selected={runId} setSelected={setRunId} />}
        {desk && <DeskDetail desk={desk} manager={manager} errors={errors}><Ownership key={desk.desk_id} desk={desk} session={session} refresh={refresh} />
          {!canMove && <p>{desks.some(d => d.claimed_by_me)
            ? 'Release your current desk before claiming this one.'
            : desk.available_to_claim ? 'Claim this desk to request movement.'
            : 'Movement controls are available when you hold the active claim for this desk.'}</p>}
          {canMove && <MovementPanel key={'move-' + desk.desk_id} desk={desk} manager={manager} token={session.csrf_token}
            command={command} refresh={refresh} />}</DeskDetail>}
        {!floor.data && !floor.failed && <p>Loading desk readings…</p>}
        {floor.data && !desks.length && <p>No desks discovered yet.</p>}
        {manager && <CleaningPanel setSelected={setRunId} token={session.csrf_token} />}
        <AccountPanel session={session} refresh={refresh} onLogout={onLogout} />
      </main>
    </>
  )
}

export default function App() {
  const [session, setSession] = useState(undefined)
  const [failure, setFailure] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const expire = () => setSession(null)
    window.addEventListener('session-expired', expire)
    api('auth/me', {signal:controller.signal}).then(setSession).catch(error => {
      if (controller.signal.aborted) return
      if (error.status === 401) expire()
      else setFailure(true)
    })
    return () => { controller.abort(); window.removeEventListener('session-expired', expire) }
  }, [attempt])
  if (session === undefined) return <main>{failure ? <><p>Session service unavailable.</p>
    <button onClick={() => { setFailure(false); setAttempt(n => n + 1) }}>Retry</button></> : 'Restoring session…'}</main>
  return session ? <Dashboard key={session.user_id} session={session} onLogout={() => setSession(null)} />
    : <Login onLogin={setSession} />
}
