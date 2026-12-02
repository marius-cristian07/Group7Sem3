import { useEffect, useState } from 'react'
import { fetchDesks, fetchHistory } from './api'
import FloorPlan, { Timestamp } from './FloorPlan'

// Each request settles before the next refresh. Switching desks cancels its old detail requests.
function useRefresh(load, id) {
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
  }, [load, id])
  return result.id === id ? result : { data: null, failed: false }
}

const loadFloor = (_, signal) => fetchDesks(signal)

export function DeskDetail({ desk, history }) {
  const flags = [[desk.position_lost, 'Position lost'], [desk.overload_up, 'Upward overload'],
    [desk.overload_down, 'Downward overload'], [desk.anti_collision, 'Anti-collision']]
  const active = flags.filter(([on]) => on).map(([, name]) => name)
  return (
    <article aria-label={'Details for ' + desk.name}>
      <div className="card-title"><h2>{desk.name}</h2><span className="zone">{desk.zone}</span></div>
      <dl>
        <div><dt>Desk ID</dt><dd className="id">{desk.desk_id}</dd></div>
        <div><dt>Last observation</dt><dd><Timestamp value={desk.last_seen_at} /></dd></div>
        <div><dt>Last known height</dt><dd>{desk.height_mm ?? '—'} mm</dd></div>
        <div><dt>Last source status</dt><dd>{desk.source_status ?? 'Unknown'}</dd></div>
        <div><dt>Last known speed</dt><dd>{desk.speed_mm_s ?? '—'} mm/s</dd></div>
        <div><dt>Activations / sit–stand changes</dt><dd>{desk.activations ?? '—'} / {desk.sit_stand_count ?? '—'}</dd></div>
        <div><dt>Last observed safety flags</dt><dd>{active.join(', ') || (desk.last_seen_at ? 'None' : 'Unknown')}</dd></div>
      </dl>
      {history.failed && <p role="status">Desk history is unavailable.</p>}
      {history.data ? <div className="history">
        <section><h3>Reading history</h3>
          {history.data.readings.length ? <div className="table-scroll"><table>
            <thead><tr><th>Observed</th><th>Status</th><th>Height</th><th>Speed</th></tr></thead>
            <tbody>{history.data.readings.map(r => <tr key={r.id}>
              <td><Timestamp value={r.observed_at} /></td><td>{r.status}</td>
              <td>{r.height_mm === null ? '—' : r.height_mm + ' mm'}</td>
              <td>{r.speed_mm_s === null ? '—' : r.speed_mm_s + ' mm/s'}</td>
            </tr>)}</tbody>
          </table></div> : <p>No recorded readings.</p>}
        </section>
        <section><h3>Historical errors</h3>
          {history.data.errors.length ? <ul>{history.data.errors.map(e =>
            <li key={[e.generation, e.source_time_s, e.error_code].join('/')}>
              <strong>E{e.error_code}</strong> · source {e.source_time_s} s · generation {e.generation}
              <br />First observed <Timestamp value={e.first_observed_at} />
            </li>)}</ul> : <p>No recorded errors.</p>}
        </section>
      </div> : !history.failed && <p>Loading desk history…</p>}
    </article>
  )
}

export default function App() {
  const floor = useRefresh(loadFloor, 'floor')
  const [selected, setSelected] = useState(null)
  const desks = floor.data?.items ?? []
  const desk = desks.find(d => d.desk_id === selected) ?? desks[0]
  const history = useRefresh(fetchHistory, desk?.desk_id)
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
        {degraded && <p className="notice">{floor.data?.diagnostic || 'Showing the last available desk data.'}</p>}
        {desks.length > 0 && <FloorPlan desks={desks} selected={desk.desk_id} onSelect={setSelected} />}
        {desk && <DeskDetail desk={desk} history={history} />}
        {!floor.data && !floor.failed && <p>Loading desk readings…</p>}
        {floor.data && !desks.length && <p>No desks discovered yet.</p>}
      </main>
    </>
  )
}
