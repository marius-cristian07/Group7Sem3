import { Fragment } from 'react'

export function deskName(desk) {
  return desk.name && desk.name !== desk.desk_id ? desk.name : `Desk ${desk.y * 4 + desk.x + 1}`
}

// Colour only marks what needs someone: seated and standing stay plain.
const tones = { error: 'danger', stale: 'warning', unknown: 'warning', offline: 'warning', moving: 'info' }
export const needsAttention = desk => desk.active_fault || ['error', 'stale', 'unknown', 'offline'].includes(desk.status)

export function StatusTag({ status, className = '' }) {
  const tone = tones[status]
  return <span className={(tone ? 'tag tone-' + tone : 'tag-plain') + ' desk-state ' + className}>{status}</span>
}

export function Timestamp({ value }) {
  if (!value) return <span>Awaiting observation</span>
  const date = new Date(value)
  const utc = date.toISOString()
  const today = date.toDateString() === new Date().toDateString()
  const label = date.toLocaleString('en-GB', today ? {hour: '2-digit', minute: '2-digit', second: '2-digit'}
    : {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'})
  return <time dateTime={value} title={utc}>{label}</time>
}

export default function FloorPlan({ desks, selected, onSelect, groupIds, onToggle }) {
  return (
    <section className="plan-scroll" aria-label="Office desk positions">
      <div className="plan">
        {desks.map(desk => (
          <Fragment key={desk.desk_id}>
          <button type="button" className={'desk-tile state-' + desk.status + (desk.claimed_by_me ? ' mine' : '')}
            data-desk-id={desk.desk_id} aria-pressed={desk.desk_id === selected}
            style={{ gridColumn: desk.x + 1, gridRow: desk.y + 1 }} onClick={() => onSelect(desk.desk_id)}>
            <strong className="tile-name">{deskName(desk)}</strong>
            <span className="tile-height">{desk.height_mm ?? '—'} <small>mm</small></span>
            <StatusTag status={desk.status} />
            {desk.active_fault && <span className="tag tone-danger">Active fault</span>}
            <span className="tile-claim">{desk.claimed_by_me ? 'Claimed by you' : desk.claimed ? 'Claimed by someone else' : 'Unclaimed'}</span>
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
