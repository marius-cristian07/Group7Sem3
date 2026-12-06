import { useEffect, useState } from 'react'
import OperationResults from './OperationResults'
import GroupMovement from './GroupMovement'
import CleaningPanel from './CleaningPanel'
import MovementPanel from './MovementPanel'
import EventPanel from './EventPanel'
import AccountPanel, { Brand, DashboardHeader, Login, Ownership } from './AccountPanel'
import { api, fetchDesks, fetchErrors } from './api'
import FloorPlan, { deskName, needsAttention, StatusTag, Timestamp } from './FloorPlan'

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

// The signed-in person's sit and stand heights: the movement presets and the settings form share them.
function usePreferences() {
  const [values, setValues] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    api('users/me/preferences', {signal: controller.signal}).then(setValues).catch(e => {
      if (!controller.signal.aborted) setError(e.message)
    })
    return () => controller.abort()
  }, [])
  return { values, setValues, error }
}

const loadCommand = (id, signal) => api('commands/' + id, {signal})
const loadFloor = (_, signal) => fetchDesks(signal)

export function DeskDetail({ desk, errors, manager, children }) {
  const flags = [[desk.position_lost, 'Position lost'], [desk.overload_up, 'Upward overload'],
    [desk.overload_down, 'Downward overload'], [desk.anti_collision, 'Anti-collision']]
  const active = flags.filter(([on]) => on).map(([, name]) => name)
  return (
    <article className="inspector" id="inspector" aria-label={'Details for ' + deskName(desk)}>
      <header>
        <h2>{deskName(desk)}</h2>
        <p className="inspector-reading"><span className="figure">{desk.height_mm ?? '—'}</span> mm <StatusTag status={desk.status} /></p>
      </header>
      <dl>
        {manager && <div><dt>Desk ID</dt><dd className="id">{desk.desk_id}</dd></div>}
        <div><dt>Last reading</dt><dd><Timestamp value={desk.last_seen_at} /></dd></div>
        <div><dt>Safety flags</dt><dd className={active.length ? 'tone-danger-text' : ''}>
          {active.join(', ') || (desk.last_seen_at ? 'None' : 'Unknown')}</dd></div>
      </dl>
      {children}
      <details className="disclose">
        <summary>More readings</summary>
        <dl>
          <div><dt>Source status</dt><dd>{desk.source_status ?? 'Unknown'}</dd></div>
          <div><dt>Speed</dt><dd>{desk.speed_mm_s ?? '—'} mm/s</dd></div>
          <div><dt>Activations</dt><dd>{desk.activations ?? '—'}</dd></div>
          <div><dt>Sit–stand changes</dt><dd>{desk.sit_stand_count ?? '—'}</dd></div>
        </dl>
      </details>
      {manager && <details className="disclose history">
        <summary>Error history{errors.data?.length ? ' · ' + errors.data.length : ''}</summary>
        {errors.failed && <p role="status" className="tone-warning-text">Error history is unavailable. Retrying.</p>}
        {errors.data ? (errors.data.length ? <ul>{errors.data.map(e =>
            <li key={[e.generation, e.source_time_s, e.error_code].join('/')}>
              <strong>E{e.error_code}</strong> <Timestamp value={e.first_observed_at} />
              <span className="meta">source {e.source_time_s} s, generation {e.generation}</span>
            </li>)}</ul> : <p>No recorded errors.</p>)
          : !errors.failed && <p className="meta">Loading error history…</p>}
      </details>}
    </article>
  )
}

const reminders = {
  pending: 'Reminder due. Waiting for the desk device.',
  delivered: 'Time to stand. Tap to acknowledge on the Pico, or hold for a second to snooze.',
  acknowledge: 'Reminder acknowledged for this sitting episode.',
  snooze: 'Reminder snoozed for ten minutes.',
}

function SittingTimer({ desk }) {
  const s = desk.sitting
  return <section className="sitting" aria-label="Sitting timer">
    {s ? <><p className="label">Sitting for</p>
      <p className="figure">{Math.floor(s.seconds / 60)} min {s.seconds % 60} s</p></>
      : <p className="figure quiet">Not sitting</p>}
    {s?.reminder && <p role="status" className={s.reminder === 'delivered' ? 'tag tone-warning' : 'meta'}>
      {reminders[s.reminder]}</p>}
  </section>
}

