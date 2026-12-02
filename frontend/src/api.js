async function get(path, signal) {
  const response = await fetch('/api/' + path, { signal, cache: 'no-store' })
  if (!response.ok) throw new Error('Desk readings are unavailable.')
  return response.json()
}

export const fetchDesks = signal => get('desks', signal)

export async function fetchHistory(id, signal) {
  const key = encodeURIComponent(id)
  const [history, errors] = await Promise.all([
    get('desks/' + key + '/history', signal),
    get('errors?desk_id=' + key, signal),
  ])
  return { id, readings: history.items, errors: errors.items }
}
