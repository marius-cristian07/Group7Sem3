// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import FloorPlan from './FloorPlan'
import { Dashboard, DeskDetail } from './App'
import * as api from './api'
import GroupMovement from './GroupMovement'

const data = { desk_id: 'a', name: 'Desk A', status: 'stale', x: 2, y: 1,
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

it('orders desks by their floor position, labels retained telemetry and selects by identity', () => {
  // Given two desks listed out of floor order
  const select = vi.fn()
  const later = {...data, desk_id:'b', name:'Desk B', x:0, y:2}
  act(() => root.render(<FloorPlan desks={[later, data]} selected="a" onSelect={select} />))

  // Then they appear row by row, each with its retained reading and no timestamp
  const tiles = [...host.querySelectorAll('button')]
  expect(tiles.map(t => t.dataset.deskId)).toEqual(['a', 'b'])
  expect(tiles[0].textContent).toContain('stale')
  expect(tiles[0].textContent).toContain('744 mm')
  expect(tiles[0].querySelector('time')).toBeNull()

  // When a tile is clicked, Then that desk is selected by its ID
  act(() => tiles[0].click())
  expect(select).toHaveBeenCalledWith('a')
})

it('renders never-observed desks without inventing a time or height', () => {
  act(() => root.render(<FloorPlan desks={[{...data, height_mm:null, last_seen_at:null, status:'unknown'}]} />))
  expect(host.textContent).toContain('— mm')
  expect(host.textContent).toContain('unknown')
  expect(host.querySelector('time')).toBeNull()
})

it.each(['employee', 'manager'])('shows claim ownership on every card before selection for a %s', async role => {
  const desks = [
    {...data, desk_id:'mine', claimed:true, claimed_by_me:true},
    {...data, desk_id:'theirs', claimed:true, claimed_by_me:false},
    {...data, desk_id:'free', claimed:false, claimed_by_me:false},
  ].map((desk, x) => ({...desk, x, available_to_claim:false}))
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:desks, monitoring:'online'})
  vi.spyOn(api, 'fetchErrors').mockResolvedValue([])
  vi.spyOn(api, 'api').mockResolvedValue({items:[]})
  await act(async () => root.render(<Dashboard session={{role}} />))
  const cards = [...host.querySelectorAll('.desk-tile')]
  expect(cards.map(card => card.lastElementChild.textContent)).toEqual([
    'Claimed by you', 'Claimed by someone else', 'Unclaimed',
  ])
  for (const card of cards) {
    expect(card.querySelector('time')).toBeNull()
  }
})

it('cancels the old detail request and ignores its late response after selection', async () => {
  const second = {...data, desk_id:'b', name:'Desk B', x:3}
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:[data, second], monitoring:'online'})
  let finishOld, oldSignal
  vi.spyOn(api, 'fetchErrors').mockImplementation((id, signal) => {
    if (id === 'b') return Promise.resolve([])
    oldSignal = signal
    return new Promise(resolve => { finishOld = resolve })
  })
  vi.spyOn(api, 'api').mockImplementation(async path => path === 'users/me/preferences'
    ? {sit_mm:720, stand_mm:1150, sit_limit_min:45} : {items:[]})
  await act(async () => root.render(<Dashboard session={{role:'manager'}} />))
  await act(async () => host.querySelector('[data-desk-id="b"]').click())
  expect(oldSignal.aborted).toBe(true)
  await act(async () => finishOld([
    {generation:1, source_time_s:120, error_code:93, first_observed_at:data.last_seen_at}
  ]))
  expect(host.querySelector('article[aria-label^="Details"]').getAttribute('aria-label')).toBe('Details for Desk B')
  expect(host.querySelector('article[aria-label^="Details"]').textContent).toContain('No recorded errors.')
})

it('shows managers the desk ID and explains each recorded error in plain words', () => {
  // Given a desk with one collision recorded two minutes into its own clock
  const errors = { data: [{generation:1, source_time_s:120, error_code:93, first_observed_at:data.last_seen_at}] }
  act(() => root.render(<DeskDetail desk={{...data, generation:1}} manager errors={errors} />))

  // Then the manager sees the desk ID and what happened, without codes or internal counters
  expect(host.querySelector('dl').textContent).toContain('Desk IDa')
  const row = host.querySelector('li').textContent
  expect(row).toContain('Collision')
  expect(row).toContain('The desk hit something while moving and stopped.')
  expect(row).toContain('desk clock 2 min 0 s')
  for (const hidden of ['E93', 'generation', 'source 120']) expect(row).not.toContain(hidden)
  expect(host.textContent).not.toContain('Reading history')
})

