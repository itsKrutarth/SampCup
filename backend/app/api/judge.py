from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Db, Staff
from app.api.public import ordered
from app.api.serializers import Lookup
from app.models import Match
from app.services import scoring

router = APIRouter(prefix="/judge", tags=["judge"])


class Score(BaseModel):
    score_a: int
    score_b: int


class Final(Score):
    end_reason: str
    sudden_death_winner: str | None = None


class Forfeit(BaseModel):
    winner: str


class Start(BaseModel):
    early: bool = False  # admins only: start before the game's time, or anyway (Sabha)


def _out(store: Db, match: Match, warnings: list[str] | None = None) -> dict[str, Any]:
    return {**Lookup(store).match(match), "warnings": warnings or []}


@router.get("/matches")
def matches(user: Staff, store: Db, court: int | None = None) -> dict[str, Any]:
    court = user.court if user.role == "judge" and user.court else court
    every = store.all(Match)
    rows = ordered(every)
    if court:
        rows = [m for m in rows if m.court == court]
    current = next((m for m in rows if m.status == "in_progress"), None) or next(
        (m for m in rows if m.status == "scheduled" and m.team_a_id and m.team_b_id), None
    )
    look = Lookup(store, every)
    waiting = hold = None
    if current and current.status == "scheduled":
        waiting = scoring.start_blocker(store, current, every)
        hold = None if waiting else scoring.sabha_hold(store, current, scoring.clock(store))
    return {
        "court": court,
        # a judge with a court of their own: it is this one, as an admin set it (Admin > Staff),
        # even if the judge logged in while it was another
        "fixed": user.role == "judge" and user.court is not None,
        "now": scoring.now().isoformat(),  # so the judge's countdown follows the server clock
        "current": look.match(current) if current else None,
        "waiting": waiting or hold,
        "sabha": hold is not None,  # held for Sabha: an admin may start it anyway
        "matches": [look.match(m) for m in rows],
    }


@router.post("/matches/{match_id}/start")
def start(match_id: int, user: Staff, store: Db, body: Start | None = None) -> dict[str, Any]:
    early = body is not None and body.early
    return _out(store, scoring.start_match(store, match_id, user, early=early))


class Timeout(BaseModel):
    team: str  # "a" or "b"


@router.post("/matches/{match_id}/timeout")
def timeout(match_id: int, body: Timeout, user: Staff, store: Db) -> dict[str, Any]:
    return _out(store, scoring.timeout_match(store, match_id, body.team, user))


@router.post("/matches/{match_id}/stop")
def stop(match_id: int, user: Staff, store: Db) -> dict[str, Any]:
    """The referee stops the clock (an injury): not a team's timeout, for any length."""
    return _out(store, scoring.stop_match(store, match_id, user))


@router.post("/matches/{match_id}/resume")
def resume(match_id: int, user: Staff, store: Db) -> dict[str, Any]:
    return _out(store, scoring.resume_match(store, match_id, user))


@router.post("/matches/{match_id}/score")
def score(match_id: int, body: Score, user: Staff, store: Db) -> dict[str, Any]:
    return _out(store, scoring.live_score(store, match_id, body.score_a, body.score_b, user))


@router.post("/matches/{match_id}/finish")
def finish(match_id: int, body: Final, user: Staff, store: Db) -> dict[str, Any]:
    match, warnings = scoring.finish_match(
        store, match_id, body.score_a, body.score_b, body.end_reason, user, body.sudden_death_winner
    )
    return _out(store, match, warnings)


@router.post("/matches/{match_id}/forfeit")
def forfeit(match_id: int, body: Forfeit, user: Staff, store: Db) -> dict[str, Any]:
    match, warnings = scoring.forfeit_match(store, match_id, body.winner, user)
    return _out(store, match, warnings)
