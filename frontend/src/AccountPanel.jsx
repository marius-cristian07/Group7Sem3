import { useEffect, useState } from 'react'
import { api } from './api'

export function Login({ onLogin }) {
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event) {
    event.preventDefault()
    const {email, password} = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setMessage('')
    try { onLogin(await api('auth/login', {method: 'POST', body: {email, password}})) }
    catch (error) { setMessage(error.message); setBusy(false) }
  }
  return <main className="account-page"><article><h1>Sign in to SmartOffice</h1>
    <form className="account-form" onSubmit={submit}>
      <label>Email<input name="email" type="email" autoComplete="username" required /></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
      <button disabled={busy}>Sign in</button>{message && <p role="alert">{message}</p>}
    </form></article></main>
}

export function Ownership({ desk, session, refresh }) {
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  async function change() {
    setBusy(true)
    setMessage('')
    try {
      await api('desks/' + encodeURIComponent(desk.desk_id) + '/claim', {
        method: desk.claimed_by_me ? 'DELETE' : 'POST', token: session.csrf_token,
      })
      refresh()
    } catch (error) { setMessage(error.message) }
    finally { setBusy(false) }
  }
  return <div className="ownership"><button onClick={change}
    disabled={busy || (!desk.available_to_claim && !desk.claimed_by_me)}>
    {desk.claimed_by_me ? 'Release desk' : desk.available_to_claim ? 'Claim desk' : 'Unavailable to claim'}
  </button>{message && <span role="alert">{message}</span>}</div>
}

export default function AccountPanel({ session, refresh, onLogout }) {
  const [values, setValues] = useState(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    api('users/me/preferences', {signal: controller.signal}).then(setValues).catch(error => {
      if (!controller.signal.aborted) setMessage(error.message)
    })
    return () => controller.abort()
  }, [])
  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    try {
      const body = Object.fromEntries(Object.entries(values).map(([field, value]) => [field, Number(value)]))
      setValues(await api('users/me/preferences', {method:'PUT', token:session.csrf_token, body}))
      setMessage('Preferences saved.')
      refresh()
    } catch (error) { setMessage(error.message) }
    finally { setBusy(false) }
  }
  async function logout() {
    try { await api('auth/logout', {method:'POST', token:session.csrf_token}); onLogout() }
    catch (error) { if (error.status === 401) onLogout(); else setMessage(error.message) }
  }
  return <article className="preferences"><div className="card-title"><h2>My preferences</h2>
    <button onClick={logout}>Sign out</button></div>
    {values && <form className="account-form" onSubmit={save}>
      {Object.entries({sit_mm:'Sitting height (mm)', stand_mm:'Standing height (mm)', sit_limit_min:'Sitting limit (minutes)'}).map(([key,label]) =>
        <label key={key}>{label}<input type="number" step="1" required min={key === 'sit_limit_min' ? 1 : 680}
          max={key === 'sit_limit_min' ? 2147483647 : 1320} value={values[key]}
          onChange={event => setValues({...values, [key]:event.target.value})} /></label>)}
      <button disabled={busy}>Save preferences</button></form>}
    {message && <p role="status">{message}</p>}</article>
}
