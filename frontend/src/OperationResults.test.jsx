// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import OperationResults from './OperationResults'
import * as api from './api'

const RUN = 'a1b2c3d4-0000-4000-8000-000000000001'
const desks = [{ desk_id: 'd1', name: 'Desk One' }, { desk_id: 'd2', name: 'Desk Two' }]
const leg = (state, reason = null, command_id = null) => ({ command_id, state, reason })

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

async function show(detail) {
  const calls = []
  vi.spyOn(api, 'api').mockImplementation(async (path, options = {}) => {
    calls.push([path, options.method || 'GET'])
    return path === 'cleaning-runs' ? { items: [{ run_id: RUN, start_at: detail.start_at, reason: detail.reason }] }
      : path === 'cleaning-runs/' + RUN ? detail : {}
  })
  await act(async () => root.render(<OperationResults desks={desks} token="csrf" selected={null} setSelected={() => {}} />))
  return calls
}

const button = text => [...host.querySelectorAll('button')].find(b => b.textContent === text)

it('shows a desk skipped without a command with its reason and no cancel button', async () => {
  // Given a group move where one desk was skipped before any command existed
  await show({ run_id: RUN, start_at: '2026-12-06T08:00:00Z', return_at: null, reason: null, operations: {},
    settings: { raise_mm: 1100, return_mm: null },
    desks: [{ desk_id: 'd1', raise: leg('skipped', 'warning_device_busy'), return: leg('pending') }] })

  // Then the desk shows its name and why it was skipped in plain words, and offers nothing to cancel
  const item = host.querySelector('.run-results li')
  expect(item.textContent).toContain('Desk One')
  expect(item.textContent).toContain("Move Didn't move because the Pico was busy")
  expect(item.textContent).not.toContain('warning_device_busy')
  expect(button('Cancel desk')).toBeUndefined()
})

it('says a desk already at the target height plainly, without the state code', async () => {
  // Given a cleaning run whose raise found a desk already at that height
  await show({ run_id: RUN, start_at: '2026-12-06T08:00:00Z', return_at: '2026-12-06T09:00:00Z', reason: null,
    operations: {}, settings: { raise_mm: 1100, return_mm: 720 },
    desks: [{ desk_id: 'd1', raise: leg('no_op', 'already_at_target', 'cmd-1'), return: leg('pending') }] })

  // Then the raise reads as a sentence and the return is waiting
  const item = host.querySelector('.run-results li')
  expect(item.textContent).toContain('Up Already at that height')
  expect(item.textContent).toContain('Back down Waiting to start')
  expect(item.textContent).not.toContain('no_op')
})

it('cancels a desk still in its warning through its own command', async () => {
  // Given a desk whose move is still in its warning
  const calls = await show({ run_id: RUN, start_at: '2026-12-06T08:00:00Z', return_at: null, reason: null,
    operations: {}, settings: { raise_mm: 1100, return_mm: null },
    desks: [{ desk_id: 'd2', raise: leg('warning', null, 'cmd-2'), return: leg('pending') }] })

  // When the manager presses Cancel desk
  await act(async () => button('Cancel desk').click())

  // Then that desk's command is cancelled
  expect(calls).toContainEqual(['commands/cmd-2/cancel', 'POST'])
})

it('offers the overdue return and authorises it for the run', async () => {
  // Given a cleaning run whose return needs a manager's decision
  const calls = await show({ run_id: RUN, start_at: '2026-12-06T08:00:00Z', return_at: '2026-12-06T09:00:00Z',
    reason: 'return_decision_required', operations: {}, settings: { raise_mm: 1100, return_mm: 720 },
    desks: [{ desk_id: 'd1', raise: leg('completed', 'observed_at_target', 'cmd-1'), return: leg('pending') }] })

  // When the manager authorises it
  await act(async () => button('Authorize overdue return').click())

  // Then the return is requested for this run
  expect(calls).toContainEqual(['cleaning-runs/' + RUN + '/return', 'POST'])
})
