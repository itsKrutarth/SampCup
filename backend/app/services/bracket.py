"""The bracket an admin confirms (owner, 2026-11-29).

The app fills the Round of 16 from the group standings as results come in
(scoring.refresh_bracket). Until an admin confirms a Round of 16 game in Admin > Schedule,
nobody else sees its teams and it cannot start. Confirming takes every game whose teams are
known (normally all eight, after group play); a game filled later (a group game held past
Sabha) is confirmed with another press, so one late group never holds up the rest. A later
correction that changes a confirmed game takes it back, so an admin looks again.
"""

from typing import Any

from app.models import Match, StaffUser, Tournament
from app.services.errors import Conflict
from app.services.scoring import clock
from app.services.tournament import get_tournament
from app.store import Store


def is_round_of_16(match: Match) -> bool:
    return match.code.startswith("R16")


def hidden(match: Match, tournament: Tournament) -> bool:
    """A Round of 16 game nobody but admins may see the teams of yet: not confirmed, and not
    played either (results sent back from the backup sheet after an outage are public)."""
    return (
        is_round_of_16(match)
        and match.status == "scheduled"
        and match.code not in tournament.bracket_confirmed
    )


def state(store: Store) -> dict[str, Any]:
    tournament = get_tournament(store)
    games = sorted((m for m in store.all(Match) if is_round_of_16(m)), key=lambda m: m.code)
    ready = [m for m in games if m.team_a_id and m.team_b_id and hidden(m, tournament)]
    return {"tournament": tournament, "games": games, "ready": ready}


def confirm(store: Store, user: StaffUser) -> list[str]:
    """Show every Round of 16 game whose teams are known, and let it start."""
    found = state(store)
    if not found["ready"]:
        raise Conflict("No Round of 16 game is ready to confirm yet: its groups are still playing")
    tournament = found["tournament"]
    tournament.bracket_confirmed = sorted(
        {*tournament.bracket_confirmed, *(m.code for m in found["ready"])}
    )
    tournament.bracket_confirmed_at = clock(store)
    tournament.bracket_confirmed_by = user.username
    store.save(tournament)
    return [m.code for m in found["ready"]]


def withdraw(store: Store) -> None:
    """Undo confirmations made by mistake: every confirmed game that has not started."""
    found = state(store)
    tournament = found["tournament"]
    started = {m.code for m in found["games"] if m.status != "scheduled"}
    keep = [code for code in tournament.bracket_confirmed if code in started]
    if keep == tournament.bracket_confirmed:
        raise Conflict("Nothing to undo: no confirmed game is still waiting to start")
    tournament.bracket_confirmed = keep
    store.save(tournament)
