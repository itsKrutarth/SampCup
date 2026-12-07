import { useApi } from './live'
import type { TeamOut } from './types'

// players' names hardly change on the day, and CloudFront caches the team list: once a minute is plenty
const TEAMS_MS = 60_000

/** Each team's players by first name ("Krutarth & Het"), by team id: light enough to sit under a team name. */
export function firstNames(teams: TeamOut[] | undefined): Map<number, string> {
  return new Map(
    (teams ?? []).map((t) => [
      t.id,
      (t.players ?? [])
        .map((p) => p.first_name ?? p.name.split(' ')[0])
        .filter(Boolean)
        .join(' & '),
    ]),
  )
}

/** Every team's players by first name, from the public team list. */
export function useTeamPlayers(): Map<number, string> {
  return firstNames(useApi<TeamOut[]>('/public/teams', null, TEAMS_MS).data)
}
