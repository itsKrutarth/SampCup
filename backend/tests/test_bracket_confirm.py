"""An admin confirms the bracket before anyone else sees it (owner, 2026-11-29)."""

import datetime as dt

from fastapi.testclient import TestClient

from app.models import Match, Team
from app.services import scoring
from app.services.tournament import get_tournament
from app.store import Store
from tests.factories import seeded


def _play_group_stage(store: Store) -> None:
    number = {t.id: t.team_number for t in store.all(Team)}
    games = [m for m in store.all(Match) if m.phase == "group"]
    for m in games:  # the lower team number always wins
        a_wins = number[m.team_a_id] < number[m.team_b_id]
        m.status, m.end_reason, m.seconds = "completed", "reached_11", 400
        m.score_a, m.score_b = (11, 5) if a_wins else (5, 11)
        m.winner_id = m.team_a_id if a_wins else m.team_b_id
        m.started_at = m.scheduled_at
        m.ended_at = m.scheduled_at + dt.timedelta(minutes=9)
    store.save_many(games)
    scoring.refresh_bracket(store)


def test_the_bracket_shows_only_once_an_admin_confirms_it(
    client: TestClient, store: Store, admin: dict, judge: dict
) -> None:
    seeded(store, 32)
    early = client.post("/api/admin/bracket/confirm", headers=admin)
    assert early.status_code == 409 and "still playing" in early.json()["detail"]
    _play_group_stage(store)
    r16 = min((m for m in store.all(Match) if m.code == "R16-1"), key=lambda m: m.id)
    assert r16.team_a_id and r16.team_b_id  # filled from the standings, as before

    # nobody but admins sees it yet, and no knockout game can start
    public = client.get("/api/public/bracket").json()
    assert public["confirmed"] is False
    assert all(m["team_a"] is None for m in public["matches"] if m["code"].startswith("R16"))
    number = next(t.team_number for t in store.all(Team) if t.id == r16.team_a_id)
    mine = client.get(f"/api/public/schedule?team={number}").json()
    assert all(m["phase"] == "group" for m in mine)
    page = client.get(f"/api/public/teams/{number}").json()
    assert all(m["phase"] == "group" for m in page["matches"])
    refused = client.post(f"/api/judge/matches/{r16.id}/start", headers=admin)
    assert refused.status_code == 409 and "confirm the bracket" in refused.json()["detail"]
    view = client.get("/api/admin/bracket", headers=admin).json()
    assert len(view["ready"]) == 8 and view["confirmed"] == [] and len(view["games"]) == 8
    assert view["games"][0]["team_a"]["id"] == r16.team_a_id
    assert client.get("/api/admin/bracket", headers=judge).status_code == 403

    # the admin confirms: everyone sees it, and games start
    done = client.post("/api/admin/bracket/confirm", headers=admin).json()
    assert done["confirmed_by"] == "admin" and done["confirmed_at"] and len(done["confirmed"]) == 8
    assert done["ready"] == []
    public = client.get("/api/public/bracket").json()
    assert public["confirmed"] is True and public["matches"][0]["team_a"]["id"] == r16.team_a_id
    assert any(
        m["phase"] == "knockout" for m in client.get(f"/api/public/schedule?team={number}").json()
    )

    # undo, while no knockout game has started; not after
    assert client.delete("/api/admin/bracket/confirm", headers=admin).json()["confirmed"] == []
    client.post("/api/admin/bracket/confirm", headers=admin)
    assert client.post(f"/api/judge/matches/{r16.id}/start", headers=admin).status_code == 200
    undone = client.delete("/api/admin/bracket/confirm", headers=admin).json()
    assert undone["confirmed"] == ["R16-1"]  # a game that started stays confirmed
    nothing = client.delete("/api/admin/bracket/confirm", headers=admin)
    assert nothing.status_code == 409 and "Nothing to undo" in nothing.json()["detail"]


def test_a_late_group_is_confirmed_on_its_own(
    client: TestClient, store: Store, admin: dict
) -> None:
    """One group's game held past Sabha: the other Round of 16 games are confirmed and play;
    the late group's games are confirmed once they fill."""
    seeded(store, 32)
    _play_group_stage(store)
    late = [
        m
        for m in store.all(Match)
        if m.code.startswith("R16") and "A" in (m.source_a[0], m.source_b[0])
    ]
    for m in late:  # as if group A were still playing
        m.team_a_id = m.team_b_id = None
    store.save_many(late)
    first = client.post("/api/admin/bracket/confirm", headers=admin).json()
    assert len(first["confirmed"]) == 8 - len(late) and first["ready"] == []
    scoring.refresh_bracket(store)  # group A's last result comes in
    view = client.get("/api/admin/bracket", headers=admin).json()
    assert sorted(view["ready"]) == sorted(m.code for m in late)
    assert len(client.post("/api/admin/bracket/confirm", headers=admin).json()["confirmed"]) == 8


def test_a_changed_round_of_16_needs_confirming_again(store: Store, admin: dict) -> None:
    seeded(store, 32)
    _play_group_stage(store)
    tournament = get_tournament(store)
    tournament = get_tournament(store)
    tournament.bracket_confirmed = [f"R16-{i}" for i in range(1, 9)]
    store.save(tournament)
    # a corrected group result changes who plays R16-2 (here: its stored team is stale)
    r16 = next(m for m in store.all(Match) if m.code == "R16-2")
    right = r16.team_a_id
    r16.team_a_id = next(m for m in store.all(Match) if m.code == "R16-3").team_a_id
    store.save(r16)
    warnings = scoring.refresh_bracket(store)
    assert any("R16-2 changed after it was confirmed" in w for w in warnings)
    assert "R16-2" not in get_tournament(store).bracket_confirmed
    assert len(get_tournament(store).bracket_confirmed) == 7
    assert store.get(Match, r16.id).team_a_id == right
