"""Judges' game actions, admin corrections, and moving winners through the bracket."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.models import Match, ScoreAudit, StaffUser, Team
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.schedule import day_timing, save_match
from app.services.standings import group_standings, settled_groups
from app.services.tournament import get_tournament, tournament_time
from app.store import ConflictError, Store
from app.tournament.ranking import CLOCK_CAP, check_game, resolve_clock_end

FIELDS = ("status", "score_a", "score_b", "end_reason", "seconds", "winner_id")
# A game may start this much before its time, so a phone clock a little ahead is no problem.
EARLY_GRACE = timedelta(minutes=1)


def now() -> datetime:
    """The server clock (tests move it to the tournament day)."""
    return datetime.now(UTC)


def clock(store: Store) -> datetime:
    """The tournament's time: the server clock, or during a mock run its fast clock."""
    return tournament_time(get_tournament(store), now())


def get_match(store: Store, match_id: int) -> Match:
    match = store.get(Match, match_id)
    if match is None:
        raise NotFound("Match not found")
    return match


def check_court(user: StaffUser, match: Match) -> None:
    if user.role == "judge" and user.court is not None and user.court != match.court:
        raise ServiceError(
            f"You are judging court {user.court}; this game is on court {match.court}"
        )


def _snapshot(match: Match) -> dict[str, Any]:
    return {f: getattr(match, f) for f in FIELDS}


def _audit(
    store: Store, match: Match, action: str, old: dict[str, Any], by: str, reason: str = ""
) -> None:
    store.save(
        ScoreAudit(
            id=store.next_id(ScoreAudit),
            match_id=match.id,
            match_code=match.code,
            action=action,
            old_values=old,
            new_values=_snapshot(match),
            changed_by=by,
            reason=reason,
        )
    )


def _validate(score_a: int, score_b: int, end_reason: str) -> None:
    try:
        check_game({"score_a": score_a, "score_b": score_b, "end_reason": end_reason})
    except ValueError as exc:
        raise ServiceError(str(exc)) from exc


def _set_result(match: Match, score_a: int, score_b: int, end_reason: str, seconds: int) -> None:
    match.score_a, match.score_b, match.end_reason = score_a, score_b, end_reason
    match.seconds = seconds if end_reason == "reached_11" else CLOCK_CAP
    match.winner_id = match.team_a_id if score_a > score_b else match.team_b_id
    match.status = "completed"


def start_blocker(store: Store, match: Match, matches: list[Match] | None = None) -> str | None:
    """Why this game cannot start yet, apart from its time; None when it can."""
    if match.team_a_id is None or match.team_b_id is None:
        return "The teams for this game are not known yet"
    matches = store.all(Match) if matches is None else matches
    by_code = {m.code: m for m in matches}
    for code in match.prereqs:
        before = by_code.get(code)
        if before is not None and before.status not in ("completed", "cancelled"):
            return f"Finish {code} first"
    if match.code.startswith("R16") and match.code not in get_tournament(store).bracket_confirmed:
        return "Waiting for an admin to confirm the bracket"
    teams = {match.team_a_id, match.team_b_id}
    for other in matches:
        busy = teams & {other.team_a_id, other.team_b_id}
        if other.id != match.id and other.status == "in_progress" and busy:
            team = store.get(Team, busy.pop())
            name = team.name if team else "A team"
            return f"{name} is still playing on court {other.court}"
    return None


def sabha_hold(store: Store, match: Match, at: datetime) -> str | None:
    """Sabha comes first (owner, 2026-11-28): a game due before Sabha that can no longer
    finish before it starts is played after Sabha. An admin can still start it anyway."""
    numbered = sum(t.team_number is not None for t in store.all(Team))
    timing = day_timing(get_tournament(store), numbered)
    if timing is None or match.scheduled_at >= timing.sabha_end - EARLY_GRACE:
        return None
    if timing.sabha_start - timing.game <= at < timing.sabha_end - EARLY_GRACE:
        return (
            f"Sabha starts at {venue_time(store, timing.sabha_start)}: play this game after "
            f"Sabha, from {venue_time(store, timing.sabha_end)}"
        )
    return None


