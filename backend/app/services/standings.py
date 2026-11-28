from collections import Counter
from typing import Any

from app.models import Match, Team
from app.services.tournament import get_tournament
from app.store import Store
from app.tournament.ranking import rank_teams


def settled_groups(matches: list[Match], tables: dict[str, dict[str, Any]]) -> set[str]:
    """Groups whose top four (who, and in what order) can no longer change: every game is
    played, or the only games left are between teams that would still have fewer wins than the
    fourth-placed team after winning all of them (owner, 2026-11-28: the bracket does not wait
    for a game that cannot change it). Wins rank first and the top four's own results are
    final, so neither who is in the top four nor their order can move."""
    settled = set()
    for group, table in tables.items():
        left = [
            m
            for m in matches
            if m.phase == "group" and m.group == group and m.status != "completed"
        ]
        if not left:
            settled.add(group)
            continue
        rows = table["rows"]
        if len(rows) <= 4:
            continue
        top = rows[:4]
        to_play = Counter(t for m in left for t in (m.team_a_id, m.team_b_id) if t)
        if any(row["team_id"] in to_play for row in top):
            continue
        wins = {row["team_id"]: row["wins"] for row in rows}
        fourth = min(row["wins"] for row in top)
        if all(wins.get(team, 0) + games < fourth for team, games in to_play.items()):
            settled.add(group)
    return settled


def group_standings(
    store: Store, teams: list[Team] | None = None, matches: list[Match] | None = None
) -> dict[str, dict[str, Any]]:
    """Each group ranked by the rules (ranking.py), keyed by team number."""
    seed = get_tournament(store).draw_seed or 0
    teams = [t for t in (store.all(Team) if teams is None else teams) if t.group]
    matches = [m for m in (store.all(Match) if matches is None else matches) if m.phase == "group"]
    out: dict[str, dict[str, Any]] = {}
    for group in sorted({t.group for t in teams if t.group}):
        members = {t.team_number: t for t in teams if t.group == group}
        number_of = {t.id: n for n, t in members.items()}
        games = [m for m in matches if m.group == group]
        done = [m for m in games if m.status == "completed"]
        results = [
            {
                "team_a": number_of[m.team_a_id],
                "team_b": number_of[m.team_b_id],
                "score_a": m.score_a,
                "score_b": m.score_b,
                "end_reason": m.end_reason,
                "seconds": m.seconds,
            }
            for m in done
            if m.team_a_id in number_of and m.team_b_id in number_of
        ]
        played = Counter(n for r in results for n in (r["team_a"], r["team_b"]))
        rows = []
        for row in rank_teams(sorted(members), results, seed=seed):
            team = members[row["team"]]
            rows.append(
                {
                    **row,
                    "team": None,
                    "team_id": team.id,
                    "team_number": team.team_number,
                    "team_name": team.name,
                    "played": played[row["team"]],
                    "losses": played[row["team"]] - row["wins"],
                }
            )
        out[group] = {
            "complete": bool(games) and len(done) == len(games),
            "played": len(done),
            "total": len(games),
            "rows": rows,
        }
    return out
