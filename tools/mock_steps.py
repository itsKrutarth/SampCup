"""A mock tournament in steps (owner, 2026-11-29): the day is set up with the site's clock
standing at a time; look around, then move the clock or play up to a time, one step at a time.

    export MOCK_ADMIN_PASSWORD=...
    python tools/mock_steps.py https://sampcup.com setup --at 09:00   # teams, draw, schedule
    python tools/mock_steps.py https://sampcup.com setup --at 09:00 --teams-only  # admin draws
    python tools/mock_steps.py https://sampcup.com clock --at 09:45   # move the standing clock
    python tools/mock_steps.py https://sampcup.com play --until 12:00 [--speed 30] [--late 0.15]

Between steps the clock stands still (a mock clock at 0x speed, marked "Mock" in the header),
so nothing starts unless `play` runs, and a game on court when a step ends stays on court.
Times are venue times on the tournament's date. Take a snapshot first and restore it
afterwards with tools/mock_restore.py, as with tools/mock_tournament.py.
"""

import argparse
import datetime as dt
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mock_tournament as mock  # noqa: E402
from dummy_run import Api  # noqa: E402


def venue(table: str, hhmm: str) -> dt.datetime:
    """A venue time on the tournament's date, in UTC."""
    store = mock.backend_store(table)  # also puts the backend on the import path
    from app.services.tournament import get_tournament, local_to_utc

    tournament = get_tournament(store)
    if tournament.event_date is None:
        raise SystemExit("Set the tournament date first (Admin > Overview)")
    return local_to_utc(tournament, tournament.event_date, hhmm)


def site_now(table: str) -> dt.datetime:
    """The time the site shows now (the mock clock while one is set)."""
    store = mock.backend_store(table)
    from app.services.tournament import get_tournament, tournament_time

    return tournament_time(get_tournament(store), dt.datetime.now(dt.UTC))


def stand(table: str, at: dt.datetime) -> None:
    """The site's clock stands at `at` until the next step."""
    mock.start_mock_clock(table, at, time.time(), 0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("command", choices=("setup", "clock", "play"))
    parser.add_argument("--at", help="setup, clock: the venue time the clock stands at (HH:MM)")
    parser.add_argument("--until", help="play: the venue time to play up to (HH:MM)")
    parser.add_argument("--speed", type=float, default=30, help="play: times real time")
    parser.add_argument("--late", type=float, default=0.0, help="play: share of games late")
    parser.add_argument(
        "--teams-only", action="store_true", help="setup: no check-in, draw or schedule"
    )
    parser.add_argument("--admin", default="mock-admin")
    parser.add_argument("--table", default="sampcup-prod")
    args = parser.parse_args()
    admin = Api(args.base)
    _, login = admin.call(
        "POST",
        "/auth/staff-login",
        {"username": args.admin, "password": os.environ["MOCK_ADMIN_PASSWORD"]},
    )
    admin.token = login["token"]

    if args.command in ("setup", "clock"):
        if not args.at:
            raise SystemExit("Give --at HH:MM")
        if args.command == "setup":
            mock.set_up(admin, args.table, teams_only=args.teams_only)
        stand(args.table, venue(args.table, args.at))
        print(f"  ok  the clock stands at {args.at} (Mock); nothing is played until the next step")
        return

    if not args.until:
        raise SystemExit("Give --until HH:MM")
    start, end = site_now(args.table), venue(args.table, args.until)
    if end <= start:
        raise SystemExit(f"The clock is already at or past {args.until}")
    wall = time.time()
    mock.start_mock_clock(args.table, start, wall, args.speed)
    deadline = wall + (end - start).total_seconds() / args.speed
    print(
        f"  ..  playing to {args.until} at {args.speed:g}x ({(deadline - wall) / 60:.1f} real min)"
    )

    def report() -> None:  # progress every 20 seconds, to spot a stall at once
        while time.time() < deadline:
            time.sleep(20)
            from app.models import Match

            matches = mock.backend_store(args.table).all(Match)
            done = sum(m.status == "completed" for m in matches)
            due = [
                m
                for m in matches
                if m.status == "scheduled" and m.scheduled_at <= site_now(args.table)
            ]
            print(
                f"  ..  {site_now(args.table):%H:%M} mock: {done} games done, {len(due)} due and waiting",
                flush=True,
            )

    threading.Thread(target=report, daemon=True).start()
    with ThreadPoolExecutor(9) as pool:
        played = sum(
            pool.map(
                lambda court: mock.play_court(
                    args.base,
                    admin.token,
                    court,
                    args.speed,
                    start,
                    wall,
                    args.late,
                    deadline,
                    confirm_bracket=False,  # the admins confirm it (Admin > Schedule)
                ),
                range(1, 10),
            )
        )
    stand(args.table, end)
    print(f"  ok  {played} games finished in this step; the clock stands at {args.until} (Mock)")


if __name__ == "__main__":
    main()
