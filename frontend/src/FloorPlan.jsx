import { Fragment } from 'react'

export function deskName(desk) {
  return desk.name && desk.name !== desk.desk_id ? desk.name : `Desk ${desk.y * 4 + desk.x + 1}`
}

export function Timestamp({ value, short = false }) {
  if (!value) return <span>Awaiting observation</span>
  const utc = new Date(value).toISOString()
  const label = short ? utc.slice(11, 19) : utc.replace('T', ' ').slice(0, 23)
  return <time dateTime={value} title={utc}>{label} UTC</time>
}

export default function FloorPlan({ desks, selected, onSelect, groupIds, onToggle }) {
  return (
    <section className="plan-scroll" aria-label="Office desk positions">
      <div className="plan">
        {desks.map(desk => (
          <Fragment key={desk.desk_id}>
          <button type="button" className={'desk-tile state-' + desk.status}
            data-desk-id={desk.desk_id} aria-pressed={desk.desk_id === selected}
            style={{ gridColumn: desk.x + 1, gridRow: desk.y + 1 }} onClick={() => onSelect(desk.desk_id)}>
            <strong>{deskName(desk)}</strong>
            <span className="desk-state">{desk.status}</span>
            <span className="tile-height">{desk.height_mm ?? '—'} <small>mm</small></span>
            <span>{desk.zone}{desk.claimed_by_me && ' · Claimed by you'}</span>
            {desk.active_fault && <span>Active fault</span>}
            <Timestamp value={desk.last_seen_at} short />
          </button>
          {groupIds && <input className="desk-check" type="checkbox"
            style={{gridColumn: desk.x + 1, gridRow: desk.y + 1}}
            aria-label={'Select ' + deskName(desk) + ' for group movement'}
            checked={groupIds.includes(desk.desk_id)} onChange={() => onToggle(desk.desk_id)} />}
          </Fragment>
        ))}
      </div>
    </section>
  )
}