function deviceLabel(desk, failed) {
  if (!desk.warning_device) return 'No warning device'
  return (desk.warning_device === 'mock' ? 'Simulated Pico' : 'Pico') +
    (failed || !desk.warning_device_online ? ' offline' : ' online')
}

function Facts({ desks, floor }) {
  const device = desks[0]
  const deviceDown = device && (!device.warning_device || floor.failed || !device.warning_device_online)
  const live = !floor.failed && floor.data?.monitoring !== 'degraded'
  return <ul className="facts">
    <li>{desks.filter(d => d.claimed).length} in use</li>
    <li>{desks.filter(d => d.available_to_claim).length} free</li>
    {device && <li aria-label="Warning device" className={deviceDown ? 'tag tone-warning' : ''}>{deviceLabel(device, floor.failed)}</li>}
    <li className={live ? '' : 'tag tone-warning'}>{live ? 'Monitoring live' : 'Monitoring interrupted'}</li>
  </ul>
}

function floorHeadline(floor, desks) {
  if (!floor.data) return floor.failed ? 'The desk service is unreachable' : 'Loading desks…'
  if (!desks.length) return 'No desks found yet'
  return null
}

function ManagerHero({ desks, floor, inspect }) {
  const attention = desks.filter(needsAttention)
  return <section className="hero on-ink" aria-labelledby="headline"><div className="wrap hero-grid">
    <div>
      <h1 id="headline">{floorHeadline(floor, desks) ?? (attention.length
        ? `${attention.length} of ${desks.length} desks need attention`
        : `All ${desks.length} desks are reporting normally`)}</h1>
      {desks.length > 0 && <Facts desks={desks} floor={floor} />}
    </div>
    {attention.length > 0 && <ul className="attention" aria-label="Desks needing attention">
      {attention.map(d => <li key={d.desk_id}><button type="button" className="row-link" onClick={() => inspect(d.desk_id)}>
        <span>{deskName(d)}</span><StatusTag status={d.active_fault ? 'error' : d.status} /></button></li>)}
    </ul>}
  </div></section>
}

function EmployeeHero({ desks, floor, mine, session, refresh, command, presets }) {
  if (!mine) {
    const free = desks.filter(d => d.available_to_claim).length
    return <section className="hero on-ink" aria-labelledby="headline"><div className="wrap">
      <h1 id="headline">{floorHeadline(floor, desks) ?? (free
        ? `${free} of ${desks.length} desks are free`
        : 'Every desk is taken right now')}</h1>
      {desks.length > 0 && <p className="lead">{free ? 'Pick one on the floor plan to claim it for today.'
        : 'Check back when someone releases theirs.'}</p>}
    </div></section>
  }
  return <section className="hero on-ink" aria-labelledby="headline"><div className="wrap hero-grid mine">
    <div className="hero-desk">
      <h1 id="headline">{deskName(mine)}</h1>
      <p className="hero-reading"><span className="figure">{mine.height_mm ?? '—'}</span> mm <StatusTag status={mine.status} /></p>
      <Ownership desk={mine} session={session} refresh={refresh} />
    </div>
    <SittingTimer desk={mine} />
    <MovementPanel key={'move-' + mine.desk_id} desk={mine} manager={false} token={session.csrf_token}
      command={command} refresh={refresh} presets={presets} />
  </div></section>
}

