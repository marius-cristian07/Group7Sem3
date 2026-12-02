// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import FloorPlan from './FloorPlan'
import App, { DeskDetail } from './App'
import * as api from './api'

const data = { desk_id: 'a', name: 'Desk A', status: 'stale', x: 2, y: 1, zone: 'Office',
  height_mm: 744, last_seen_at: '2026-12-02T18:42:32Z', source_status: 'Normal' }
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

it('uses persisted coordinates, labels retained telemetry and selects by identity', () => {
  const select = vi.fn()
  act(() => root.render(<FloorPlan desks={[data]} selected="a" onSelect={select} />))
  const tile = host.querySelector('button')
  expect(tile.style.gridColumn).toBe('3')
  expect(tile.style.gridRow).toBe('2')
  expect(tile.textContent).toContain('stale')
  expect(tile.textContent).toContain('744 mm')
  expect(tile.querySelector('time').dateTime).toBe(data.last_seen_at)
  act(() => tile.click())
  expect(select).toHaveBeenCalledWith('a')
})

it('renders never-observed desks without inventing a time or height', () => {
  act(() => root.render(<FloorPlan desks={[{...data, height_mm:null, last_seen_at:null, status:'unknown'}]} />))
  expect(host.textContent).toContain('— mm')
  expect(host.textContent).toContain('Awaiting observation')
  expect(host.querySelector('time')).toBeNull()
})

it('cancels the old detail request and ignores its late response after selection', async () => {
  const second = {...data, desk_id:'b', name:'Desk B', x:3}
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:[data, second], monitoring:'online'})
  let finishOld, oldSignal
  vi.spyOn(api, 'fetchHistory').mockImplementation((id, signal) => {
    if (id === 'b') return Promise.resolve({readings:[], errors:[]})
    oldSignal = signal
    return new Promise(resolve => { finishOld = resolve })
  })
  await act(async () => root.render(<App />))
  await act(async () => host.querySelector('[data-desk-id="b"]').click())
  expect(oldSignal.aborted).toBe(true)
  await act(async () => finishOld({readings:[], errors:[
    {generation:1, source_time_s:120, error_code:93, first_observed_at:data.last_seen_at}
  ]}))
  expect(host.querySelector('article').getAttribute('aria-label')).toBe('Details for Desk B')
  expect(host.querySelector('article').textContent).toContain('No recorded errors.')
})

it('separates historical E93 and transition rows from current flags', () => {
  const history = { data: { readings: [
    {id: 1, observed_at:data.last_seen_at, status:'offline', height_mm:null, speed_mm_s:null}
  ], errors: [{generation:1, source_time_s:120, error_code:93, first_observed_at:data.last_seen_at}] } }
  act(() => root.render(<DeskDetail desk={data} history={history} />))
  expect(host.querySelector('dl').textContent).toContain('Last observed safety flagsNone')
  expect(host.querySelector('tbody').textContent).toContain('offline——')
  expect(host.querySelector('li').textContent).toContain('E93')
  expect(host.querySelector('li time').dateTime).toBe(data.last_seen_at)
})
