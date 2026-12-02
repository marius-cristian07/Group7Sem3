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
    throw Object.assign(new Error(error.error?.message || 'The request could not be completed.'), { status: response.status })
  }
  return response.status === 204 ? null : response.json()
}

export const fetchDesks = signal => api('desks', {signal})

export async function fetchErrors(id, signal) {
  const result = await api('errors?desk_id=' + encodeURIComponent(id), {signal})
  return result.items
}
