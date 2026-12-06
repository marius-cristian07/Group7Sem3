export function deskName(desk) {
  return desk.name && desk.name !== desk.desk_id ? desk.name : `Desk ${desk.y * 4 + desk.x + 1}`
}

// Colour only marks what needs someone: seated and standing stay plain.
const tones = { error: 'danger', stale: 'warning', unknown: 'warning', offline: 'warning', moving: 'info' }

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

function claimText(desk) {
  return desk.claimed_by_me ? 'Claimed by you' : desk.claimed ? 'Claimed by someone else' : 'Unclaimed'
}

// Desks fill each row as far as the width allows, in floor order: row by row, then left to right.
const byPosition = (a, b) => a.y - b.y || a.x - b.x

// With `claim` (the employee view) a tile is not selectable: it holds its own Claim button instead.
export default function FloorPlan({ desks, selected, onSelect, groupIds, onToggle, claim }) {
  return (
    <section aria-label="Office desk positions">
      <div className="plan">
        {[...desks].sort(byPosition).map(desk => {
          const className = 'desk-tile state-' + desk.status + (desk.claimed_by_me ? ' mine' : '')
          const body = <>
            <strong className="tile-name">{deskName(desk)}</strong>
            <span className="tile-height">{desk.height_mm ?? '—'} <small>mm</small></span>
            <StatusTag status={desk.status} />
            {desk.active_fault && <span className="tag tone-danger">Active fault</span>}
          </>
          if (claim) return <div key={desk.desk_id} className={className} data-desk-id={desk.desk_id}>
            {body}
            {claim(desk) ?? <span className={'tile-claim' + (desk.claimed_by_me ? '' : ' tag-grey')}>{claimText(desk)}</span>}
          </div>
          return <div key={desk.desk_id} className="tile-slot">
          <button type="button" className={className}
            data-desk-id={desk.desk_id} aria-pressed={desk.desk_id === selected}
            onClick={() => onSelect(desk.desk_id)}>
            {body}
            <span className="tile-claim">{claimText(desk)}</span>
          </button>
          {groupIds && <input className="desk-check" type="checkbox"
            aria-label={'Select ' + deskName(desk) + ' for group movement'}
            checked={groupIds.includes(desk.desk_id)} onChange={() => onToggle(desk.desk_id)} />}
          </div>
        })}
      </div>
    </section>
  )
}
