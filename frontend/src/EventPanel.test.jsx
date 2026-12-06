// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import EventPanel from './EventPanel'
import * as api from './api'

const EVENT = 'e0000000-0000-4000-8000-000000000001'
const desks = [{ desk_id: 'd1', name: 'Desk One' }]
let root, host
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  host = document.createElement('div')
  root = createRoot(host)
})
afterEach(() => {
  act(() => root.unmount())
  vi.restoreAllMocks()
})

async function until(check) {
  for (let i = 0; i < 40 && !check(); i++) await act(() => new Promise(resolve => setTimeout(resolve, 25)))
  expect(check()).toBe(true)
}

function backend(warning) {
  const calls = []
  vi.spyOn(api, 'api').mockImplementation(async (path, options = {}) => {
    calls.push([path, options.method || 'GET', options.body])
    if (path === 'events') return { server_time: '2026-12-06T10:00:00Z', items: [warning] }
    return null
  })
  return calls
}

it('shows an employee their movement warning and confirms they saw it', async () => {
  // Given a warning for a move of the employee's desk, still waiting for the Pico
  const calls = backend({ event_id: EVENT, desk_id: 'd1', kind: 'movement_warning', command_id: 'cmd-1',
    operation_id: null, target_mm: 1100, cancel_until: null, ttl_ms: 30000 })

  // When the dashboard shows it
  act(() => root.render(<EventPanel session={{ role: 'employee', csrf_token: 'csrf' }} desks={desks} />))
  await until(() => calls.some(([path]) => path === 'events/' + EVENT + '/delivered'))

  // Then it names the desk and target, and tells the backend this console showed it
  const warning = host.querySelector('.movement-warning')
  expect(warning.textContent).toContain('Movement warning')
  expect(warning.textContent).toContain('Desk One')
  expect(warning.textContent).toContain('Target 1100 mm · Waiting for warning delivery')
  const [, method, body] = calls.find(([path]) => path === 'events/' + EVENT + '/delivered')
  expect(method).toBe('POST')
  expect(body.command_id).toBe('cmd-1')
})

it('counts down once both receipts are in and cancels the move', async () => {
  // Given a warning whose countdown ends 8 seconds after the server time
  const calls = backend({ event_id: EVENT, desk_id: 'd1', kind: 'movement_warning', command_id: 'cmd-1',
    operation_id: null, target_mm: 1100, cancel_until: '2026-12-06T10:00:08Z', ttl_ms: 30000 })
  act(() => root.render(<EventPanel session={{ role: 'employee', csrf_token: 'csrf' }} desks={desks} />))
  await until(() => host.querySelector('.countdown') !== null)

  // Then the countdown shows the seconds left (the panel clock ticks every 250 ms)
  expect(host.querySelector('.countdown').textContent).toMatch(/Dispatch eligible in [789] s/)

  // When the person presses Cancel this movement
  await act(async () => host.querySelector('button.cancel').click())

  // Then that command is cancelled
  expect(calls).toContainEqual(['commands/cmd-1/cancel', 'POST', undefined])
})
