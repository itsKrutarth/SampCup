import { Maximize, Megaphone, Trophy, WifiOff } from 'lucide-react'
import { useEffect, useState, type CSSProperties } from 'react'

import Countdown from '../components/Countdown'
import Logo from '../components/Logo'
import { accent, TAGLINE } from '../lib/brand'
import { MockClockContext, useNow, venueNow } from '../lib/clock'
import { clock, dateLong, time } from '../lib/format'
import { useApi } from '../lib/live'
import type { Announcement, Match, Overview, TeamBrief, TeamOut } from '../lib/types'

// the same game clock as the referee's timer (Judge.tsx): 12 minutes, a 30-second timeout each
const GAME_SECONDS = 12 * 60
const TIMEOUT_MS = 30_000
const COURTS = Array.from({ length: 9 }, (_, i) => i + 1)
// the public overview is cached by CloudFront for 3 seconds, so this costs the server nothing extra
const REFRESH_MS = 3000
// no fresh answer for this long: say so on screen (the last scores stay up)
const STALE_MS = 20_000
const BANNER_MS = 8000
// players' names hardly change on the day: the team list once a minute is plenty
const TEAMS_MS = 60_000
const IDLE_MS = 3000

const PHASES: Record<Overview['phase'], string> = {
  registration: 'Coming soon',
  scheduled: 'Game day',
  group_play: 'Group play',
  knockout: 'Knockouts',
  finished: 'Final result',
}

/** Seconds left on a live game's clock, as the referee's timer shows it (paused time excluded). */
export function timeLeft(m: Match, now: number): number {
  if (!m.started_at) return GAME_SECONDS
  const pausedAt = m.paused_at ? Date.parse(m.paused_at) : null
  const out = pausedAt === null ? 0 : Math.min(TIMEOUT_MS, Math.max(0, now - pausedAt))
  const stopped = m.stopped_at ? Math.max(0, now - Date.parse(m.stopped_at)) : 0
  return GAME_SECONDS - (now - Date.parse(m.started_at) - (m.paused_seconds ?? 0) * 1000 - out - stopped) / 1000
}

/** Which courts get a tile: all nine while most are busy (so each court keeps its place), else only the busy ones, larger. */
export function shownCourts(busy: number[]): number[] {
  return busy.length > 4 ? COURTS : busy
}

function gridSize(count: number): { cols: number; rows: number } {
  const cols = count <= 1 ? 1 : count <= 4 ? 2 : 3
  return { cols, rows: Math.max(1, Math.ceil(count / cols)) }
}

function teamName(team: TeamBrief | null, source: string | null): string {
  return team?.name ?? source ?? 'To be decided'
}

/** Each team's players by first name ("Krutarth & Het"), so the tiles stay light. */
export function firstNames(teams: TeamOut[] | undefined): Map<number, string> {
  return new Map(
    (teams ?? []).map((t) => [
      t.id,
      t.players
        .map((p) => p.first_name ?? p.name.split(' ')[0])
        .filter(Boolean)
        .join(' & '),
    ]),
  )
}

type SideProps = { team: TeamBrief | null; source: string | null; players?: string; score?: number; lead?: boolean }

function Side({ team, source, players, score, lead }: SideProps) {
  return (
    <div className={lead ? 'lv-side lead' : 'lv-side'}>
      {team?.number != null && (
        <span className="lv-num" style={accent(team.group)}>
          {team.number}
        </span>
      )}
      <span className="lv-who">
        <span className="lv-name">{teamName(team, source)}</span>
        {players && <span className="lv-players">{players}</span>}
      </span>
      {score !== undefined && (
        // keyed by the score so the new number pops in after each point
        <span className="lv-score" key={score}>
          {score}
        </span>
      )}
    </div>
  )
}

function GameClock({ match, now }: { match: Match; now: number }) {
  const left = timeLeft(match, now)
  const pausedAt = match.paused_at ? Date.parse(match.paused_at) : null
  const timeout = pausedAt !== null && now - pausedAt < TIMEOUT_MS
  const stopped = Boolean(match.stopped_at)
  const tied = (match.score_a ?? 0) === (match.score_b ?? 0)
  const who = match.timeout_by === 'b' ? match.team_b : match.team_a
  const share = Math.min(1, Math.max(0, left / GAME_SECONDS))
  return (
    <div className="lv-clockline">
      <span className={left <= 0 ? 'lv-timer done' : timeout || stopped ? 'lv-timer paused' : 'lv-timer'} aria-label="Time left">
        {left > 0 ? clock(left) : 'Time!'}
      </span>
      {left > 0 && stopped && <span className="lv-chip stop">Clock stopped</span>}
      {left > 0 && timeout && !stopped && (
        <span className="lv-chip timeout">
          Timeout · {who?.name ?? 'team'} {clock((TIMEOUT_MS - (now - pausedAt!)) / 1000)}
        </span>
      )}
      {left <= 0 && tied && <span className="lv-chip timeout">Next point wins</span>}
      <span className="lv-bar" aria-hidden="true">
        <span style={{ '--left': share } as CSSProperties} />
      </span>
    </div>
  )
}

