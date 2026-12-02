import { useEffect, useState } from 'react'
import { fetchDesks } from './api'

function Desk({ desk }) {
  const observed = new Date(desk.last_seen_at)
  return (
    <article aria-label={desk.name}>
      <div className="card-title"><h2>{desk.name}</h2><span className="zone">{desk.zone}</span></div>
      <div className="measurement">
        <div><p className="label">Desk height</p><p className="height">{desk.height_mm} <small>mm</small></p></div>
        <div className="elevation" aria-hidden="true">
          <div className="table" style={{ height: Math.max(12, Math.min(95, desk.height_mm / 14)) + '%' }}>
            <i className="tabletop" /><i className="leg left" /><i className="leg right" />
          </div>
        </div>
      </div>
      <dl>
        <div><dt>Desk ID</dt><dd className="id">{desk.desk_id}</dd></div>
        <div><dt>Last observation · UTC</dt><dd><time dateTime={desk.last_seen_at}>{observed.toISOString().replace('T', ' ').replace('Z', '')}</time></dd></div>
      </dl>
    </article>
  )
}

export default function App() {
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function refresh() {
      try {
        const next = await fetchDesks(controller.signal)
        if (!controller.signal.aborted) {
          setData(next)
          setFailed(false)
        }
      } catch {
        if (!controller.signal.aborted) setFailed(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 2000)
      }
    }
    refresh()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [])

  const degraded = failed || data?.monitoring === 'degraded'
  const online = data?.monitoring === 'online'
  let status = 'Connecting'
  if (degraded) status = failed ? 'API unavailable' : 'Monitoring interrupted'
  else if (online) status = 'Receiving readings'
  return (
    <>
      <header><span className="brand-mark" aria-hidden="true">▥</span>SmartOffice</header>
      <main>
        <div className="page-title"><h1>Desk monitor</h1>
          <span role="status" className={'signal ' + (degraded ? 'warning' : online ? 'online' : '')}>{status}</span>
        </div>
        {degraded && <p className="notice">{data?.items.length ? 'Showing the last saved observation.' : 'Waiting for desk readings to become available.'}</p>}
        {data?.items.map(desk => <Desk key={desk.desk_id} desk={desk} />)}
        {!data && !failed && <p>Loading desk readings…</p>}
        {data?.items.length === 0 && !degraded && <p>No desk observations yet.</p>}
      </main>
    </>
  )
}
