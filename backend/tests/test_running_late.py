"""Games that start late (owner, 2026-11-28): the referee may start a game after its time when
the teams were not ready; the games after it then run late, Sabha comes first, and the bracket
does not wait for a group game that cannot change it."""

import datetime as dt

from fastapi.testclient import TestClient

from app.models import Match, Team
from app.services import scoring
from app.services.auth import create_staff
from app.services.projection import CHANGEOVER, expected_starts, running_late
from app.services.schedule import DayTiming
from app.services.standings import group_standings, settled_groups
from app.store import Store
from tests.conftest import login, set_clock
from tests.factories import seeded

MIN = dt.timedelta(minutes=1)
TEN_AM = dt.datetime(2026, 12, 6, 15, tzinfo=dt.UTC)  # 10:00 AM at the venue
SABHA = 330  # minutes after 10:00: 3:30 PM
TIMING = DayTiming(game=12 * MIN, sabha_start=TEN_AM + SABHA * MIN, sabha_end=TEN_AM + 390 * MIN)


def at(minutes: int) -> dt.datetime:
    return TEN_AM + minutes * MIN


def game(id: int, court: int, minutes: int, a: int | None, b: int | None, **kw) -> Match:
    kw.setdefault("phase", "group")
    kw.setdefault("group", "A" if kw["phase"] == "group" else None)
    return Match(
        id=id,
        code=kw.pop("code", f"G{id}"),
        round_label="Group" if kw["phase"] == "group" else "Round of 16",
        court=court,
        scheduled_at=at(minutes),
        team_a_id=a,
        team_b_id=b,
        **kw,
    )


def test_a_late_start_pushes_its_courts_games_and_its_teams_next_games() -> None:
    day = [
        game(1, 4, 0, 1, 2, status="in_progress", started_at=at(7)),  # teams not ready: 7 late
        game(2, 4, 17, 3, 4),
        game(3, 4, 34, 5, 6),
        game(4, 6, 34, 3, 7),  # team 3's next game, on another court
        game(5, 5, 17, 8, 9),  # another court, on time
        game(6, 4, 85, 10, 11),  # far enough ahead that court 4 is back on time
    ]
    expected = expected_starts(day, TIMING, now=at(8))
    assert expected[2] == at(7 + 12) + CHANGEOVER  # 5 minutes late
    assert expected[3] == expected[2] + 12 * MIN + CHANGEOVER
    assert expected[4] == expected[3]  # team 3 comes over from court 4
    assert expected[5] == at(17) and expected[6] == at(85)
    shown = {m.id: running_late(m, expected[m.id]) for m in day if m.id in expected}
    # 4 minutes late for the next game; the one after is within a minute again: not shown
    assert shown == {2: expected[2], 3: None, 4: None, 5: None, 6: None}
    # the late game ended early (11 points in 8 minutes): the court is nearly back on time
    day[0].status, day[0].ended_at = "completed", at(15)
    caught_up = expected_starts(day, TIMING, now=at(16))
    assert caught_up[2] == at(17) and running_late(day[1], caught_up[2]) is None  # on time


def test_expected_times_follow_how_long_games_take_today() -> None:
    """Games that end before the clock bring a late court back sooner: the estimate uses the
    day's typical game (the median), not the full 12 minutes, once five games are in."""
    done = [
        game(
            i,
            9,
            -60 + i,
            20 + 2 * i,
            21 + 2 * i,
            status="completed",
            started_at=at(-60 + i),
            ended_at=at(-51 + i),
            end_reason="reached_11",
        )
        for i in range(1, 6)
    ]  # five finished games of 9 minutes
    day = [
        *done,
        game(10, 4, 0, 1, 2, status="in_progress", started_at=at(7)),
        game(11, 4, 17, 3, 4),
    ]
    expected = expected_starts(day, TIMING, now=at(8))
    assert expected[11] == at(7 + 9) + CHANGEOVER  # not 7 + 12
    assert expected_starts(day[3:], TIMING, now=at(8))[11] == at(7 + 12) + CHANGEOVER  # too few