it('marks errors from before the desk was last reset', () => {
  // Given a desk on its second run whose error dates from the first
  const errors = { data: [{generation:1, source_time_s:45, error_code:93, first_observed_at:data.last_seen_at}] }
  act(() => root.render(<DeskDetail desk={{...data, generation:2}} manager errors={errors} />))

  // Then the error says it is from before the reset
  expect(host.querySelector('li').textContent).toContain('desk clock 45 s · before the desk was last reset')
})

it('names an error code it does not know instead of hiding it', () => {
  const errors = { data: [{generation:1, source_time_s:3900, error_code:7, first_observed_at:data.last_seen_at}] }
  act(() => root.render(<DeskDetail desk={{...data, generation:1}} manager errors={errors} />))

  const row = host.querySelector('li').textContent
  expect(row).toContain('The desk reported error code 7.')
  expect(row).toContain('desk clock 1 h 5 min')
})

it('tells managers when a desk is in a collision right now', () => {
  // Given a desk whose collision flag is up
  const desk = {...data, generation:1, active_fault:true, anti_collision:true, source_status:'Collision'}
  act(() => root.render(<DeskDetail desk={desk} manager errors={{data: []}} />))

  // Then the panel says so and that the desk will not move
  expect(host.querySelector('.history').textContent).toContain("Collision right now. This desk won't move until it clears.")
})

it.each([
  {holds: true, name: 'with a desk sees the same desk hero as an employee'},
  {holds: false, name: 'without a desk sees how many desks are free, as an employee does'},
])('a manager $name', async ({holds}) => {
  // Given a manager who does or does not hold the only desk
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:[{...data, status:'seated', claimed:holds, claimed_by_me:holds,
    available_to_claim:!holds}], monitoring:'online'})
  vi.spyOn(api, 'fetchErrors').mockResolvedValue([])
  vi.spyOn(api, 'api').mockResolvedValue({items:[], sit_mm:720, stand_mm:1150, sit_limit_min:45})

  // When the dashboard opens
  await act(async () => root.render(<Dashboard session={{role:'manager'}} />))

  // Then the hero shows their desk with the sitting timer and Stand and Sit, or the free-desk count
  const headline = host.querySelector('h1').textContent
  if (holds) {
    expect(headline).toBe('Desk A')
    expect(host.querySelector('.hero [aria-label="Sitting timer"]')).not.toBeNull()
    const labels = [...host.querySelectorAll('.hero button.preset')].map(b => b.textContent)
    expect(labels).toEqual(['Stand 1150 mm', 'Sit 720 mm'])
  } else {
    expect(headline).toBe('1 of 1 desks are free')
    expect(host.querySelector('.hero [aria-label="Desk movement"]')).toBeNull()
  }
})

it('shows employees a friendly name even before discovery resolves the desk name', async () => {
  const desk = {...data, desk_id:'private-id', name:'private-id'}
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:[desk], monitoring:'online'})
  const errors = vi.spyOn(api, 'fetchErrors')
  vi.spyOn(api, 'api').mockResolvedValue({sit_mm:720, stand_mm:1150, sit_limit_min:45})
  await act(async () => root.render(<Dashboard session={{role:'employee'}} />))
  expect(host.querySelector('.desk-tile .tile-name').textContent).toBe('Desk 7')
  expect(host.querySelector('article[aria-label^="Details"]')).toBeNull()
  for (const hidden of ['private-id', 'Desk ID', 'Reading history', 'Error history']) {
    expect(host.textContent).not.toContain(hidden)
  }
  expect(host.querySelector('.desk-check')).toBeNull()
  expect(host.querySelector('[aria-label="Manager group controls"]')).toBeNull()
  expect(errors).not.toHaveBeenCalled()
})

