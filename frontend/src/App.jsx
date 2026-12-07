import { useEffect, useState } from 'react'
import OperationResults from './OperationResults'
import GroupMovement from './GroupMovement'
import CleaningPanel from './CleaningPanel'
import MovementPanel from './MovementPanel'
import EventPanel from './EventPanel'
import AccountPanel, { Brand, DashboardHeader, Login, Ownership } from './AccountPanel'
import { api, fetchDesks, fetchErrors } from './api'
import FloorPlan, { deskName, StatusTag, Timestamp } from './FloorPlan'

// loads something about once a second and keeps the last good answer
// changing the id cancels the old requests so answers never mix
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

// the sit and stand heights of the signed in person
// the stand and sit buttons and the settings form share them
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

// plain words for desk error codes
// the simulator reports a collision as code ninety three
const errorTexts = {93: ['Collision', 'The desk hit something while moving and stopped']}
const errorText = code => errorTexts[code] ?? ['Desk error', 'The desk reported error code ' + code]
// names the fault a desk has right now
function faultName(desk) {
  if (desk.anti_collision || desk.source_status === 'Collision') return 'Collision'
  if (desk.position_lost) return 'Position lost'
  if (desk.overload_up || desk.overload_down) return 'Overloaded'
  return 'Desk error'
}

// the manager panel for the selected desk with its error history
export function DeskDetail({ desk, errors, manager, children }) {
  return (
    <article className="inspector" id="inspector" aria-label={'Details for ' + deskName(desk)}>
      <header>
        <h2>{deskName(desk)}</h2>
        <p className="inspector-reading"><span className="figure">{desk.height_mm ?? '—'}</span> mm <StatusTag status={desk.status} /></p>
      </header>
      <dl>
        {manager && <div><dt>Desk ID</dt><dd className="id">{desk.desk_id}</dd></div>}
        <div><dt>Last reading</dt><dd><Timestamp value={desk.last_seen_at} /></dd></div>
        <div><dt>Source status</dt><dd>{desk.source_status ?? 'Unknown'}</dd></div>
        <div><dt>Speed</dt><dd>{desk.speed_mm_s ?? '—'} mm/s</dd></div>
        <div><dt>Sit–stand changes</dt><dd>{desk.sit_stand_count ?? '—'}</dd></div>
      </dl>
      {children}
      {manager && <section className="history" aria-label="Error history">
        <h3>Error history</h3>
        {desk.active_fault && <p className="tone-danger-text">{faultName(desk)} right now. This desk won't move until it clears.</p>}
        {errors.failed && <p role="status" className="tone-warning-text">Error history is unavailable. Retrying.</p>}
        {errors.data ? (errors.data.length ? <ul>{errors.data.map(e => {
            const [title, explanation] = errorText(e.error_code)
            return <li key={[e.generation, e.source_time_s, e.error_code].join('/')}>
              <strong>{title}</strong>
              <span>{explanation} at <Timestamp value={e.first_observed_at} />.</span>
            </li>})}</ul> : <p>No recorded errors.</p>)
          : !errors.failed && <p className="meta">Loading error history…</p>}
      </section>}
    </article>
  )
}

// what the sitting timer says for each reminder state
const reminders = {
  pending: 'Reminder due. Waiting for the desk device.',
  delivered: 'Time to stand. Tap to acknowledge on the Pico, or hold for a second to snooze.',
  acknowledge: 'Reminder acknowledged.',
  snooze: 'Reminder snoozed for ten minutes.',
}

// how long the person has been sitting and their reminder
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

function floorHeadline(floor, desks) {
  if (!floor.data) return floor.failed ? 'The desk service is unreachable' : 'Loading desks…'
  if (!desks.length) return 'No desks found yet'
  return null
}

// the top band shows your own desk with its controls
// without a desk it shows how many desks are free
function DeskHero({ desks, floor, mine, session, refresh, command, presets }) {
  if (!mine) {
    const free = desks.filter(d => d.available_to_claim).length
    return <section className="hero on-ink" aria-labelledby="headline"><div className="wrap">
      <h1 id="headline">{floorHeadline(floor, desks) ?? (free
        ? `${free} of ${desks.length} desks are free`
        : 'Every desk is taken right now')}</h1>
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

// the signed in page
// managers also get group moves the desk panel cleaning and recent moves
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
  const myCommand = useRefresh(loadCommand, mine?.latest_command_id, revision)
  const reviewCommand = useRefresh(loadCommand, manager ? desk?.latest_command_id : null, revision)
  const errors = useRefresh(fetchErrors, manager ? desk?.desk_id : null)
  const degraded = floor.data && (floor.failed || floor.data.monitoring === 'degraded')
  return (
    <>
      <DashboardHeader token={session.csrf_token} onLogout={onLogout} />
      <EventPanel session={session} desks={desks} />
      <main>
        <DeskHero desks={desks} floor={floor} mine={mine} session={session} refresh={refresh}
          command={myCommand} presets={prefs.values} />
        {degraded && <p role="status" className="band notice"><span className="wrap">
          <strong>{floor.failed ? 'Connection lost.' : 'Monitoring interrupted.'}</strong>{' '}
          {floor.data?.diagnostic || 'Showing the last readings received.'}</span></p>}
        {desks.length > 0 && <section className="band floor" aria-labelledby="floor-title">
          <header className="band-head wrap"><h2 id="floor-title">Floor plan</h2></header>
          <div className="wrap">
          <div className={manager ? 'floor-grid' : 'floor-grid solo'}>
            <div className="plan-column">
              {manager && <GroupMovement desks={desks} groupIds={groupIds}
                setGroupIds={setGroupIds} token={session.csrf_token} onRun={setRunId} />}
              {manager ? <FloorPlan desks={desks} selected={desk?.desk_id} onSelect={setSelected}
                groupIds={groupIds} onToggle={id => setGroupIds(ids =>
                  ids.includes(id) ? ids.filter(key => key !== id) : [...ids, id])} />
                : <FloorPlan desks={desks} claim={d => d.available_to_claim
                  ? <Ownership desk={d} session={session} refresh={refresh} /> : null} />}
            </div>
            {manager && desk && <DeskDetail desk={desk} manager errors={errors}>
              <Ownership key={desk.desk_id} desk={desk} session={session} refresh={refresh} />
              <MovementPanel key={'move-' + desk.desk_id} desk={desk} manager token={session.csrf_token}
                command={reviewCommand} refresh={refresh} />
            </DeskDetail>}
          </div>
          </div>
        </section>}
        {manager && <section className="band cleaning-band" aria-label="Cleaning"><div className="wrap">
          <CleaningPanel setSelected={setRunId} token={session.csrf_token} />
        </div></section>}
        <section className="band settings" aria-label="Settings"><div className="wrap">
          <AccountPanel session={session} refresh={refresh} prefs={prefs} />
        </div></section>
        {manager && <section className="band runs-band" aria-label="Recent moves"><div className="wrap">
          <OperationResults desks={desks} token={session.csrf_token} selected={runId} setSelected={setRunId} />
        </div></section>}
      </main>
    </>
  )
}

// restores the session on load and shows the sign in page without one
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