def test_sabha_comes_first_and_the_bracket_waits_for_its_groups() -> None:
    day = [
        game(1, 9, SABHA - 50, 1, 2, status="in_progress", started_at=at(SABHA - 25)),
        game(2, 9, SABHA - 33, 3, 4),  # could only start 10 minutes before Sabha
        game(3, 1, 390, None, None, phase="knockout", code="R16-1", source_a="A1", source_b="B4"),
        game(4, 2, 390, None, None, phase="knockout", code="R16-2", source_a="C2", source_b="D3"),
        game(
            5,
            9,
            407,
            None,
            None,
            phase="knockout",
            code="QF-1",
            source_a="W:R16-1",
            source_b="W:R16-2",
            prereqs=["R16-1", "R16-2"],
        ),
    ]
    expected = expected_starts(day, TIMING, now=at(SABHA - 20))
    assert expected[2] == TIMING.sabha_end  # played after Sabha
    assert expected[3] == TIMING.sabha_end + 12 * MIN + CHANGEOVER  # waits for group A
    assert expected[4] == TIMING.sabha_end  # groups C and D are done: on time
    assert expected[5] == expected[3] + 12 * MIN + CHANGEOVER


def test_a_group_settles_when_its_last_games_cannot_change_the_top_four() -> None:
    wins = [(1, 7), (2, 6), (3, 5), (4, 5), (5, 3), (6, 3), (7, 2)]
    rows = [{"team_id": t, "rank": r, "wins": w} for r, (t, w) in enumerate(wins, 1)]
    tables = {"A": {"rows": rows}}
    last = game(1, 4, 0, 5, 6)  # 3 wins each: winning makes 4, still short of the fourth's 5
    assert settled_groups([last], tables) == {"A"}
    rows[4]["wins"] = 4  # a win would tie the fourth team: the tiebreaks decide, so wait
    assert settled_groups([last], tables) == set()
    rows[4]["wins"] = 3
    assert settled_groups([game(2, 4, 0, 4, 7)], tables) == set()  # a top-four team plays
    assert settled_groups([game(3, 4, 0, 5, 6, status="completed")], tables) == {"A"}


def _play(match: Match, winner_first: bool = True) -> None:
    match.status, match.end_reason, match.seconds = "completed", "reached_11", 400
    match.score_a, match.score_b = (11, 5) if winner_first else (5, 11)
    match.winner_id = match.team_a_id if winner_first else match.team_b_id
    match.started_at, match.ended_at = match.scheduled_at, match.scheduled_at + 8 * MIN


def test_the_bracket_fills_a_group_whose_last_game_cannot_change_it(store: Store) -> None:
    seeded(store, 32)
    games = [m for m in store.all(Match) if m.phase == "group"]
    number = {t.id: t.team_number for t in store.all(Team)}
    for m in games:  # the lower team number always wins
        _play(m, number[m.team_a_id] < number[m.team_b_id])
    store.save_many(games)
    tables = group_standings(store, matches=games)
    top = {r["team_id"] for r in tables["A"]["rows"][:4]}
    wins = {r["team_id"]: r["wins"] for r in tables["A"]["rows"]}
    fourth = min(wins[t] for t in top)
    last = next(
        m
        for m in games
        if m.group == "A"
        and not {m.team_a_id, m.team_b_id} & top
        and all(wins[t] + 1 < fourth for t in (m.team_a_id, m.team_b_id))
    )
    last.status = "scheduled"
    last.score_a = last.score_b = last.winner_id = last.end_reason = None
    store.save(last)
    scoring.refresh_bracket(store)
    a_places = [m for m in store.all(Match) if m.source_a and m.source_a[0] == "A"]
    a_places += [m for m in store.all(Match) if m.source_b and m.source_b[0] == "A"]
    assert a_places and all(m.team_a_id and m.team_b_id for m in a_places)
    # but a game that could still change group A's top four keeps those games waiting
    counts = next(m for m in games if m.group == "A" and {m.team_a_id, m.team_b_id} & top)
    counts.status = "scheduled"
    store.save(counts)
    for m in a_places:
        fresh = store.get(Match, m.id)
        fresh.team_a_id = fresh.team_b_id = None
        store.save(fresh)
    scoring.refresh_bracket(store)
    assert all(
        not (store.get(Match, m.id).team_a_id and store.get(Match, m.id).team_b_id)
        for m in a_places
    )


