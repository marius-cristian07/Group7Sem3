import { useState } from 'react'
import { api } from './api'

export function Brand() {
  return <span className="brand">
    <svg className="brand-mark" viewBox="0 0 36 32" fill="currentColor" aria-hidden="true" focusable="false">
      <path d="M2 12 8.5 4.5a2 2 0 0 1 1.5-.7h16a2 2 0 0 1 1.5.7L34 12Z" />
      <path d="M2 14h32v2a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1Z" />
      <rect x="4" y="17" width="3.5" height="12" rx="1" />
      <rect x="28.5" y="17" width="3.5" height="12" rx="1" />
      <path opacity=".65" d="M9 17h3v6H9zm15 0h3v6h-3z" />
    </svg>
    SmartOffice
  </span>
}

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
  return <>
    <header className="topbar"><div className="topbar-inner wrap"><Brand /></div></header>
    <main className="login wrap">
      <h1>Sign in</h1>
      <p className="lead">Desks only move after a warning on the Pico, and you have 10 seconds to cancel.</p>
      <form className="account-form" onSubmit={submit}>
        <label>Email<input name="email" type="email" autoComplete="username" required /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        <button disabled={busy} aria-busy={busy}>Sign in</button>{message && <p role="alert">{message}</p>}
      </form>
    </main>
  </>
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
  return <div className="ownership"><button onClick={change} aria-busy={busy}
    className={desk.claimed_by_me ? 'secondary' : ''}
    disabled={busy || (!desk.available_to_claim && !desk.claimed_by_me)}>
    {desk.claimed_by_me ? 'Release desk' : desk.available_to_claim ? 'Claim desk' : 'Unavailable to claim'}
  </button>{message && <span role="alert">{message}</span>}</div>
}

export function DashboardHeader({ token, onLogout }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function logout() {
    setBusy(true)
    setError('')
    try {
      await api('auth/logout', {method:'POST', token})
      onLogout()
    } catch (e) {
      if (e.status === 401) onLogout()
      else { setError(e.message); setBusy(false) }
    }
  }
  return <header className="topbar"><div className="topbar-inner wrap">
    <Brand />
    <button className="sign-out" disabled={busy} aria-busy={busy} onClick={logout}>Sign out</button>
    {error && <p role="alert">{error}</p>}
  </div></header>
}

const fields = {sit_mm:'Sitting height (mm)', stand_mm:'Standing height (mm)', sit_limit_min:'Remind me after (minutes)'}

export default function AccountPanel({ session, refresh, prefs }) {
  const [draft, setDraft] = useState(null)
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const values = draft ?? prefs.values
  const known = Number.isFinite(prefs.values?.sit_mm)
  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setMessage(null)
    try {
      const body = Object.fromEntries(Object.entries(values).map(([field, value]) => [field, Number(value)]))
      prefs.setValues(await api('users/me/preferences', {method:'PUT', token:session.csrf_token, body}))
      setDraft(null)
      setMessage({ok: true, text: 'Saved.'})
      refresh()
    } catch (error) { setMessage({ok: false, text: error.message}) }
    finally { setBusy(false) }
  }
  return <details className="disclose preferences">
    <summary><h2>Your sit and stand heights</h2>
      {known && <span className="meta">Sit {prefs.values.sit_mm} mm, stand {prefs.values.stand_mm} mm,
        reminder after {prefs.values.sit_limit_min} min</span>}</summary>
    {prefs.error && <p role="alert">{prefs.error}</p>}
    {!values && !prefs.error && <p className="meta">Loading your heights…</p>}
    {values && <form className="account-form" onSubmit={save}>
      {Object.entries(fields).map(([key, label]) =>
        <label key={key}>{label}<input type="number" step="1" required min={key === 'sit_limit_min' ? 1 : 680}
          max={key === 'sit_limit_min' ? 2147483647 : 1320} value={values[key] ?? ''}
          onChange={event => setDraft({...values, [key]: event.target.value})} /></label>)}
      <button disabled={busy || !draft} aria-busy={busy}>Save heights</button></form>}
    {message && <p role={message.ok ? 'status' : 'alert'} className={message.ok ? 'tone-success-text' : ''}>{message.text}</p>}
  </details>
}
