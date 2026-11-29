"""Simulate whole tournament days with late games, offline, and report what happens.

Never touches AWS: the app's own services on an in-memory store (MemoryStore below: the same
records and write conditions as DynamoDB, kept in a dict) and a simulated clock. Referees
behave as on the day: never start before a game's time, wait while a team is still on another
court, hold a game that would run into Sabha (no admin override), and sometimes a game's teams
are not ready and it starts late. Games run 7-12 minutes (30% go to the 12-minute clock).

    backend/.venv/bin/python tools/late_day_sim.py --teams 36 --scenario heavy --seed 1
    ... --rebalance       free courts take over a late court's next group game (an experiment)
    ... --fixed-length    expected times as first built (12-minute games), for comparison

Each run prints one JSON line of measurements (see `measure`).
"""

import argparse
import datetime as dt
import json
import random
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.api import judge as judge_api  # noqa: E402
from app.api.serializers import Lookup  # noqa: E402
from app.cli import seed_demo  # noqa: E402
from app.models import Match, Team  # noqa: E402
from app.services import bracket, scoring  # noqa: E402
from app.services.auth import create_staff  # noqa: E402
from app.services.schedule import day_timing  # noqa: E402
from app.services.tournament import get_tournament  # noqa: E402
from app.store import ConflictError, Record, Store  # noqa: E402