def venue_time(store: Store, when: datetime) -> str:
    local = when.astimezone(ZoneInfo(get_tournament(store).timezone))
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def start_match(store: Store, match_id: int, user: StaffUser, early: bool = False) -> Match:
    """Start a game at its time or any time after (a referee may start late when the teams
    were not ready), once both teams are free, and not when it would run into Sabha. Only an
    admin can start one early, or anyway."""
    match = get_match(store, match_id)
    check_court(user, match)
    if match.status == "in_progress":
        return match
    if match.status != "scheduled":
        raise Conflict(f"This game is {match.status}")
    blocker = start_blocker(store, match)
    if blocker:
        raise Conflict(blocker)
    at = clock(store)
    anyway = early and user.role == "admin"
    if at < match.scheduled_at - EARLY_GRACE and not anyway:
        raise Conflict(f"This game starts at {venue_time(store, match.scheduled_at)}")
    hold = sabha_hold(store, match, at)
    if hold and not anyway:
        raise Conflict(hold)
    old = _snapshot(match)
    match.status, match.started_at = "in_progress", at
    match.score_a = match.score_b = 0
    save_match(store, match)
    _audit(store, match, "start", old, user.username)
    return match


def _in_play(store: Store, match_id: int, user: StaffUser) -> Match:
    match = get_match(store, match_id)
    check_court(user, match)
    if match.status == "completed":  # finished meanwhile, perhaps on another phone
        raise Conflict("This game is already final. Ask an admin to correct it.")
    if match.status != "in_progress":
        raise Conflict("Start the game first")
    return match


TIMEOUT = timedelta(seconds=30)  # each team's one timeout a game


def timeout_match(store: Store, match_id: int, side: str, user: StaffUser) -> Match:
    """Team `side` ("a" or "b") takes its one 30-second timeout: the game timer stops, and
    runs again after 30 seconds or when the referee resumes. Sent twice (a retry), the
    first stands."""
    if side not in ("a", "b"):
        raise ServiceError("Say which team takes the timeout")
    match = _in_play(store, match_id, user)
    now = clock(store)
    _settle(match, now)
    if match.stopped_at is not None:
        raise Conflict("The referee stopped the clock: resume the game first")
    if match.paused_at is not None and match.timeout_by == side:
        return match  # the same timeout, sent again
    if side in match.timeouts:
        team = store.get(Team, match.team_a_id if side == "a" else match.team_b_id)
        raise Conflict(f"{team.name if team else 'This team'} has used its timeout")
    if match.paused_at is not None:
        raise Conflict("The other team's timeout is still on")
    match.paused_at, match.timeout_by = now, side
    match.timeouts = [*match.timeouts, side]
    save_match(store, match)
    return match


def stop_match(store: Store, match_id: int, user: StaffUser) -> Match:
    """The referee stops the clock (an injury, say) for as long as it takes. Not a team's
    timeout; a timeout under way ends here. Sent twice, the first stands."""
    match = _in_play(store, match_id, user)
    if match.stopped_at is None:
        now = clock(store)
        _end_timeout(match, now)
        match.stopped_at = now
        save_match(store, match)
    return match


def resume_match(store: Store, match_id: int, user: StaffUser) -> Match:
    """Play goes on: the referee's stop, or a timeout ended early. The game timer runs again."""
    match = _in_play(store, match_id, user)
    if match.stopped_at is not None or match.paused_at is not None:
        now = clock(store)
        _end_stop(match, now)
        _end_timeout(match, now)
        save_match(store, match)
    return match


def _stopped_for(match: Match, until: datetime) -> int:
    if match.stopped_at is None:
        return 0
    return max(0, int((until - match.stopped_at).total_seconds()))


def _end_stop(match: Match, at: datetime) -> None:
    match.paused_seconds += _stopped_for(match, at)
    match.stopped_at = None


def _paused_for(match: Match, until: datetime) -> int:
    """Seconds of the timeout under way so far (30 at most)."""
    if match.paused_at is None:
        return 0
    return int(max(timedelta(0), min(until - match.paused_at, TIMEOUT)).total_seconds())


def _end_timeout(match: Match, at: datetime) -> None:
    match.paused_seconds += _paused_for(match, at)
    match.paused_at = match.timeout_by = None


def _settle(match: Match, now: datetime) -> None:
    """A timeout whose 30 seconds are over has ended, whether or not anyone pressed resume."""
    if match.paused_at is not None and now - match.paused_at >= TIMEOUT:
        _end_timeout(match, now)


