import { Clock3, Flag, Hand, Hourglass, LogOut, Minus, OctagonPause, Play, Plus, Timer as TimerIcon, Wifi, WifiOff } from 'lucide-react'
import { useContext, useEffect, useState, useSyncExternalStore, type CSSProperties } from 'react'
import { Navigate, useSearchParams } from 'react-router'

import { teamLabel } from '../components/MatchCard'
import Status from '../components/Status'
import { useAuth } from '../lib/auth'
import { MockClockContext, useNow, venueNow } from '../lib/clock'
import { clock, time } from '../lib/format'
import { useApi } from '../lib/live'
import { judgeQueue, type Action } from '../lib/queue'
import type { Match } from '../lib/types'

const GAME_SECONDS = 12 * 60
export const REFUSED_MESSAGE_MS = 8000

type Board = {
  court: number | null
  /** The judge's own court as an admin set it now (it may have changed since they logged in). */
  fixed?: boolean
  now: string
  current: Match | null
  waiting: string | null
  sabha?: boolean
  matches: Match[]
}

/** "4:05" under an hour, else "2h 15m". */
export function untilStart(seconds: number): string {
  if (seconds < 3600) return clock(seconds)
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`
}

type Send = (action: Action, body?: Record<string, unknown>) => void

// each team's one timeout a game: the game timer stops for 30 seconds at most (owner, 2026-11-29)
export const TIMEOUT_MS = 30_000

type TimerProps = { startedAt: number; now: number; pausedAt: number | null; pausedMs: number; stoppedAt: number | null }

/**
 * The 12-minute game timer. It stands still during a team's timeout (and runs again after 30
 * seconds) and while the referee has stopped the clock (an injury, for as long as it takes).
 */
function Timer({ startedAt, now, pausedAt, pausedMs, stoppedAt }: TimerProps) {
  const out = pausedAt === null ? 0 : Math.min(TIMEOUT_MS, Math.max(0, now - pausedAt))
  const stopped = stoppedAt === null ? 0 : Math.max(0, now - stoppedAt)
  const left = GAME_SECONDS - (now - startedAt - pausedMs - out - stopped) / 1000
  const share = Math.max(0, left / GAME_SECONDS)
  const timeout = pausedAt !== null && out < TIMEOUT_MS
  const state = left <= 0 ? 'timer done' : timeout || stoppedAt !== null ? 'timer paused' : 'timer'
  return (
    <p className={state} aria-label="Time left" style={{ '--left': share } as CSSProperties}>
      {left > 0 ? clock(left) : 'Time!'}
      {stoppedAt !== null && left > 0 && <small>Stopped</small>}
      {timeout && stoppedAt === null && left > 0 && <small>Timeout {clock((TIMEOUT_MS - out) / 1000)}</small>}
    </p>
  )
}

type CardProps = {
  match: Match
  send: Send
  /** Why the game can't start yet, apart from its time (a team still on another court). */
  waiting?: string | null
  /** Server clock minus this phone's clock (ms), so the countdown matches the server. */
  offset?: number
  /** Admins may start a game before its time. */
  canStartEarly?: boolean
  /** Held for Sabha: it is played after Sabha, unless an admin starts it anyway. */
  sabha?: boolean
}

export function ScoreCard({ match, send, waiting = null, offset = 0, canStartEarly = false, sabha = false }: CardProps) {
  // the server's time; during a mock run, its fast clock (game times are stored on it too)
  const mock = useContext(MockClockContext)
  const now = venueNow(useNow() + offset, mock)
  const [scores, setScores] = useState<[number, number]>([match.score_a ?? 0, match.score_b ?? 0])
  const [startedAt, setStartedAt] = useState<number | null>(
    match.started_at ? Date.parse(match.started_at) : null,
  )
  const [step, setStep] = useState<'play' | 'sudden' | 'forfeit' | 'sent'>('play')
  // each team's one 30-second timeout stops the timer; the server keeps it too (not game time)
  const [pausedAt, setPausedAt] = useState<number | null>(match.paused_at ? Date.parse(match.paused_at) : null)
  const [pausedMs, setPausedMs] = useState((match.paused_seconds ?? 0) * 1000)
  const [used, setUsed] = useState<('a' | 'b')[]>(match.timeouts ?? [])
  const [timeoutBy, setTimeoutBy] = useState<'a' | 'b' | null>(match.timeout_by ?? null)
  const [stoppedAt, setStoppedAt] = useState<number | null>(match.stopped_at ? Date.parse(match.stopped_at) : null)
  const inTimeout = pausedAt !== null && now - pausedAt < TIMEOUT_MS
  const endTimeout = () => {
    if (pausedAt !== null) setPausedMs((ms) => ms + Math.min(TIMEOUT_MS, Math.max(0, now - pausedAt)))
    setPausedAt(null)
    setTimeoutBy(null)
  }
  const callTimeout = (side: 'a' | 'b') => {
    endTimeout() // the other team's, if its 30 seconds are over
    setPausedAt(now)
    setTimeoutBy(side)
    setUsed((sides) => [...sides, side])
    send('timeout', { team: side })
  }
  // an injury: the referee stops the clock for as long as it takes (not a team's timeout)
  const stop = () => {
    endTimeout()
    setStoppedAt(now)
    send('stop')
  }
  const resume = () => {
    if (stoppedAt !== null) setPausedMs((ms) => ms + Math.max(0, now - stoppedAt))
    setStoppedAt(null)
    endTimeout()
    send('resume')
  }
  const [a, b] = scores
  const names = [teamLabel(match.team_a, match.source_a), teamLabel(match.team_b, match.source_b)]

  const change = (side: 0 | 1, delta: number) => {
    const next: [number, number] = [a, b]
    next[side] = Math.min(11, Math.max(0, next[side] + delta))
    setScores(next)
    send('score', { score_a: next[0], score_b: next[1] })
  }
  const finish = (end_reason: string, extra: Record<string, unknown> = {}) => {
    send('finish', { score_a: a, score_b: b, end_reason, ...extra })
    setStep('sent')
  }

  if (step === 'sent') return <p role="status" className="success">Result sent. The next game loads when it is confirmed.</p>
  if (startedAt === null) {
    // games start at their time, never as soon as the court is free
    const wait = Math.ceil((Date.parse(match.scheduled_at) - now) / 1000)
    const early = wait > 0
    const begin = (body?: Record<string, unknown>) => {
      setStartedAt(now)
      send('start', body)
    }
    return (
      <section className="scorecard" aria-label="Current game">
        <h2>
          {match.round} · {time(match.scheduled_at)}
        </h2>
        <p className="versus">
          {names[0]} <span>vs</span> {names[1]}
        </p>
        {/* the countdown to the game's time, and why it can't start yet (a team still on another court) */}
        {early && (
          <p className="countdown-start" role="timer" aria-label="Time until this game starts">
            <Clock3 size={18} /> Starts in <strong>{untilStart(wait)}</strong>
          </p>
        )}
        {waiting && (
          <p role="status" className="warning">
            <Hourglass size={18} /> {waiting}
          </p>
        )}
        <button
          type="button"
          className="big"
          style={{ width: '100%' }}
          disabled={Boolean(waiting) || early}
          onClick={() => begin()}
        >
          <Play size={26} />
          {early ? `Start at ${time(match.scheduled_at)}` : 'Start game'}
        </button>
        {canStartEarly && early && !waiting && (
          <button type="button" className="secondary" onClick={() => begin({ early: true })}>
            Start early (admin)
          </button>
        )}
        {canStartEarly && sabha && (
          <button type="button" className="secondary" onClick={() => begin({ early: true })}>
            Start anyway (admin)
          </button>
        )}
        <ForfeitButtons names={names} send={send} onDone={() => setStep('sent')} />
      </section>
    )
  }
  return (
    <section className="scorecard" aria-label="Current game">
      <h2>{match.round}</h2>
      <Timer startedAt={startedAt} now={now} pausedAt={pausedAt} pausedMs={pausedMs} stoppedAt={stoppedAt} />
      {stoppedAt !== null ? (
        <div className="timeouts">
          <p role="status">The clock is stopped (not a team&apos;s timeout). Resume when play restarts.</p>
          <button type="button" className="timer-button" onClick={resume}>
            <Play size={18} />
            Resume game
          </button>
        </div>
      ) : inTimeout ? (
        <div className="timeouts">
          <p role="status">Timeout: {names[timeoutBy === 'b' ? 1 : 0]}. The timer runs again after 30 seconds.</p>
          <button type="button" className="timer-button" onClick={resume}>
            <Play size={18} />
            Resume now
          </button>
        </div>
      ) : (
        <div className="timeouts toolbar">
          {(['a', 'b'] as const).map((side, i) =>
            used.includes(side) ? (
              <span key={side} className="muted">
                {names[i]}: timeout used
              </span>
            ) : (
              <button key={side} type="button" className="secondary" onClick={() => callTimeout(side)}>
                <Hand size={18} />
                Timeout: {names[i]}
              </button>
            ),
          )}
        </div>
      )}
      {stoppedAt === null && (
        <button type="button" className="link danger stop-clock" onClick={stop}>
          <OctagonPause size={16} />
          Stop clock (injury)
        </button>
      )}
      <div className="scores">
        {([0, 1] as const).map((side) => (
          <div key={side} className="team-score">
            <p>{names[side]}</p>
            <p className="big-score" aria-label={`${names[side]} score`}>
              {scores[side]}
            </p>
            <button type="button" className="big" aria-label={`Point to ${names[side]}`} onClick={() => change(side, 1)} disabled={scores[side] >= 11}>
              <Plus size={28} />1
            </button>
            <button type="button" className="secondary" aria-label={`Take a point from ${names[side]}`} onClick={() => change(side, -1)} disabled={scores[side] <= 0}>
              <Minus size={18} />1
            </button>
          </div>
        ))}
      </div>
      {step === 'sudden' ? (
        <div className="stack">
          <p>Tied when the clock ended. Who won the sudden-death point?</p>
          <button type="button" onClick={() => finish('clock_lead', { sudden_death_winner: 'a' })}>
            {names[0]}
          </button>
          <button type="button" onClick={() => finish('clock_lead', { sudden_death_winner: 'b' })}>
            {names[1]}
          </button>
          <button type="button" className="link" onClick={() => setStep('play')}>
            Back
          </button>
        </div>
      ) : (
        <div className="stack">
          <button type="button" disabled={Math.max(a, b) !== 11 || a === b} onClick={() => finish('reached_11')}>
            <Flag size={18} />
            Final: reached 11
          </button>
          <button type="button" className="secondary" onClick={() => (a === b ? setStep('sudden') : finish('clock_lead'))}>
            <TimerIcon size={18} />
            Clock ended
          </button>
          <ForfeitButtons names={names} send={send} onDone={() => setStep('sent')} />
        </div>
      )}
    </section>
  )
}

function ForfeitButtons({ names, send, onDone }: { names: string[]; send: Send; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  if (!open) {
    return (
      <button type="button" className="link" onClick={() => setOpen(true)}>
        Forfeit…
      </button>
    )
  }
  const pick = (winner: 'a' | 'b') => {
    send('forfeit', { winner })
    onDone()
  }
  return (
    <div className="stack">
      <p>Which team wins by forfeit (11-0)?</p>
      <button type="button" onClick={() => pick('a')}>{names[0]} wins</button>
      <button type="button" onClick={() => pick('b')}>{names[1]} wins</button>
      <button type="button" className="link" onClick={() => setOpen(false)}>Cancel</button>
    </div>
  )
}

export default function Judge() {
  const { auth, signIn, signOut } = useAuth()
  const [params, setParams] = useSearchParams()
  const token = auth?.kind === 'staff' ? auth.token : null
  const fixedCourt = auth?.role === 'judge' ? auth.court : null
  const court = fixedCourt ?? (Number(params.get('court')) || null)
  const path = court ? `/judge/matches?court=${court}` : '/judge/matches'
  const { data, receivedAt, loading, error, reload } = useApi<Board>(token ? path : null, token)
  const queue = useSyncExternalStore(judgeQueue.subscribe, judgeQueue.getState)
  // a refused start (say, a team still on another court) puts the Start button back
  const [refusedStarts, setRefusedStarts] = useState(0)

  useEffect(() => {
    judgeQueue.token = token
    judgeQueue.onSent = (match) => {
      if (match.status === 'completed' || match.status === 'cancelled') reload()
    }
    judgeQueue.onRefused = (item) => {
      if (item.action === 'start') setRefusedStarts((n) => n + 1)
      reload()
    }
    const retry = () => void judgeQueue.flush()
    retry()
    const id = setInterval(retry, 5000)
    window.addEventListener('online', retry)
    return () => {
      clearInterval(id)
      window.removeEventListener('online', retry)
      judgeQueue.onSent = null
      judgeQueue.onRefused = null
    }
  }, [token, reload])

  // an admin moved this judge to another court (Admin > Staff): follow the server's court
  useEffect(() => {
    if (!data || auth?.kind !== 'staff' || auth.role !== 'judge') return
    const assigned = data.fixed ? data.court : null
    if (assigned !== (auth.court ?? null)) signIn({ ...auth, court: assigned })
  }, [data, auth, signIn])

  // a refused action is about one game (say, one already finished on another screen): the
  // message names it and goes after a few seconds, so it never sits on the next game
  useEffect(() => {
    if (queue.refused === null) return
    const id = setTimeout(() => judgeQueue.dismiss(), REFUSED_MESSAGE_MS)
    return () => clearTimeout(id)
  }, [queue.refused, queue.error])

  if (!token) return <Navigate to="/staff" replace />
  if (auth?.mustChange) return <Navigate to="/staff/password" replace />
  if (auth?.role === 'volunteer') return <Navigate to="/guidelines" replace />
  const refusedCode = queue.refused === null ? undefined : data?.matches.find((m) => m.id === queue.refused)?.code
  const upcoming = data?.matches.filter((m) => m.status === 'scheduled' && m.id !== data.current?.id) ?? []
  return (
    <>
      <header className="judge-head">
        <h1>{court ? `Court ${court}` : 'Judge'}</h1>
        <span className="who">{auth?.name}</span>
        <span className={queue.offline ? 'tag live' : 'tag final'}>
          {queue.offline ? <WifiOff size={14} /> : <Wifi size={14} />}
          {queue.offline ? 'Offline' : 'Online'}
        </span>
        <button type="button" className="link" onClick={signOut}>
          <LogOut size={16} />
          Log out
        </button>
      </header>
      {!fixedCourt && (
        <label>
          Court
          <select
            value={court ?? ''}
            onChange={(e) => setParams(e.target.value ? { court: e.target.value } : {})}
          >
            <option value="">Choose a court</option>
            {Array.from({ length: 9 }, (_, i) => (
              <option key={i + 1}>{i + 1}</option>
            ))}
          </select>
        </label>
      )}
      {queue.pending > 0 && <p role="status" className="warning">{queue.pending} update(s) waiting to send</p>}
      {queue.error && (
        <p role="alert" className="error">
          {refusedCode ? `${refusedCode}: ` : ''}
          {queue.error}
        </p>
      )}
      <Status loading={loading} error={error} />
      {data && !data.current && <p>No game is ready on this court right now.</p>}
      {data?.current && (
        <ScoreCard
          key={`${data.current.id}-${refusedStarts}`}
          match={data.current}
          waiting={data.waiting}
          sabha={data.sabha}
          offset={receivedAt ? Date.parse(data.now) - receivedAt : 0}
          canStartEarly={auth?.role === 'admin'}
          send={(action, body) => void judgeQueue.push({ matchId: data.current!.id, action, body })}
        />
      )}
      {upcoming.length > 0 && (
        <section aria-label="Later on this court" className="card">
          <h2>Later on this court</h2>
          <ul className="plain">
            {upcoming.slice(0, 6).map((m) => (
              <li key={m.id}>
                {time(m.scheduled_at)}
                {m.expected_at && <strong className="warning-text"> (now about {time(m.expected_at)})</strong>} ·{' '}
                {teamLabel(m.team_a, m.source_a)} vs {teamLabel(m.team_b, m.source_b)}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}
