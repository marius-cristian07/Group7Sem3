// calls the backend with the session cookie and the csrf token for changes
// a lost session tells the app to show the sign in page again
export async function api(path, { method = 'GET', body, token, signal } = {}) {
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers['X-CSRF-Token'] = token
  const response = await fetch('/api/' + path, {
    method, signal, headers, body: JSON.stringify(body), cache: 'no-store', credentials: 'same-origin',
  })
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('auth/')) window.dispatchEvent(new Event('session-expired'))
    const error = await response.json().catch(() => ({}))
    throw Object.assign(new Error(error.error?.message || 'The request could not be completed.'),
      { status: response.status, code: error.error?.code })
  }
  return response.status === 204 ? null : response.json()
}

export const fetchDesks = signal => api('desks', {signal})

export async function fetchErrors(id, signal) {
  const result = await api('errors?desk_id=' + encodeURIComponent(id), {signal})
  return result.items
}

// makes a random request id so a retried click is not run twice
// works on plain http too where random uuid is not available
export function requestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 15) | 64
  bytes[8] = (bytes[8] & 63) | 128
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-')
}