def live_score(store: Store, match_id: int, score_a: int, score_b: int, user: StaffUser) -> Match:
    match = get_match(store, match_id)
    check_court(user, match)
    if match.status == "completed":  # finished meanwhile, perhaps on another phone
        raise Conflict("This game is already final. Ask an admin to correct it.")
    if match.status == "scheduled":
        raise Conflict("Start the game first")
    if match.status != "in_progress":
        raise Conflict(f"This game is {match.status}")
    if not (0 <= score_a <= 11 and 0 <= score_b <= 11):
        raise ServiceError("Scores run from 0 to 11")
    match.score_a, match.score_b = score_a, score_b
    save_match(store, match)
    return match


def finish_match(
    store: Store,
    match_id: int,
    score_a: int,
    score_b: int,
    end_reason: str,
    user: StaffUser,
    sudden_death_winner: str | None = None,
) -> tuple[Match, list[str]]:
    match = get_match(store, match_id)
    check_court(user, match)
    if end_reason == "forfeit":
        raise ServiceError("Use the forfeit action")
    if end_reason in ("clock_lead", "sudden_death"):
        try:
            score_a, score_b = resolve_clock_end(score_a, score_b, sudden_death_winner)
        except ValueError as exc:
            raise ServiceError(str(exc)) from exc
        if sudden_death_winner in ("a", "b"):
            end_reason = "sudden_death"
    _validate(score_a, score_b, end_reason)
    if match.status == "completed":
        if (match.score_a, match.score_b, match.end_reason) == (score_a, score_b, end_reason):
            return match, []  # the same result sent twice (offline retry)
        raise Conflict("This game is already final. Ask an admin to correct it.")
    if match.status == "scheduled":
        match = start_match(store, match_id, user)
    elif match.status != "in_progress":
        raise Conflict(f"This game is {match.status}")
    old = _snapshot(match)
    ended = clock(store)
    elapsed = CLOCK_CAP
    if match.started_at:  # never negative, even if a mock clock stopped during the game
        played = (ended - match.started_at).total_seconds()
        out = match.paused_seconds + _paused_for(match, ended) + _stopped_for(match, ended)
        elapsed = max(0, int(played) - out)
    _end_timeout(match, ended)
    _end_stop(match, ended)
    match.ended_at = ended
    _set_result(match, score_a, score_b, end_reason, elapsed)
    save_match(store, match)
    _audit(store, match, "final", old, user.username)
    return match, refresh_bracket(store)


def record_result(
    store: Store,
    match_id: int,
    score_a: int,
    score_b: int,
    end_reason: str,
    seconds: int | None,
    user: StaffUser,
) -> tuple[Match, list[str]]:
    """A result played while the app was down (from the backup sheet): no start rules, and the
    game time as recorded on the day."""
    match = get_match(store, match_id)
    if match.status not in ("scheduled", "in_progress"):
        raise Conflict(f"This game is {match.status}")
    if match.team_a_id is None or match.team_b_id is None:
        raise Conflict("The teams for this game are not known yet")
    _validate(score_a, score_b, end_reason)
    old = _snapshot(match)
    played = CLOCK_CAP if seconds is None else seconds
    match.started_at = match.started_at or match.scheduled_at
    match.ended_at = match.started_at + timedelta(seconds=played)
    _set_result(match, score_a, score_b, end_reason, played)
    save_match(store, match)
    _audit(store, match, "import", old, user.username, "From the backup sheet")
    return match, refresh_bracket(store)


def forfeit_match(
    store: Store, match_id: int, winner: str, user: StaffUser
) -> tuple[Match, list[str]]:
    match = get_match(store, match_id)
    check_court(user, match)
    if winner not in ("a", "b"):
        raise ServiceError("Winner must be a or b")
    if match.status in ("completed", "cancelled"):
        raise Conflict(f"This game is {match.status}")
    if match.team_a_id is None or match.team_b_id is None:
        raise Conflict("The teams for this game are not known yet")
    old = _snapshot(match)
    match.ended_at = clock(store)
    _set_result(match, *((11, 0) if winner == "a" else (0, 11)), "forfeit", CLOCK_CAP)
    save_match(store, match)
    _audit(store, match, "forfeit", old, user.username)
    return match, refresh_bracket(store)


def correct_match(
    store: Store,
    match_id: int,
    score_a: int,
    score_b: int,
    end_reason: str,
    seconds: int | None,
    reason: str,
    user: StaffUser,
) -> tuple[Match, list[str]]:
    match = get_match(store, match_id)
    if match.status != "completed":
        raise Conflict("Only final results can be corrected")
    if not reason.strip():
        raise ServiceError("Say why the result is being corrected")
    _validate(score_a, score_b, end_reason)
    old = _snapshot(match)
    kept = seconds if seconds is not None else match.seconds or CLOCK_CAP
    _set_result(match, score_a, score_b, end_reason, kept)
    save_match(store, match)
    _audit(store, match, "correct", old, user.username, reason.strip())
    return match, refresh_bracket(store)