type TileProps = { court: number; match?: Match; nextHere?: Match; now: number; crew: Map<number, string> }

function CourtTile({ court, match, nextHere, now, crew }: TileProps) {
  const players = (team: TeamBrief | null) => (team ? crew.get(team.id) : undefined)
  const live = match?.status === 'in_progress'
  const style = match ? accent(match.group, match.phase === 'knockout') : undefined
  const head = (
    <header className="lv-tile-head">
      <span className="lv-court">Court {court}</span>
      {live ? (
        <span className="lv-tag live">
          <span className="live-dot" /> Live
        </span>
      ) : (
        <span className="lv-tag">{match ? 'Next' : 'Free'}</span>
      )}
      {match && (
        <span className="lv-round">
          {match.round} · {match.code}
        </span>
      )}
    </header>
  )
  if (!match) {
    return (
      <article className="lv-tile free" role="region" aria-label={`Court ${court}`}>
        {head}
        <p className="lv-free">No more games on this court</p>
      </article>
    )
  }
  if (live) {
    const a = match.score_a ?? 0
    const b = match.score_b ?? 0
    return (
      <article className="lv-tile on" style={style} role="region" aria-label={`Court ${court}`}>
        {head}
        <Side team={match.team_a} source={match.source_a} players={players(match.team_a)} score={a} lead={a > b} />
        <Side team={match.team_b} source={match.source_b} players={players(match.team_b)} score={b} lead={b > a} />
        <GameClock match={match} now={now} />
        {nextHere && (
          <p className="lv-after">
            Next here {time(nextHere.scheduled_at)} · {teamName(nextHere.team_a, nextHere.source_a)} v{' '}
            {teamName(nextHere.team_b, nextHere.source_b)}
          </p>
        )}
      </article>
    )
  }
  const late = match.expected_at ?? null
  const startsIn = Math.round((Date.parse(late ?? match.scheduled_at) - now) / 1000)
  return (
    <article className="lv-tile next" style={style} role="region" aria-label={`Court ${court}`}>
      {head}
      <Side team={match.team_a} source={match.source_a} players={players(match.team_a)} />
      <Side team={match.team_b} source={match.source_b} players={players(match.team_b)} />
      <div className="lv-clockline">
        <span className="lv-when">{time(match.scheduled_at)}</span>
        {late && <span className="lv-chip late">Running late · about {time(late)}</span>}
        {!late && startsIn > 0 && startsIn < 3600 && <span className="lv-chip">Starts in {clock(startsIn)}</span>}
        {!late && startsIn <= 0 && <span className="lv-chip">Starting soon</span>}
      </div>
    </article>
  )
}

/** Active announcements, one at a time along the bottom. */
function Banners({ announcements }: { announcements: Announcement[] }) {
  const [index, setIndex] = useState(0)
  useEffect(() => {
    if (announcements.length < 2) return
    const id = setInterval(() => setIndex((i) => i + 1), BANNER_MS)
    return () => clearInterval(id)
  }, [announcements.length])
  if (!announcements.length) {
    return <p className="lv-foot-note">Follow every court on your phone at sampcup.com</p>
  }
  const a = announcements[index % announcements.length]!
  return (
    <p className="lv-banner" role="status" key={a.id}>
      <Megaphone size={26} aria-hidden="true" />
      <strong>{a.title}</strong>
      {a.body && <span>{a.body}</span>}
    </p>
  )
}

/** Keep the TV from dimming or sleeping while the page is on screen (where the browser allows it). */
function useWakeLock() {
  useEffect(() => {
    let lock: WakeLockSentinel | null = null
    let gone = false
    const take = () => {
      if (document.visibilityState !== 'visible' || !navigator.wakeLock) return
      navigator.wakeLock.request('screen').then(
        (l) => (gone ? void l.release() : (lock = l)),
        () => undefined,
      )
    }
    take()
    document.addEventListener('visibilitychange', take)
    return () => {
      gone = true
      document.removeEventListener('visibilitychange', take)
      void lock?.release().catch(() => undefined)
    }
  }, [])
}

/** True after the mouse has been still a few seconds: hides the cursor and the full-screen button. */
function useIdle(): boolean {
  const [idle, setIdle] = useState(false)
  useEffect(() => {
    let id = setTimeout(() => setIdle(true), IDLE_MS)
    const wake = () => {
      setIdle(false)
      clearTimeout(id)
      id = setTimeout(() => setIdle(true), IDLE_MS)
    }
    window.addEventListener('pointermove', wake)
    window.addEventListener('keydown', wake)
    return () => {
      clearTimeout(id)
      window.removeEventListener('pointermove', wake)
      window.removeEventListener('keydown', wake)
    }
  }, [])
  return idle
}