it('lets an employee claim a free desk from its tile on the floor plan', async () => {
  // Given an employee viewing a floor with one free desk and one taken desk
  const desks = [{...data, desk_id:'free', status:'seated', available_to_claim:true},
    {...data, desk_id:'taken', x:3, status:'seated', claimed:true, available_to_claim:false}]
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:desks, monitoring:'online'})
  const calls = vi.spyOn(api, 'api').mockResolvedValue({sit_mm:720, stand_mm:1150, sit_limit_min:45})
  await act(async () => root.render(<Dashboard session={{role:'employee', csrf_token:'csrf'}} />))

  // Then only the free desk offers Claim desk; the taken one says who holds it
  const free = host.querySelector('[data-desk-id="free"]')
  expect(free.querySelector('button').textContent).toBe('Claim desk')
  expect(host.querySelector('[data-desk-id="taken"]').lastElementChild.textContent).toBe('Claimed by someone else')

  // When the employee presses Claim desk, Then that desk is claimed
  await act(async () => free.querySelector('button').click())
  expect(calls).toHaveBeenCalledWith('desks/free/claim', {method:'POST', token:'csrf'})
})

it.each([
  ['pending', 'Waiting for the desk device'],
  ['delivered', 'Tap to acknowledge'],
  ['snooze', 'snoozed for ten minutes'],
  ['acknowledge', 'acknowledged for this sitting episode'],
])('shows personal sitting time and %s feedback', async (reminder, feedback) => {
  const desks = [{...data, status:'seated', claimed_by_me:true, sitting:{seconds:125, reminder}}]
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:desks, monitoring:'online'})
  vi.spyOn(api, 'api').mockResolvedValue({items:[], sit_mm:720, stand_mm:1150, sit_limit_min:45})
  await act(async () => root.render(<Dashboard session={{role:'employee'}} />))
  expect(host.querySelector('[aria-label="Desk movement"]')).not.toBeNull()
  const timer = host.querySelector('[aria-label="Sitting timer"]')
  expect(timer.textContent).toContain('Sitting for')
  expect(timer.textContent).toContain('2 min 5 s')
  expect(timer.textContent).toContain(feedback)
})

it('submits exactly the checked floor desks and supports selecting and clearing all', async () => {
  const desks = ['a','b','c','d'].map((id, x) => ({...data, x, desk_id:id, name:'Desk '+id}))
  vi.spyOn(api, 'fetchDesks').mockResolvedValue({items:desks, monitoring:'online'})
  vi.spyOn(api, 'fetchErrors').mockResolvedValue([])
  const calls = vi.spyOn(api, 'api').mockImplementation(async path =>
    path === 'group-moves' || path === 'cleaning-runs/demo' ? {run_id:'demo',desks:[]} : {items:[]})
  await act(async () => root.render(<Dashboard session={{role:'manager'}} />))
  expect(host.querySelector('[aria-label="Desk movement"]')).toBeNull()
  const boxes = host.querySelectorAll('.desk-check')
  const panel = host.querySelector('[aria-label="Manager group controls"]')
  const all = panel.querySelector('input[type=checkbox]')
  expect(panel.querySelector('button').disabled).toBe(true)
  act(() => {boxes[1].click(); boxes[3].click()})
  expect(all.indeterminate).toBe(true)
  await act(async () => panel.querySelector('form').dispatchEvent(new Event('submit', {bubbles:true,cancelable:true})))
  expect(calls).toHaveBeenCalledWith('group-moves', expect.objectContaining({
    body:expect.objectContaining({scope:{desk_ids:['b','d']}})
  }))
  act(() => all.click())
  expect([...boxes].every(box => box.checked)).toBe(true)
  act(() => all.click())
  expect(panel.querySelector('button').disabled).toBe(true)
})

it('explains how to restore movement authority after another login', async () => {
  vi.spyOn(api, 'api').mockRejectedValue(Object.assign(new Error('Active user changed'),
    {status: 409, code: 'active_user_changed'}))
  await act(async () => root.render(<GroupMovement desks={[data]} groupIds={['a']}
    setGroupIds={vi.fn()} token="csrf" onRun={vi.fn()} />))
  await act(async () => host.querySelector('form').dispatchEvent(new Event('submit',
    {bubbles: true, cancelable: true})))
  expect(host.querySelector('[role="alert"]').textContent).toContain('Sign out and sign in again')
})