def reset_match(
    store: Store, match_id: int, reason: str, user: StaffUser
) -> tuple[Match, list[str]]:
    """Put a game back to not started (wrong game started, or a result entered by mistake)."""
    match = get_match(store, match_id)
    if match.status == "scheduled":
        return match, []
    if not reason.strip():
        raise ServiceError("Say why the game is being reset")
    old = _snapshot(match)
    match.status = "scheduled"
    match.score_a = match.score_b = match.end_reason = match.seconds = match.winner_id = None
    match.started_at = match.ended_at = match.paused_at = match.timeout_by = None
    match.stopped_at = None
    match.paused_seconds = 0
    match.timeouts = []
    save_match(store, match)
    _audit(store, match, "reset", old, user.username, reason.strip())
    return match, refresh_bracket(store)


def _bracket_changes(store: Store) -> tuple[list[Match], list[str]]:
    matches = store.all(Match)
    # a group's places fill once its top four can no longer change: all its games played, or
    # only games left that cannot change it (standings.settled_groups)
    tables = group_standings(store, matches=matches) if any(m.group for m in matches) else {}
    places = {
        f"{group}{row['rank']}": row["team_id"]
        for group in settled_groups(matches, tables)
        for row in tables[group]["rows"][:4]
    }
    knockout = [m for m in matches if m.phase == "knockout"]
    by_code = {m.code: m for m in knockout}

    def resolve(ref: str | None) -> int | None:
        if ref and ref.startswith("W:"):
            source = by_code.get(ref[2:])
            return source.winner_id if source and source.status == "completed" else None
        return places.get(ref or "")

    changed, warnings = [], []
    for match in sorted(knockout, key=lambda m: (m.scheduled_at, m.court)):
        want = (resolve(match.source_a), resolve(match.source_b))
        if (match.team_a_id, match.team_b_id) == want:
            continue
        if match.status in ("scheduled", "cancelled"):
            match.team_a_id, match.team_b_id = want
            changed.append(match)
        else:
            status = match.status.replace("_", " ")
            warnings.append(f"{match.code} is {status} with other teams; check it")
    f1, f2, f3 = (by_code.get(c) for c in ("F-1", "F-2", "F-3"))
    if f1 and f2 and f3:
        decided = f1.status == f2.status == "completed" and f1.winner_id == f2.winner_id
        if decided and f3.status == "scheduled":
            f3.status = "cancelled"
            changed.append(f3)
        elif not decided and f3.status == "cancelled":
            f3.status = "scheduled"
            changed.append(f3)
    return list({m.id: m for m in changed}.values()), warnings


def refresh_bracket(store: Store, attempts: int = 3) -> list[str]:
    """Fill knockout games from group standings and earlier winners.

    Only games that have not started change. A started game whose teams no longer match
    is reported, not changed, so an admin decides. If two results land at once, the
    later refresh sees both, and a stale write is refused and recomputed."""
    for _ in range(attempts):
        changed, warnings = _bracket_changes(store)
        try:
            for match in changed:
                old = match.version
                match.version += 1
                store.save(match, version=old)
        except ConflictError:
            continue
        # a confirmed Round of 16 game that changed (a corrected group result) needs a new look
        tournament = get_tournament(store)
        again = {m.code for m in changed} & set(tournament.bracket_confirmed)
        if again:
            tournament.bracket_confirmed = [
                c for c in tournament.bracket_confirmed if c not in again
            ]
            store.save(tournament)
            warnings.append(
                f"{', '.join(sorted(again))} changed after it was confirmed: check it and confirm "
                "again (Admin > Schedule)"
            )
        return warnings
    return ["The bracket is busy; it updates with the next result"]


def champion_id(store: Store, matches: list[Match] | None = None) -> int | None:
    wins: dict[int, int] = {}
    for match in store.all(Match) if matches is None else matches:
        if match.code in ("F-1", "F-2", "F-3") and match.status == "completed" and match.winner_id:
            wins[match.winner_id] = wins.get(match.winner_id, 0) + 1
    return next((team for team, count in wins.items() if count >= 2), None)
