// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import CleaningPanel from './CleaningPanel'
import * as api from './api'

const SCHEDULE = {schedule_id: 's1', scope: {all: true}, timezone: 'Europe/Copenhagen', weekdays: [1, 2, 3, 4, 5],
  start_local: '18:00', end_local: '06:00', raise_mm: 1150, return_mm: 720, active: true,
  preview: {start_utc: '2026-12-07T17:00:00Z', end_utc: '2026-12-08T05:00:00Z'}}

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

// Given a manager looking at their one saved, active schedule
async function showSchedule() {
  const calls = vi.spyOn(api, 'api').mockImplementation(async path =>
    path === 'schedules' ? {items: [SCHEDULE]} : path === 'schedules/preview' ? SCHEDULE.preview : null)
  await act(async () => root.render(<CleaningPanel token="csrf" setSelected={() => {}} />))
  const select = host.querySelector('.schedule-pick select')
  await act(async () => {
    select.value = 's1'
    select.dispatchEvent(new Event('change', {bubbles: true}))
  })
  return calls
}

const button = text => [...host.querySelectorAll('button')].find(b => b.textContent === text)
const sent = (calls, method) => calls.mock.calls.filter(([, options]) => options?.method === method)

it('deletes the selected schedule only after the manager confirms', async () => {
  const calls = await showSchedule()

  // When the manager presses Delete schedule once, Then nothing is deleted yet and it asks to confirm
  await act(async () => button('Delete schedule').click())
  expect(sent(calls, 'DELETE')).toEqual([])

  // When they press Confirm delete, Then that schedule is deleted
  await act(async () => button('Confirm delete').click())
  expect(sent(calls, 'DELETE')).toEqual([['schedules/s1', {method: 'DELETE', token: 'csrf', body: undefined}]])
})

it('disables a schedule by saving it as not active', async () => {
  const calls = await showSchedule()

  // When the manager presses Disable schedule
  await act(async () => button('Disable schedule').click())

  // Then the schedule is saved with active set to false
  const [[path, options]] = sent(calls, 'PUT')
  expect(path).toBe('schedules/s1')
  expect(options.body).toEqual(expect.objectContaining({active: false, start_local: '18:00'}))
})
