import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { match, overview } from '../../test/data'
import { ADMIN, fail, JUDGE, mockApi, renderAt } from '../../test/utils'
import { REFUSED_MESSAGE_MS, untilStart } from '../Judge'

// the server's clock: by default well after the 10:00 AM (15:00 UTC) test game
const board = (current = match(), extra = [match({ id: 2, code: 'G002' })], more: { now?: string; waiting?: string | null; sabha?: boolean } = {}) => ({
  court: 1,
  fixed: true,
  now: '2026-12-12T23:00:00Z',
  waiting: null,
  current,
  matches: [current, ...extra],
  ...more,
})

describe('judge screen', () => {
  it('needs a staff login', async () => {
    mockApi({})
    renderAt('/judge')
    expect(await screen.findByRole('heading', { name: 'Staff login' })).toBeInTheDocument()
  })

  it('starts a game, counts points and sends the final score', async () => {
    const { calls } = mockApi({
      'GET /judge/matches?court=1': board(),
      'POST /judge/matches/1/start': match({ status: 'in_progress' }),
      'POST /judge/matches/1/score': match({ status: 'in_progress' }),
      'POST /judge/matches/1/finish': match({ status: 'completed' }),
    })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    expect(await screen.findByRole('heading', { name: 'Court 1' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Later on this court' })).toHaveTextContent('#1 Net Ninjas vs #2 Dink Squad')
    await user.click(await screen.findByRole('button', { name: 'Start game' }))
    expect(screen.getByLabelText('Time left')).toHaveTextContent(/^1[12]:/)
    const point = screen.getByRole('button', { name: 'Point to #1 Net Ninjas' })
    const final = screen.getByRole('button', { name: 'Final: reached 11' })
    expect(final).toBeDisabled()
    for (let i = 0; i < 12; i++) if (!(point as HTMLButtonElement).disabled) await user.click(point)
    expect(screen.getByLabelText('#1 Net Ninjas score')).toHaveTextContent('11')
    expect(point).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Point to #2 Dink Squad' }))
    await user.click(screen.getByRole('button', { name: 'Take a point from #2 Dink Squad' }))
    await user.click(screen.getByRole('button', { name: 'Point to #2 Dink Squad' }))
    await user.click(final)
    expect(await screen.findByText(/Result sent/)).toBeInTheDocument()
    await waitFor(() => expect(calls.filter((c) => c.path === '/judge/matches/1/finish')).toHaveLength(1))
    const finish = calls.find((c) => c.path === '/judge/matches/1/finish')
    expect(finish?.body).toEqual({ score_a: 11, score_b: 1, end_reason: 'reached_11' })
    expect(calls.filter((c) => c.path === '/judge/matches?court=1').length).toBeGreaterThan(1) // reloaded
  })

  it('settles a tie at the clock with sudden death', async () => {
    const { sent } = mockApi({
      'GET /judge/matches?court=1': board(match({ status: 'in_progress', started_at: new Date(Date.now() - 800_000).toISOString(), score_a: 7, score_b: 7 })),
      'POST /judge/matches/1/finish': match({ status: 'completed' }),
    })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    expect(await screen.findByLabelText('Time left')).toHaveTextContent('Time!')
    await user.click(screen.getByRole('button', { name: 'Clock ended' }))
    await user.click(screen.getByRole('button', { name: 'Back' }))
    await user.click(screen.getByRole('button', { name: 'Clock ended' }))
    await user.click(screen.getByRole('button', { name: '#2 Dink Squad' }))
    await waitFor(() => expect(sent('POST', '/judge/matches/1/finish')[0]?.body).toEqual({
      score_a: 7, score_b: 7, end_reason: 'clock_lead', sudden_death_winner: 'b',
    }))
  })

  it('ends on the clock with a leader, or by forfeit', async () => {
    const { sent } = mockApi({
      'GET /judge/matches?court=1': board(match({ status: 'in_progress', started_at: new Date().toISOString(), score_a: 9, score_b: 4 })),
      'POST /judge/matches/1/finish': match({ status: 'completed' }),
    })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    await user.click(await screen.findByRole('button', { name: 'Clock ended' }))
    await waitFor(() => expect(sent('POST', '/judge/matches/1/finish')[0]?.body).toMatchObject({ end_reason: 'clock_lead' }))
  })

  it('records a forfeit before the game starts', async () => {
    const { sent } = mockApi({
      'GET /judge/matches?court=1': board(),
      'POST /judge/matches/1/forfeit': match({ status: 'completed' }),
    })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    await user.click(await screen.findByRole('button', { name: 'Forfeit…' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    await user.click(screen.getByRole('button', { name: 'Forfeit…' }))
    await user.click(screen.getByRole('button', { name: '#2 Dink Squad wins' }))
    await waitFor(() => expect(sent('POST', '/judge/matches/1/forfeit')[0]?.body).toEqual({ winner: 'b' }))
  })

  it('keeps scores while offline and says so', async () => {
    mockApi({ 'GET /judge/matches?court=1': board(match({ status: 'in_progress', started_at: new Date().toISOString(), score_a: 0, score_b: 0 })) })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    const point = await screen.findByRole('button', { name: 'Point to #1 Net Ninjas' })
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')))
    await user.click(point)
    expect(await screen.findByText('1 update(s) waiting to send')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('No connection')
    mockApi({ 'GET /judge/matches?court=1': board(), 'POST /judge/matches/1/score': match() })
    await act(async () => {
      window.dispatchEvent(new Event('online'))
    })
    await waitFor(() => expect(screen.queryByText(/waiting to send/)).not.toBeInTheDocument())
  })

  it('waits for the game time, counting down by the server clock', async () => {
    mockApi({ 'GET /judge/matches?court=1': board(match(), [], { now: '2026-12-12T14:55:00Z' }) })
    renderAt('/judge', JUDGE)
    const start = await screen.findByRole('button', { name: 'Start at 10:00 AM' })
    expect(start).toBeDisabled()
    expect(screen.getByRole('timer', { name: 'Time until this game starts' })).toHaveTextContent(/Starts in (5:00|4:5\d)/)
    expect(screen.queryByRole('button', { name: 'Start early (admin)' })).not.toBeInTheDocument()
  })

  it('follows the mock clock during a mock run', async () => {
    const now = new Date().toISOString()
    // the mock clock reads 10:00:30 AM, just past the game's 10:00 AM, though it is weeks early
    const mock_clock = { started_at: now, day_start: '2026-12-12T15:00:30Z', speed: 30 }
    mockApi({
      'GET /public/overview': overview({ tournament: { ...overview().tournament, mock_clock } }),
      'GET /judge/matches?court=1': board(match(), [], { now }),
    })
    renderAt('/judge', JUDGE)
    expect(await screen.findByRole('button', { name: 'Start game' })).toBeEnabled()
    expect(screen.getByTitle('Mock tournament time (30x speed)')).toHaveTextContent(/Mock\s*10:0\d\s*AM/)
  })

  it('lets only an admin start a game early', async () => {
    const { sent } = mockApi({
      'GET /judge/matches?court=1': board(match(), [], { now: '2026-12-12T12:45:00Z' }),
      'POST /judge/matches/1/start': match({ status: 'in_progress' }),
    })
    const user = userEvent.setup()
    renderAt('/judge?court=1', ADMIN)
    expect(await screen.findByRole('timer')).toHaveTextContent('Starts in 2h 15m')
    await user.click(screen.getByRole('button', { name: 'Start early (admin)' }))
    expect(await screen.findByLabelText('Time left')).toBeInTheDocument()
    await waitFor(() => expect(sent('POST', '/judge/matches/1/start')[0]?.body).toEqual({ early: true }))
  })

  it('holds the game while a team is still playing on another court', async () => {
    mockApi({ 'GET /judge/matches?court=1': board(match(), [], { waiting: 'Dink Squad is still playing on court 4' }) })
    renderAt('/judge', JUDGE)
    expect(await screen.findByRole('status')).toHaveTextContent('Dink Squad is still playing on court 4')
    expect(screen.getByRole('button', { name: 'Start game' })).toBeDisabled()
  })

  it('counts down to the game and says which team is still playing elsewhere', async () => {
    mockApi({
      'GET /judge/matches?court=1': board(match(), [], { now: '2026-12-12T14:55:00Z', waiting: 'Dink Squad is still playing on court 4' }),
    })
    renderAt('/judge', JUDGE)
    expect(await screen.findByRole('timer')).toHaveTextContent(/Starts in [45]:\d\d/)
    expect(screen.getByRole('status')).toHaveTextContent('Dink Squad is still playing on court 4')
    expect(screen.getByRole('button', { name: 'Start at 10:00 AM' })).toBeDisabled()
  })

  it('holds a game that would run into Sabha; an admin may start it anyway', async () => {
    const held = 'Sabha starts at 3:30 PM: play this game after Sabha, from 4:30 PM'
    const later = match({ id: 2, code: 'G002', scheduled_at: '2026-12-12T15:17:00+00:00', expected_at: '2026-12-12T21:30:00+00:00' })
    mockApi({ 'GET /judge/matches?court=1': board(match(), [later], { waiting: held, sabha: true }) })
    renderAt('/judge', JUDGE)
    expect(await screen.findByRole('status')).toHaveTextContent(held)
    expect(screen.getByRole('button', { name: 'Start game' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Start anyway (admin)' })).not.toBeInTheDocument()
    // the later games on the court show when they can now be expected to start
    expect(screen.getByRole('region', { name: 'Later on this court' })).toHaveTextContent('now about 4:30 PM')
    const { sent } = mockApi({
      'GET /judge/matches?court=1': board(match(), [], { waiting: held, sabha: true }),
      'POST /judge/matches/1/start': match({ status: 'in_progress' }),
    })
    const user = userEvent.setup()
    renderAt('/judge?court=1', ADMIN)
    await user.click(await screen.findByRole('button', { name: 'Start anyway (admin)' }))
    await waitFor(() => expect(sent('POST', '/judge/matches/1/start')[0]?.body).toEqual({ early: true }))
  })

  it('puts the Start button back when the server refuses the start', async () => {
    mockApi({
      'GET /judge/matches?court=1': board(),
      'POST /judge/matches/1/start': fail(409, 'Net Ninjas is still playing on court 4'),
    })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    await user.click(await screen.findByRole('button', { name: 'Start game' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('G001: Net Ninjas is still playing on court 4')
    expect(await screen.findByRole('button', { name: 'Start game' })).toBeEnabled()
    expect(screen.queryByLabelText('Time left')).not.toBeInTheDocument()
  })

  it('lets a refused action\'s message go after a few seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      mockApi({
        'GET /judge/matches?court=1': board(),
        'POST /judge/matches/1/start': fail(409, 'This game is already final. Ask an admin to correct it.'),
      })
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      renderAt('/judge', JUDGE)
      await user.click(await screen.findByRole('button', { name: 'Start game' }))
      expect(await screen.findByRole('alert')).toHaveTextContent('G001: This game is already final')
      act(() => {
        vi.advanceTimersByTime(REFUSED_MESSAGE_MS + 100)
      })
      await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
    } finally {
      vi.useRealTimers()
    }
  })

  it('gives each team one 30-second timeout', async () => {
    const playing = match({ status: 'in_progress', started_at: '2026-12-12T22:55:00Z', score_a: 3, score_b: 2 })
    const { sent } = mockApi({
      'GET /judge/matches?court=1': board(playing, [], { now: '2026-12-12T23:00:00Z' }),
      'POST /judge/matches/1/timeout': { ...playing, paused_at: '2026-12-12T23:00:00Z', timeout_by: 'a', timeouts: ['a'] },
      'POST /judge/matches/1/resume': { ...playing, paused_seconds: 10, timeouts: ['a'] },
    })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    const timer = await screen.findByLabelText('Time left')
    expect(timer).toHaveTextContent(/^[67]:\d\d$/)
    const buttons = screen.getAllByRole('button', { name: /^Timeout: / })
    expect(buttons).toHaveLength(2)
    await user.click(buttons[0])
    expect(timer).toHaveTextContent(/Timeout 0:[23]\d/)
    expect(screen.getByRole('status')).toHaveTextContent(/^Timeout: .+\. The timer runs again after 30 seconds\.$/)
    await waitFor(() => expect(sent('POST', '/judge/matches/1/timeout')[0]?.body).toEqual({ team: 'a' }))
    await user.click(screen.getByRole('button', { name: 'Resume now' }))
    expect(timer).not.toHaveTextContent('Timeout')
    await waitFor(() => expect(sent('POST', '/judge/matches/1/resume')).toHaveLength(1))
    // one each: the first team's is used, the other team's is still there
    expect(screen.getAllByRole('button', { name: /^Timeout: / })).toHaveLength(1)
    expect(screen.getByText(/: timeout used$/)).toBeInTheDocument()
  })

  it('shows a timeout called on another phone, and runs again after 30 seconds', async () => {
    const started = { status: 'in_progress' as const, started_at: '2026-12-12T22:55:00Z' }
    const now = '2026-12-12T23:00:00Z'
    mockApi({
      'GET /judge/matches?court=1': board(match({ ...started, paused_at: '2026-12-12T22:59:50Z', timeout_by: 'a', timeouts: ['a'] }), [], { now }),
    })
    renderAt('/judge', JUDGE)
    // 12:00 - (5:00 played - 0:10 of timeout) = 7:10, with 0:20 of the timeout left
    expect(await screen.findByLabelText('Time left')).toHaveTextContent(/^7:1\dTimeout 0:[12]\d$/)
    expect(screen.getByRole('button', { name: 'Resume now' })).toBeInTheDocument()
  })

  it('treats a timeout older than 30 seconds as over', async () => {
    const over = match({ status: 'in_progress', started_at: '2026-12-12T22:55:00Z', paused_at: '2026-12-12T22:59:15Z', timeout_by: 'a', timeouts: ['a'] })
    mockApi({ 'GET /judge/matches?court=1': board(over, [], { now: '2026-12-12T23:00:00Z' }) })
    renderAt('/judge', JUDGE)
    // only 30 of its 45 seconds count: 12:00 - (5:00 - 0:30) = 7:30, running
    expect(await screen.findByLabelText('Time left')).toHaveTextContent(/^7:[23]\d$/)
    expect(screen.queryByRole('button', { name: 'Resume now' })).not.toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /^Timeout: / })).toHaveLength(1)
  })

  it('stops the clock for an injury for as long as it takes', async () => {
    const playing = match({ status: 'in_progress', started_at: '2026-12-12T22:55:00Z' })
    const { sent } = mockApi({
      'GET /judge/matches?court=1': board(playing, [], { now: '2026-12-12T23:00:00Z' }),
      'POST /judge/matches/1/stop': { ...playing, stopped_at: '2026-12-12T23:00:00Z' },
      'POST /judge/matches/1/resume': { ...playing, paused_seconds: 60 },
    })
    const user = userEvent.setup()
    renderAt('/judge', JUDGE)
    await user.click(await screen.findByRole('button', { name: 'Stop clock (injury)' }))
    expect(screen.getByLabelText('Time left')).toHaveTextContent('Stopped')
    expect(screen.getByRole('status')).toHaveTextContent("The clock is stopped (not a team's timeout)")
    expect(screen.queryByRole('button', { name: /^Timeout: / })).not.toBeInTheDocument()
    await waitFor(() => expect(sent('POST', '/judge/matches/1/stop')).toHaveLength(1))
    await user.click(screen.getByRole('button', { name: 'Resume game' }))
    expect(screen.getByLabelText('Time left')).not.toHaveTextContent('Stopped')
    await waitFor(() => expect(sent('POST', '/judge/matches/1/resume')).toHaveLength(1))
    expect(screen.getAllByRole('button', { name: /^Timeout: / })).toHaveLength(2) // nobody's timeout used
  })

  it('shows a clock stopped on another phone, standing still', async () => {
    const stopped = match({ status: 'in_progress', started_at: '2026-12-12T22:55:00Z', stopped_at: '2026-12-12T22:58:00Z' })
    mockApi({ 'GET /judge/matches?court=1': board(stopped, [], { now: '2026-12-12T23:00:00Z' }) })
    renderAt('/judge', JUDGE)
    // 3:00 played before the stop: 9:00 left, standing still
    expect(await screen.findByLabelText('Time left')).toHaveTextContent(/^9:0\dStopped$/)
    expect(screen.getByRole('button', { name: 'Resume game' })).toBeInTheDocument()
  })

  it('formats the wait before a game', () => {
    expect(untilStart(65)).toBe('1:05')
    expect(untilStart(3 * 3600 + 120)).toBe('3h 2m')
  })

  it('lets a floating judge or admin pick a court', async () => {
    mockApi({
      'GET /judge/matches': { court: null, current: null, matches: [] },
      'GET /judge/matches?court=4': { court: 4, current: null, matches: [] },
    })
    const user = userEvent.setup()
    renderAt('/judge', ADMIN)
    expect(await screen.findByText(/No game is ready/)).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Court'), '4')
    expect(await screen.findByRole('heading', { name: 'Court 4' })).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Court'), '')
    expect(await screen.findByRole('heading', { name: 'Judge' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Log out' }))
    expect(await screen.findByRole('heading', { name: 'Staff login' })).toBeInTheDocument()
  })
})