class MemoryStore(Store):
    """Store on a dict: items as DynamoDB would hold them, the same write conditions."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}
        self.table = self  # seed_demo writes through table.batch_writer()

    def batch_writer(self) -> "MemoryStore":
        return self

    def __enter__(self) -> "MemoryStore":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def put_item(self, Item: dict[str, Any], **_: Any) -> None:  # noqa: N803 - boto3's name
        self.items[(Item["pk"], Item["sk"])] = dict(Item)

    def delete_item(self, Key: dict[str, Any], **_: Any) -> None:  # noqa: N803
        self.items.pop((Key["pk"], Key["sk"]), None)

    def get(self, cls, record_id):
        item = self.items.get((cls.KIND, str(record_id)))
        return cls.from_item(item) if item else None

    def _query(self, pk: str, **extra: Any) -> list[dict[str, Any]]:
        return [v for (p, _), v in self.items.items() if p == pk]

    def exists(self, cls) -> bool:
        return any(p == cls.KIND for p, _ in self.items)

    def next_id(self, cls, count: int = 1) -> int:
        item = self.items.setdefault(
            ("COUNTER", cls.KIND), {"pk": "COUNTER", "sk": cls.KIND, "n": 0}
        )
        item["n"] += count
        return item["n"] - count + 1

    @staticmethod
    def _ok(old: dict | None, condition: str | None, names: dict, values: dict) -> bool:
        if not condition:
            return True
        for option in condition.split(" OR "):
            option = option.strip()
            if option.startswith("attribute_not_exists("):
                field = option[len("attribute_not_exists(") : -1]
                if old is None or field not in old:
                    return True
                continue
            left, _, right = option.partition(" = ")
            field = names.get(left, left)
            if old is not None and old.get(field) == values.get(right):
                return True
        return False

    def save(self, record: Record, *, create: bool = False, version: int | None = None) -> None:
        old = self.items.get((record.KIND, str(record.id)))
        if (
            create
            and old is not None
            or version is not None
            and (old or {}).get("version") != version
        ):
            raise ConflictError("condition failed")
        self.items[(record.KIND, str(record.id))] = record.to_item()

    def save_many(self, records) -> None:
        for record in records:
            self.items[(record.KIND, str(record.id))] = record.to_item()

    def delete(self, record: Record) -> None:
        self.items.pop((record.KIND, str(record.id)), None)

    def delete_kind(self, cls) -> None:
        for key in [k for k in self.items if k[0] == cls.KIND]:
            del self.items[key]

    def transact(self, writes: list[dict[str, Any]]) -> None:
        for write in writes:
            ((op, body),) = write.items()
            key = (
                (body["Item"]["pk"], body["Item"]["sk"])
                if op == "Put"
                else (body["Key"]["pk"], body["Key"]["sk"])
            )
            ok = self._ok(
                self.items.get(key),
                body.get("ConditionExpression"),
                body.get("ExpressionAttributeNames", {}),
                body.get("ExpressionAttributeValues", {}),
            )
            if not ok:
                raise ConflictError("transaction cancelled")
        for write in writes:
            ((op, body),) = write.items()
            if op == "Put":
                self.items[(body["Item"]["pk"], body["Item"]["sk"])] = dict(body["Item"])
            else:
                self.items.pop((body["Key"]["pk"], body["Key"]["sk"]), None)

    def tx_put(self, record, *, create=False, condition=None, names=None, values=None):
        put = {"Item": record.to_item()}
        if create:
            condition = "attribute_not_exists(pk)"
        if condition:
            put |= {
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names or {},
                "ExpressionAttributeValues": values or {},
            }
        return {"Put": put}

    def tx_delete(self, record):
        return {"Delete": {"Key": record.key}}

    def lock_owner(self, kind, value):
        return self.items.get((f"LOCK#{kind}", value), {}).get("owner")

    def tx_lock(self, kind, value, owner, replaces=None):
        put = {
            "Item": {"pk": f"LOCK#{kind}", "sk": value, "owner": owner},
            "ConditionExpression": "attribute_not_exists(pk)",
        }
        if replaces:
            put["ConditionExpression"] += " OR #o = :o"
            put["ExpressionAttributeNames"] = {"#o": "owner"}
            put["ExpressionAttributeValues"] = {":o": replaces}
        return {"Put": put}

    def tx_unlock(self, kind, value, owner):
        return {
            "Delete": {
                "Key": {"pk": f"LOCK#{kind}", "sk": value},
                "ConditionExpression": "attribute_not_exists(pk) OR #o = :o",
                "ExpressionAttributeNames": {"#o": "owner"},
                "ExpressionAttributeValues": {":o": owner},
            }
        }

    def hit(self, key, window, clock=None) -> int:
        return 1


DAY = dt.date(2026, 12, 6)
MIN = dt.timedelta(minutes=1)
FIXED = [False]  # --fixed-length was given
# share of games whose teams are not ready, and how late they are (minutes)
SCENARIOS = {
    "on_time": (0.0, (0, 0)),
    "mild": (0.10, (2, 8)),
    "heavy": (0.25, (5, 15)),
    "very_heavy": (0.40, (5, 20)),
    "one_court_10": (0.0, (0, 0)),  # court 4's game nearest 11:18 starts 10 minutes late
    "one_court_30": (0.0, (0, 0)),  # ... or 30 minutes late
}


def local(when: dt.datetime) -> str:
    return when.astimezone(dt.timezone(dt.timedelta(hours=-5))).strftime("%-I:%M %p")


class Day:
    def __init__(self, teams: int, scenario: str, seed: int, rebalance: bool = False) -> None:
        self.rebalance = rebalance  # free courts take over overdue games of late courts
        self.rng = random.Random(seed * 1000 + teams)  # noqa: S311 - a simulation
        self.share, self.late = SCENARIOS[scenario]
        self.scenario = scenario
        self.store = MemoryStore()
        seed_demo(self.store, teams, DAY)
        self.admin = create_staff(self.store, "sim-admin", "simulated-1", "admin")
        self.timing = day_timing(get_tournament(self.store), teams)
        self.now = min(m.scheduled_at for m in self.store.all(Match))
        scoring.now = lambda: self.now  # the simulated clock everywhere in the app
        self.ready_at: dict[int, dt.datetime] = {}  # when each game's teams are ready
        self.plan: dict[int, tuple[dt.datetime, dict]] = {}  # in-progress game -> (end, result)
        self.predictions: dict[int, list[tuple[dt.datetime, dt.datetime]]] = {}
        self.filled_at: dict[str, dt.datetime] = {}  # knockout game -> when its teams were known
        self.errors: list[str] = []
        self.waits: dict[str, int] = {}
        self.forced = None
        self.moved = 0
        if scenario.startswith("one_court_"):
            target = DAY_AT(11, 18)
            court4 = [m for m in self.store.all(Match) if m.court == 4 and m.phase == "group"]
            self.forced = min(court4, key=lambda m: abs(m.scheduled_at - target)).id

    def result(self) -> dict:
        winner = self.rng.choice("ab")
        if self.rng.random() < 0.3:  # the clock ends it
            if self.rng.random() < 0.4:
                return {
                    "score_a": 7,
                    "score_b": 7,
                    "end_reason": "clock_lead",
                    "sudden_death_winner": winner,
                }
            a, b = (9, 6) if winner == "a" else (6, 9)
            return {"score_a": a, "score_b": b, "end_reason": "clock_lead", "minutes": 12}
        loser = self.rng.randint(0, 10)
        a, b = (11, loser) if winner == "a" else (loser, 11)
        return {
            "score_a": a,
            "score_b": b,
            "end_reason": "reached_11",
            "minutes": self.rng.uniform(7, 11.5),
        }

    def lateness(self, match: dict) -> dt.timedelta:
        if self.forced is not None:
            minutes = int(self.scenario.rsplit("_", 1)[1])
            return minutes * MIN if match["id"] == self.forced else dt.timedelta(0)
        if self.rng.random() < self.share:
            return self.rng.randint(*self.late) * MIN
        return dt.timedelta(0)

    def step(self) -> bool:
        """One simulated minute on every court; False once every game is over."""
        for court in range(1, 10):
            try:
                board = judge_api.matches(self.admin, self.store, court)
            except Exception:
                self.errors.append(traceback.format_exc(limit=3))
                continue
            game = board["current"]
            if game is None:
                continue
            gid = game["id"]
            if game["status"] == "in_progress":
                end, body = self.plan.get(gid, (self.now, self.result()))
                if self.now >= end:
                    body = {k: v for k, v in body.items() if k != "minutes"}
                    try:
                        scoring.finish_match(self.store, gid, user=self.admin, **body)
                    except Exception:
                        self.errors.append(traceback.format_exc(limit=3))
                    self.plan.pop(gid, None)
                continue
            due = dt.datetime.fromisoformat(game["scheduled_at"])
            if board["waiting"] == "Waiting for an admin to confirm the bracket":
                bracket.confirm(self.store, self.admin)  # as an admin would, once it is ready
                continue
            if board["waiting"] and self.now >= due:
                key = (
                    "Sabha"
                    if board.get("sabha")
                    else "team on another court"
                    if "still playing" in board["waiting"]
                    else board["waiting"][:30]
                )
                self.waits[key] = self.waits.get(key, 0) + 1
                continue
            if board["waiting"] or self.now < due:
                continue
            if gid not in self.ready_at:  # first moment it could start: are the teams ready?
                self.ready_at[gid] = self.now + self.lateness(game)
            if self.now < self.ready_at[gid]:
                continue
            try:
                scoring.start_match(self.store, gid, self.admin)
            except Exception as exc:
                self.errors.append(f"start {game['code']} at {local(self.now)}: {exc}")
                continue
            body = self.result()
            minutes = body.get("minutes", 12 + (1 if body.get("sudden_death_winner") else 0))
            self.plan[gid] = (self.now + dt.timedelta(minutes=minutes), body)
        if self.rebalance:
            self.take_over()
        matches = self.store.all(Match)
        for m in matches:
            if (
                m.phase == "knockout"
                and m.team_a_id
                and m.team_b_id
                and m.code not in self.filled_at
            ):
                self.filled_at[m.code] = self.now
        if self.now.minute % 5 == 0:  # what the screens say about each game still to start
            look = Lookup(self.store, matches)
            for m in matches:
                if m.status == "scheduled" and m.id in look.expected:
                    self.predictions.setdefault(m.id, []).append((self.now, look.expected[m.id]))
        self.now += MIN
        return any(m.status in ("scheduled", "in_progress") for m in matches)

    def take_over(self) -> None:
        """A free court (nothing on it now, its own next game not due for 5 minutes) plays the
        longest-overdue group game of a court that is still busy, if both teams are free."""
        matches = self.store.all(Match)
        playing = {m.court for m in matches if m.status == "in_progress"}
        busy_teams = {
            t for m in matches if m.status == "in_progress" for t in (m.team_a_id, m.team_b_id)
        }
        waiting = sorted(
            (m for m in matches if m.status == "scheduled"), key=lambda m: m.scheduled_at
        )
        for court in range(1, 10):
            if court in playing:
                continue
            own = next((m for m in waiting if m.court == court), None)
            if own and own.scheduled_at <= self.now + 5 * MIN:
                continue
            for m in waiting:
                due_there = sum(
                    1 for w in waiting if w.court == m.court and w.scheduled_at <= self.now
                )
                if (
                    m.phase == "group"
                    and m.scheduled_at <= self.now
                    and m.court != court
                    and (m.court in playing or due_there >= 2)
                    and not {m.team_a_id, m.team_b_id} & busy_teams
                    and scoring.sabha_hold(self.store, m, self.now) is None
                ):
                    first = min(
                        (w for w in waiting if w.court == m.court), key=lambda w: w.scheduled_at
                    )
                    if first.id != m.id:
                        continue  # only a court's next game moves, so its order stays
                    from app.services.schedule import set_court

                    set_court(self.store, m.id, court)
                    self.moved += 1
                    playing.add(court)
                    break

    def run(self) -> dict:
        end = self.now + dt.timedelta(hours=11)
        while self.now < end and self.step():
            pass
        return measure(self)


def DAY_AT(hour: int, minute: int) -> dt.datetime:  # noqa: N802 - a time on the day, in UTC
    return dt.datetime(2026, 12, 6, hour + 5, minute, tzinfo=dt.UTC)


def measure(day: Day) -> dict:
    store, timing = day.store, day.timing
    matches = store.all(Match)
    teams = {t.id: t for t in store.all(Team)}
    played = [m for m in matches if m.status == "completed" and m.started_at]
    group = [m for m in played if m.phase == "group"]
    late = [(m.started_at - m.scheduled_at) / MIN for m in played]
    grace = scoring.EARLY_GRACE
    in_sabha = [
        m.code
        for m in played
        if m.started_at < timing.sabha_end - grace and m.ended_at > timing.sabha_start
    ]
    after_sabha = [m.code for m in group if m.started_at >= timing.sabha_end - grace]
    r16 = [m for m in played if m.code.startswith("R16")]
    left = [m.code for m in matches if m.status in ("scheduled", "in_progress")]
    # each team's day: shortest rest, three games close together, lunch cut short
    min_rest, three_close, lunch_cut = 999.0, 0, []
    for tid, team in teams.items():
        mine = sorted(
            (m for m in group if tid in (m.team_a_id, m.team_b_id)), key=lambda m: m.started_at
        )
        gaps = [(b.started_at - a.ended_at) / MIN for a, b in zip(mine, mine[1:], strict=False)]
        if gaps:
            min_rest = min(min_rest, min(gaps))
        three_close += sum(1 for g1, g2 in zip(gaps, gaps[1:], strict=False) if g1 < 8 and g2 < 8)
        if team.lunch_start:
            lunch_end = team.lunch_start + dt.timedelta(minutes=51)
            eaten = sum(
                max(0.0, (min(m.ended_at, lunch_end) - max(m.started_at, team.lunch_start)) / MIN)
                for m in mine
            )
            if eaten > 0:
                lunch_cut.append(round(eaten))
    # how good the "about h:mm" was 15-30 minutes ahead
    errors, signed = [], []
    for m in played:
        ahead = [
            p for t, p in day.predictions.get(m.id, []) if 15 * MIN <= m.started_at - t <= 30 * MIN
        ]
        if ahead:
            errors.append(abs((m.started_at - ahead[-1]) / MIN))
            signed.append((m.started_at - ahead[-1]) / MIN)
    shown_late = sum(
        1
        for m in played
        if any((p - m.scheduled_at) >= 3 * MIN for _, p in day.predictions.get(m.id, []))
    )
    r16_wait = {
        code: round((m.started_at - m.scheduled_at) / MIN)
        for m in r16
        for code in [m.code]
        if m.started_at > m.scheduled_at + 2 * MIN
    }
    group_done = max((m.ended_at for m in group), default=None)
    filled_before_group_done = sum(
        1
        for code, t in day.filled_at.items()
        if code.startswith("R16") and group_done and t < group_done
    )
    final = max((m.ended_at for m in played), default=None)
    return {
        "teams": len([t for t in teams.values() if t.team_number]),
        "scenario": day.scenario,
        "games_played": len(played),
        "games_left": left,
        "errors": day.errors[:5],
        "error_count": len(day.errors),
        "group_play_ends": local(group_done) if group_done else None,
        "group_games_after_sabha": after_sabha,
        "games_overlapping_sabha": in_sabha,
        "r16_first_start": local(min(m.started_at for m in r16)) if r16 else None,
        "r16_late_minutes": r16_wait,
        "r16_filled_before_group_play_ended": filled_before_group_done,
        "day_ends": local(final) if final else None,
        "late_start_minutes": {
            "games_3plus": sum(1 for x in late if x >= 3),
            "games_10plus": sum(1 for x in late if x >= 10),
            "max": round(max(late, default=0)),
            "mean": round(sum(late) / len(late), 1) if late else 0,
        },
        "teams_rest": {
            "shortest_gap_min": round(min_rest, 1),
            "three_games_close_together": three_close,
        },
        "lunch_cut": {"teams": len(lunch_cut), "max_minutes": max(lunch_cut, default=0)},
        "screens_showed_running_late": shown_late,
        "prediction_15_30_min_ahead": {
            "games": len(errors),
            "mean_error_min": round(sum(errors) / len(errors), 1) if errors else None,
            "off_by_5plus": sum(1 for e in errors if e >= 5),
            "started_2plus_before_shown": sum(1 for e in signed if e <= -2),
            "started_5plus_after_shown": sum(1 for e in signed if e >= 5),
        },
        "referee_waits": day.waits,
        "rebalance": day.rebalance,
        "games_moved_to_free_courts": day.moved,
        "fixed_length": FIXED[0],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--teams", type=int, default=36)
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), default="heavy")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--rebalance", action="store_true", help="free courts take over late games")
    parser.add_argument(
        "--fixed-length", action="store_true", help="expected times assume 12-minute games"
    )
    args = parser.parse_args()
    if args.fixed_length:  # the first estimate: every game the full 12 minutes, 3 between
        from app.services import projection

        projection.typical_length = lambda matches, longest: longest
        projection.CHANGEOVER = 3 * MIN
        FIXED[0] = True
    print(json.dumps(Day(args.teams, args.scenario, args.seed, args.rebalance).run()), flush=True)


if __name__ == "__main__":
    main()