function useFullscreen(): boolean {
  const [full, setFull] = useState(() => Boolean(document.fullscreenElement))
  useEffect(() => {
    const change = () => setFull(Boolean(document.fullscreenElement))
    document.addEventListener('fullscreenchange', change)
    return () => document.removeEventListener('fullscreenchange', change)
  }, [])
  return full
}

/**
 * The big TV at the venue (sampcup.com/live): every court on one screen. Live games show the
 * score and the game clock; an idle court shows its next game. Read-only, no login, no controls.
 */
export default function Live() {
  const { data, receivedAt, error } = useApi<Overview>('/public/overview', null, REFRESH_MS)
  const crew = firstNames(useApi<TeamOut[]>('/public/teams', null, TEAMS_MS).data)
  const real = useNow()
  const now = venueNow(real, data?.tournament.mock_clock ?? null)
  const idle = useIdle()
  const full = useFullscreen()
  useWakeLock()
  useEffect(() => {
    const before = document.title
    document.title = 'Live · SAMP Cup'
    return () => {
      document.title = before
    }
  }, [])

  const games = new Map((data?.courts ?? []).map((c) => [c.court, c.match]))
  const courts = shownCourts([...games.keys()].sort((x, y) => x - y))
  const { cols, rows } = gridSize(courts.length)
  const liveCount = (data?.courts ?? []).filter((c) => c.match.status === 'in_progress').length
  const stale = receivedAt !== undefined && real - receivedAt > STALE_MS
  const mock = data?.tournament.mock_clock

  let body
  if (!data) {
    body = <p className="lv-empty">{error ? 'Can’t reach sampcup.com yet. Trying again…' : 'Loading…'}</p>
  } else if (data.champion) {
    body = (
      <section className="lv-hero" aria-label="Champions">
        <Trophy className="lv-trophy" aria-hidden="true" />
        <p className="lv-hero-label">Champions</p>
        <p className="lv-hero-name">{data.champion.name}</p>
      </section>
    )
  } else if (!courts.length) {
    body = (
      <section className="lv-hero" aria-label="Before the first serve">
        <Logo size={180} />
        <p className="lv-hero-label">{data.tournament.event_date ? dateLong(data.tournament.event_date) : 'Game day'}</p>
        <p className="lv-hero-sub">Live scores from every court appear here when the games begin</p>
        {data.tournament.event_date && (
          <div className="lv-countdown">
            <Countdown eventDate={data.tournament.event_date} />
          </div>
        )}
      </section>
    )
  } else {
    body = (
      <div className="lv-grid" style={{ '--cols': cols, '--rows': rows } as CSSProperties}>
        {courts.map((court) => {
          const match = games.get(court)
          const nextHere =
            match?.status === 'in_progress'
              ? data.upcoming.find((m) => m.court === court && m.status === 'scheduled' && m.id !== match.id)
              : undefined
          return <CourtTile key={court} court={court} match={match} nextHere={nextHere} now={now} crew={crew} />
        })}
      </div>
    )
  }

  return (
    <MockClockContext.Provider value={mock ?? null}>
      <div className={idle ? 'lv idle' : 'lv'}>
        <header className="lv-head">
          <Logo size={72} />
          <div className="lv-title">
            <h1>{data?.tournament.name ?? 'SAMP Cup'}</h1>
            <p>{TAGLINE}</p>
          </div>
          <div className="lv-status">
            {stale && (
              <span className="lv-chip stop">
                <WifiOff size={20} aria-hidden="true" /> Reconnecting…
              </span>
            )}
            {data && <span className="lv-phase">{PHASES[data.phase]}</span>}
            {liveCount > 0 && (
              <span className="lv-count">
                <span className="live-dot" /> {liveCount} {liveCount === 1 ? 'court' : 'courts'} live
              </span>
            )}
            <time className="lv-clock" dateTime={new Date(now).toISOString()}>
              {mock && <em>Mock</em>}
              {time(new Date(now).toISOString())}
            </time>
          </div>
        </header>
        <main className="lv-main">{body}</main>
        <footer className="lv-foot">
          <Banners announcements={data?.announcements ?? []} />
        </footer>
        {!full && !idle && document.fullscreenEnabled && (
          <button type="button" className="lv-full" onClick={() => void document.documentElement.requestFullscreen()}>
            <Maximize size={20} aria-hidden="true" /> Full screen
          </button>
        )}
      </div>
    </MockClockContext.Provider>
  )
}
