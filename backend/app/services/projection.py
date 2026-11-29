"""When each game that has not started can now be expected to start (owner, 2026-11-28).

A referee may start a game late when its teams were not ready (never early). Every later game
on that court, and the next games of its teams on other courts, then run late too. This works
that out from what has happened so far, without changing anyone's scheduled time, so a court
that catches up (games ending before the clock) is back on time by itself:

- a game starts no earlier than its scheduled time, and not before now;
- a game takes as long as games have taken today (`typical_length`: the median of finished
  games; the full 12 minutes until a few are in), so a screen rarely shows a time later than
  the game really starts; a court and a team each need a CHANGEOVER between games;
- Sabha comes first: a game that cannot finish before Sabha starts waits until it ends;
- a knockout game waits for the games it needs, and one whose teams are not known yet waits
  for the groups it draws from (a group settled early fills the bracket at once).
"""

from datetime import datetime, timedelta
from statistics import median

from app.models import Match
from app.services.schedule import DayTiming

CHANGEOVER = timedelta(minutes=2)
SHOW_FROM = timedelta(minutes=3)  # later than this behind its time: show the expected time


def expected_starts(matches: list[Match], timing: DayTiming, now: datetime) -> dict[int, datetime]:
    """The expected start of every game that has not started, by match id."""
    game = typical_length(matches, timing.game)
    court_free: dict[int, datetime] = {}
    team_free: dict[int, datetime] = {}
    ended: dict[str, datetime] = {}  # expected (or real) end, by game code
    group_left: dict[str, datetime] = {}  # when each group's unfinished games should be over

    def taken(match: Match, end: datetime) -> None:
        court_free[match.court] = max(court_free.get(match.court, end), end)
        for team in (match.team_a_id, match.team_b_id):
            if team:
                team_free[team] = max(team_free.get(team, end), end)
        ended[match.code] = end
        if match.phase == "group" and match.group and match.status != "completed":
            group_left[match.group] = max(group_left.get(match.group, end), end)

    out = {}
    for match in sorted(matches, key=lambda m: (m.scheduled_at, m.court)):
        if match.status == "cancelled":
            continue
        if match.status == "completed":
            taken(match, match.ended_at or (match.started_at or match.scheduled_at) + game)
            continue
        if match.status == "in_progress":  # paused time (a timeout) adds to its end
            paused = timedelta(seconds=match.paused_seconds)
            if match.paused_at:  # a timeout lasts 30 seconds at most
                paused += min(now - match.paused_at, timedelta(seconds=30))
            if match.stopped_at:  # the referee stopped the clock: as long as it has been
                paused += now - match.stopped_at
            taken(match, max((match.started_at or now) + paused + game, now))
            continue
        waits = [court_free.get(match.court)]
        waits += [team_free.get(t) for t in (match.team_a_id, match.team_b_id) if t]
        waits += [ended.get(code) for code in match.prereqs]
        if not (match.team_a_id and match.team_b_id):
            for ref in (match.source_a, match.source_b):
                if ref and ref.startswith("W:"):
                    waits.append(ended.get(ref[2:]))
                elif ref:
                    waits.append(group_left.get(ref[0]))  # "A1": group A's places
        start = max([match.scheduled_at, now] + [w + CHANGEOVER for w in waits if w])
        if start < timing.sabha_end and start + timing.game > timing.sabha_start:  # could run 12
            start = timing.sabha_end
        out[match.id] = start
        taken(match, start + game)
    return out


def typical_length(matches: list[Match], longest: timedelta) -> timedelta:
    """How long games have taken today: the median of finished games (6 minutes up to the
    clock's length), or the clock's length until five games are in."""
    lengths = [
        m.ended_at - m.started_at - timedelta(seconds=m.paused_seconds)
        for m in matches
        if m.status == "completed" and m.started_at and m.ended_at and m.end_reason != "forfeit"
    ]
    if len(lengths) < 5:
        return longest
    return min(longest, max(timedelta(minutes=6), median(lengths)))


def running_late(match: Match, expected: datetime | None) -> datetime | None:
    """The expected start to show for a game that has not started, when it is running late."""
    if match.status != "scheduled" or expected is None:
        return None
    return expected if expected - match.scheduled_at >= SHOW_FROM else None
