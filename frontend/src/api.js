export async function fetchDesks(signal) {
  const response = await fetch('/api/desks', { signal, cache: 'no-store' })
  if (!response.ok) throw new Error('Desk readings are unavailable.')
  return response.json()
}
