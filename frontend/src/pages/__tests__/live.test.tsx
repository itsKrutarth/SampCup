import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { match, overview, team } from '../../test/data'
import { mockApi, renderAt } from '../../test/utils'
import { firstNames, shownCourts, timeLeft } from '../Live'

const ago = (seconds: number) => new Date(Date.now() - seconds * 1000).toISOString()
const soon = (seconds: number) => new Date(Date.now() + seconds * 1000).toISOString()

describe('live TV board', () => {
  it('shows every court: live scores with the game clock, and the next game on idle courts', async () => {
    const live = match({ id: 5, code: 'G014', court: 1, status: 'in_progress', score_a: 7, score_b: 4, started_at: ago(300) })
    const timeout = match({
      id: 6,
      code: 'G015',
      court: 2,
      group: 'B',
      round: 'Group B',
      status: 'in_progress',
      team_a: team(3, 'Smash Bros'),
      team_b: team(4, 'Kitchen Kings'),
      score_a: 2,
      score_b: 2,
      started_at: ago(120),
      paused_at: ago(10),
      timeout_by: 'b',
      timeouts: ['b'],
    })
    const stopped = match({
      id: 7,
      code: 'G016',
      court: 3,
      status: 'in_progress',
      score_a: 0,
      score_b: 1,
      started_at: ago(60),
      stopped_at: ago(5),
    })
    const next = match({ id: 8, code: 'G017', court: 4, scheduled_at: soon(240) })
    const late = match({ id: 9, code: 'G018', court: 5, scheduled_at: ago(300), expected_at: soon(120) })
    const afterLive = match({
      id: 10,
      code: 'G024',
      court: 1,
      scheduled_at: soon(600),
      team_a: team(5, 'Lob Stars'),
      team_b: team(6, 'Drop Shots'),
    })
    const crew = (id: number, name: string, first: string, second: string) => ({
      ...team(id, name),
      center: 'North',
      status: 'active' as const,
      lunch_start: null,
      players: [
        { id: id * 10, name: `${first} Patel`, first_name: first },
        { id: id * 10 + 1, name: `${second} Shah`, first_name: second },
      ],
    })
    mockApi({
      'GET /public/teams': [crew(1, 'Net Ninjas', 'Aarav', 'Jay Kumar'), crew(2, 'Dink Squad', 'Dev', 'Neel')],
      'GET /public/overview': overview({
        phase: 'group_play',
        announcements: [{ id: 1, title: 'Lunch for Group B', body: 'Main hall', active: true, created_at: '' }],
        live: [live, timeout, stopped],
        upcoming: [next, late, afterLive],
        courts: [
          { court: 1, match: live },
          { court: 2, match: timeout },
          { court: 3, match: stopped },
          { court: 4, match: next },
          { court: 5, match: late },
        ],
      }),
    })
    renderAt('/live')

    const one = await screen.findByRole('region', { name: 'Court 1' })
    expect(within(one).getByText('Live')).toBeInTheDocument()
    expect(within(one).getByText('Group A · G014')).toBeInTheDocument()
    expect(within(one).getByText('Net Ninjas')).toBeInTheDocument()
    // the players by first name under each team (a two-word first name stays whole)
    expect(await within(one).findByText('Aarav & Jay Kumar')).toBeInTheDocument()
    expect(within(one).getByText('Dev & Neel')).toBeInTheDocument()
    expect(within(one).getByText('7')).toBeInTheDocument()
    expect(within(one).getByText('4')).toBeInTheDocument()
    expect(within(one).getByLabelText('Time left')).toHaveTextContent(/^[67]:\d\d$/)
    expect(within(one).getByText(/Next here .* Lob Stars v Drop Shots/)).toBeInTheDocument()

    const two = screen.getByRole('region', { name: 'Court 2' })
    expect(within(two).getByText(/Timeout · Kitchen Kings 0:2\d/)).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'Court 3' })).getByText('Clock stopped')).toBeInTheDocument()

    const four = screen.getByRole('region', { name: 'Court 4' })
    expect(within(four).getByText('Next')).toBeInTheDocument()
    expect(within(four).getByText('Aarav & Jay Kumar')).toBeInTheDocument() // the next game too
    expect(within(four).getByText(/Starts in [34]:\d\d/)).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'Court 5' })).getByText(/Running late · about/)).toBeInTheDocument()

    // more than four busy courts: all nine keep their places, the rest marked free
    expect(within(screen.getByRole('region', { name: 'Court 9' })).getByText('No more games on this court')).toBeInTheDocument()
    expect(screen.getByText('3 courts live')).toBeInTheDocument()
    expect(screen.getByText('Group play')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Lunch for Group B')
    // a TV page: no site navigation
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
  })

  it('shows only the busy courts, larger, near the end (the Final on court 1)', async () => {
    const final = match({
      id: 20,
      code: 'F-2',
      phase: 'knockout',
      group: null,
      round: 'Final game 2',
      court: 1,
      status: 'in_progress',
      score_a: 10,
      score_b: 9,
      started_at: ago(30),
    })
    mockApi({ 'GET /public/overview': overview({ phase: 'knockout', live: [final], courts: [{ court: 1, match: final }] }) })
    renderAt('/live')
    const one = await screen.findByRole('region', { name: 'Court 1' })
    expect(within(one).getByText('Final game 2 · F-2')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Court 2' })).not.toBeInTheDocument()
    expect(screen.getByText('1 court live')).toBeInTheDocument()
  })

  it('shows teams still to be decided by where they come from', async () => {
    const r16 = match({
      id: 30,
      code: 'R16-1',
      phase: 'knockout',
      group: null,
      round: 'Round of 16',
      team_a: null,
      team_b: null,
      source_a: 'Group A 1st',
      source_b: 'Group B 4th',
      scheduled_at: soon(3000),
    })
    mockApi({ 'GET /public/overview': overview({ phase: 'group_play', courts: [{ court: 1, match: r16 }] }) })
    renderAt('/live')
    const one = await screen.findByRole('region', { name: 'Court 1' })
    expect(within(one).getByText('Group A 1st')).toBeInTheDocument()
    expect(within(one).getByText('Group B 4th')).toBeInTheDocument()
    expect(screen.queryByText(/courts? live/)).not.toBeInTheDocument()
  })

  it('counts down to the first serve before there is a schedule', async () => {
    mockApi({ 'GET /public/overview': overview({ tournament: { ...overview().tournament, event_date: '2099-12-12' } }) })
    renderAt('/live')
    expect(await screen.findByText(/appear here when the games begin/)).toBeInTheDocument()
    expect(screen.getByRole('timer', { name: 'Countdown to the first serve' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Court 1' })).not.toBeInTheDocument()
    expect(screen.getByText('Follow every court on your phone at sampcup.com')).toBeInTheDocument()
  })

  it('crowns the champion at the end', async () => {
    mockApi({ 'GET /public/overview': overview({ phase: 'finished', champion: team(1, 'Net Ninjas') }) })
    renderAt('/live')
    const hero = await screen.findByRole('region', { name: 'Champions' })
    expect(within(hero).getByText('Net Ninjas')).toBeInTheDocument()
    expect(screen.getByText('Final result')).toBeInTheDocument()
  })
})

describe('live board helpers', () => {
  const start = Date.parse('2026-12-06T15:00:00Z')
  const at = (seconds: number) => start + seconds * 1000

  it('runs the 12-minute clock like the referee timer', () => {
    const m = match({ status: 'in_progress', started_at: new Date(start).toISOString() })
    expect(timeLeft(m, at(0))).toBe(720)
    expect(timeLeft(m, at(300))).toBe(420)
    // a finished 30-second timeout and a running one (counted at most 30 seconds)
    const paused = { ...m, paused_seconds: 30, paused_at: new Date(at(400)).toISOString() }
    expect(timeLeft(paused, at(410))).toBe(720 - 410 + 30 + 10)
    expect(timeLeft(paused, at(500))).toBe(720 - 500 + 30 + 30)
    // the referee's injury stop holds the clock for as long as it lasts
    const stopped = { ...m, stopped_at: new Date(at(100)).toISOString() }
    expect(timeLeft(stopped, at(400))).toBe(620)
  })

  it('names each team by its players first names', () => {
    const players = [
      { id: 1, name: 'Aarav Patel', first_name: 'Aarav' },
      { id: 2, name: 'Dev Shah' }, // an older server without first_name: the first word
    ]
    const names = firstNames([{ ...team(1), center: 'North', status: 'active', lunch_start: null, players }])
    expect(names.get(1)).toBe('Aarav & Dev')
    expect(firstNames(undefined).size).toBe(0)
  })

  it('keeps all nine courts in place while most are busy', () => {
    expect(shownCourts([1, 2, 3, 4, 5])).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9])
    expect(shownCourts([1, 2, 3, 4])).toEqual([1, 2, 3, 4])
    expect(shownCourts([1])).toEqual([1])
  })
})
