// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Login, Ownership } from './AccountPanel'
import * as api from './api'

let root, host
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})
afterEach(() => {
  act(() => root.unmount())
  host.remove()
  vi.restoreAllMocks()
})

function fill(name, value) {
  host.querySelector(`input[name="${name}"]`).value = value
}

it('signs in with the email and password typed and hands over the session', async () => {
  // Given the sign-in page and a backend that accepts the password
  const session = { user_id: 'u1', role: 'employee', csrf_token: 'csrf' }
  const call = vi.spyOn(api, 'api').mockResolvedValue(session)
  const onLogin = vi.fn()
  act(() => root.render(<Login onLogin={onLogin} />))

  // When the person types their details and presses Sign in
  fill('email', 'alex@smartoffice.test')
  fill('password', 'secret')
  await act(async () => host.querySelector('button').click())

  // Then the details go to auth/login and the session is handed over
  expect(call).toHaveBeenCalledWith('auth/login', { method: 'POST', body: { email: 'alex@smartoffice.test', password: 'secret' } })
  expect(onLogin).toHaveBeenCalledWith(session)
})

it('shows the reason when signing in fails', async () => {
  // Given a backend that refuses the password
  vi.spyOn(api, 'api').mockRejectedValue(new Error('Email or password is incorrect'))
  act(() => root.render(<Login onLogin={() => {}} />))

  // When the person signs in
  fill('email', 'alex@smartoffice.test')
  fill('password', 'wrong')
  await act(async () => host.querySelector('button').click())

  // Then the reason is shown and the button can be used again
  expect(host.querySelector('[role="alert"]').textContent).toBe('Email or password is incorrect')
  expect(host.querySelector('button').disabled).toBe(false)
})

it('claims a free desk with the CSRF token and refreshes', async () => {
  // Given a free desk
  const call = vi.spyOn(api, 'api').mockResolvedValue({})
  const refresh = vi.fn()
  act(() => root.render(<Ownership desk={{ desk_id: 'd 1', available_to_claim: true, claimed_by_me: false }}
    session={{ csrf_token: 'csrf' }} refresh={refresh} />))

  // When the person presses Claim desk
  expect(host.querySelector('button').textContent).toBe('Claim desk')
  await act(async () => host.querySelector('button').click())

  // Then the claim is requested for that desk and the dashboard refreshes
  expect(call).toHaveBeenCalledWith('desks/d%201/claim', { method: 'POST', token: 'csrf' })
  expect(refresh).toHaveBeenCalled()
})

it('releases a desk the person holds', async () => {
  // Given a desk the person has claimed
  const call = vi.spyOn(api, 'api').mockResolvedValue(null)
  act(() => root.render(<Ownership desk={{ desk_id: 'd1', available_to_claim: false, claimed_by_me: true }}
    session={{ csrf_token: 'csrf' }} refresh={() => {}} />))

  // When they press Release desk
  expect(host.querySelector('button').textContent).toBe('Release desk')
  await act(async () => host.querySelector('button').click())

  // Then the claim is deleted
  expect(call).toHaveBeenCalledWith('desks/d1/claim', { method: 'DELETE', token: 'csrf' })
})

it('does not offer to claim a desk someone else holds', () => {
  // Given a desk claimed by someone else, Then its button is disabled
  vi.spyOn(api, 'api')
  act(() => root.render(<Ownership desk={{ desk_id: 'd1', available_to_claim: false, claimed_by_me: false }}
    session={{ csrf_token: 'csrf' }} refresh={() => {}} />))
  const button = host.querySelector('button')
  expect(button.textContent).toBe('Unavailable to claim')
  expect(button.disabled).toBe(true)
})