export function Dashboard({ session, onLogout }) {
  const [revision, setRevision] = useState(0)
  const refresh = () => setRevision(n => n + 1)
  const floor = useRefresh(loadFloor, 'floor', revision)
  const prefs = usePreferences()
  const manager = session.role === 'manager'
  const [selected, setSelected] = useState(null)
  const [groupIds, setGroupIds] = useState([])
  const [runId, setRunId] = useState('')
  const desks = floor.data?.items ?? []
  const mine = desks.find(d => d.claimed_by_me)
  const desk = desks.find(d => d.desk_id === selected) ?? (manager ? null : mine) ?? desks[0]
  const commandDesk = manager ? desk : mine
  const command = useRefresh(loadCommand, commandDesk?.latest_command_id, revision)
  const errors = useRefresh(fetchErrors, manager ? desk?.desk_id : null)
  const degraded = floor.data && (floor.failed || floor.data.monitoring === 'degraded')
  const free = desks.filter(d => d.available_to_claim).length
  function inspect(id) {
    setSelected(id)
    requestAnimationFrame(() => document.getElementById('inspector')?.scrollIntoView?.({block: 'nearest'}))
  }
  // The floor plan leads for managers and for anyone still choosing a desk. Once a desk is
  // claimed, its controls lead and the plan folds away.
  const Floor = !manager && mine ? 'details' : 'section'
  const FloorHead = Floor === 'details' ? 'summary' : 'header'
  return (
    <>
      <DashboardHeader token={session.csrf_token} onLogout={onLogout} />
      <EventPanel session={session} desks={desks} />
      <main>
        {manager ? <ManagerHero desks={desks} floor={floor} inspect={inspect} />
          : <EmployeeHero desks={desks} floor={floor} mine={mine} session={session} refresh={refresh}
              command={command} presets={prefs.values} />}
        {degraded && <p role="status" className="band notice"><span className="wrap">
          <strong>{floor.failed ? 'Connection lost.' : 'Monitoring interrupted.'}</strong>{' '}
          {floor.data?.diagnostic || 'Showing the last readings received.'}</span></p>}
        {desks.length > 0 && <Floor className={'band floor' + (Floor === 'details' ? ' disclose' : '')} aria-labelledby="floor-title">
          <FloorHead className="band-head wrap">
            <h2 id="floor-title">Floor plan</h2>
            {Floor === 'details' && <span className="meta">{free} of {desks.length} free</span>}
          </FloorHead>
          <div className="wrap">
          <div className="floor-grid">
            <div className="plan-column">
              {manager && <GroupMovement desks={desks} groupIds={groupIds}
                setGroupIds={setGroupIds} token={session.csrf_token} onRun={setRunId} />}
              <FloorPlan desks={desks} selected={desk?.desk_id} onSelect={setSelected}
                groupIds={manager ? groupIds : null} onToggle={id => setGroupIds(ids =>
                  ids.includes(id) ? ids.filter(key => key !== id) : [...ids, id])} />
            </div>
            {desk && <DeskDetail desk={desk} manager={manager} errors={errors}>
              {manager || !desk.claimed_by_me ? <Ownership key={desk.desk_id} desk={desk} session={session} refresh={refresh} />
                : <p className="meta">Your desk. Its controls are at the top of the page.</p>}
              {!manager && mine && !desk.claimed_by_me && <p className="meta">Release {deskName(mine)} before claiming another desk.</p>}
              {manager && <MovementPanel key={'move-' + desk.desk_id} desk={desk} manager token={session.csrf_token}
                command={command} refresh={refresh} />}
            </DeskDetail>}
          </div>
          </div>
        </Floor>}
        {manager && <section className="band ops" aria-label="Operations"><div className="wrap ops-grid">
          <OperationResults desks={desks} token={session.csrf_token} selected={runId} setSelected={setRunId} />
          <CleaningPanel setSelected={setRunId} token={session.csrf_token} />
        </div></section>}
        <section className="band settings" aria-label="Settings"><div className="wrap">
          <AccountPanel session={session} refresh={refresh} prefs={prefs} />
        </div></section>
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
  if (session === undefined) return <>
    <header className="topbar"><div className="topbar-inner wrap"><Brand /></div></header>
    <main className="boot wrap">{failure ? <><p role="alert">The session service is unavailable.</p>
      <button onClick={() => { setFailure(false); setAttempt(n => n + 1) }}>Try again</button></> : <p className="meta">Restoring your session…</p>}</main>
  </>
  return session ? <Dashboard key={session.user_id} session={session} onLogout={() => setSession(null)} />
    : <Login onLogin={setSession} />
}