def test_a_referee_starts_a_late_game_and_the_schedule_shows_the_new_times(
    client: TestClient, store: Store, admin: dict, monkeypatch
) -> None:
    seeded(store, 32)
    matches = store.all(Match)
    first = {
        c: min((m for m in matches if m.court == c), key=lambda m: m.scheduled_at)
        for c in range(1, 10)
    }
    start = first[1].scheduled_at
    set_clock(monkeypatch, start)
    for court, match in first.items():
        if court != 4 and match.scheduled_at == start:
            assert (
                client.post(f"/api/judge/matches/{match.id}/start", headers=admin).status_code
                == 200
            )
    create_staff(store, "court4", "4444", "judge", court=4)
    judge = login(client, "court4", "4444")
    set_clock(monkeypatch, start + 7 * MIN)  # 10:07: court 4's teams are ready now
    board = client.get("/api/judge/matches", headers=judge).json()
    assert board["current"]["id"] == first[4].id and board["waiting"] is None
    started = client.post(f"/api/judge/matches/{first[4].id}/start", headers=judge)
    assert started.status_code == 200 and started.json()["status"] == "in_progress"
    court4 = client.get("/api/public/schedule?court=4").json()
    second = next(m for m in court4 if m["status"] == "scheduled")
    expected = dt.datetime.fromisoformat(second["expected_at"])
    began = dt.datetime.fromisoformat(started.json()["started_at"])
    assert (
        expected
        >= began + 12 * MIN + CHANGEOVER
        > dt.datetime.fromisoformat(second["scheduled_at"])
    )
    everyone = client.get("/api/public/schedule").json()
    assert any(m["status"] == "scheduled" and m["expected_at"] is None for m in everyone)


def test_no_game_starts_into_sabha_unless_an_admin_says_so(
    client: TestClient, store: Store, admin: dict, monkeypatch
) -> None:
    seeded(store, 32)
    create_staff(store, "court1", "1111", "judge", court=1)
    judge = login(client, "court1", "1111")
    set_clock(monkeypatch, TIMING.sabha_start - 5 * MIN)  # 3:25 PM, court 1 far behind
    board = client.get("/api/judge/matches", headers=judge).json()
    assert board["sabha"] is True
    assert board["waiting"] == "Sabha starts at 3:30 PM: play this game after Sabha, from 4:30 PM"
    late = board["current"]
    refused = client.post(f"/api/judge/matches/{late['id']}/start", headers=judge)
    assert refused.status_code == 409 and "after Sabha" in refused.json()["detail"]
    anyway = client.post(
        f"/api/judge/matches/{late['id']}/start", headers=admin, json={"early": True}
    )
    assert anyway.status_code == 200
    set_clock(monkeypatch, TIMING.sabha_end)  # 4:30 PM: Sabha is over
    assert store.get(Match, late["id"]).status == "in_progress"
    board = client.get("/api/judge/matches", headers=judge).json()
    assert board["sabha"] is False


def test_an_admin_moves_one_game_and_the_games_after_it_follow(
    client: TestClient, store: Store, admin: dict, monkeypatch
) -> None:
    seeded(store, 32)
    matches = store.all(Match)
    court4 = sorted((m for m in matches if m.court == 4), key=lambda m: m.scheduled_at)
    first, second = court4[0], court4[1]
    set_clock(monkeypatch, first.scheduled_at - 60 * MIN)  # the morning, before play starts
    url = f"/api/admin/matches/{first.id}"
    later = first.scheduled_at + 13 * MIN
    moved = client.patch(url, headers=admin, json={"scheduled_at": later.isoformat()})
    assert moved.status_code == 200, moved.text
    assert dt.datetime.fromisoformat(moved.json()["scheduled_at"]) == later
    assert f"Court 4 also has {second.code} at 10:17 AM" in moved.json()["warnings"]
    court = client.get("/api/public/schedule?court=4").json()
    after = next(m for m in court if m["id"] == second.id)
    assert dt.datetime.fromisoformat(after["expected_at"]) == later + 12 * MIN + CHANGEOVER
    # onto a team's other game, or into Sabha: the admin is told
    team = first.team_a_id
    other = min(
        (m for m in matches if team in (m.team_a_id, m.team_b_id) and m.id != first.id),
        key=lambda m: m.scheduled_at,
    )
    clash = client.patch(url, headers=admin, json={"scheduled_at": other.scheduled_at.isoformat()})
    assert any(f"also plays {other.code}" in w for w in clash.json()["warnings"])
    sabha = client.patch(url, headers=admin, json={"scheduled_at": TIMING.sabha_start.isoformat()})
    assert any("runs into Sabha" in w for w in sabha.json()["warnings"])
    naive = client.patch(url, headers=admin, json={"scheduled_at": "2026-12-06T11:00:00"})
    assert naive.status_code == 400 and "time zone" in naive.json()["detail"]
    assert client.patch(url, headers=admin, json={}).status_code == 400
    # a game that has started stays where it is
    client.patch(url, headers=admin, json={"scheduled_at": first.scheduled_at.isoformat()})
    set_clock(monkeypatch, first.scheduled_at)
    assert client.post(f"/api/judge/matches/{first.id}/start", headers=admin).status_code == 200
    started = client.patch(url, headers=admin, json={"scheduled_at": later.isoformat()})
    assert started.status_code == 409 and "has not started" in started.json()["detail"]
