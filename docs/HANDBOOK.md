# SampCup Handbook: the app as built

This file explains the whole SampCup application, so a new person or a new Claude session can
understand it and carry on without re-reading every file. It was written on 2026-12-07, the day
after the tournament (Sunday, December 6, 2026). After it was written the app was being wound
down.

- **This file** covers *this* app: what it does, how every part works and why, how it was run.
- **[BLUEPRINT.md](BLUEPRINT.md)** covers how to build the *next* app (another SAMP Cup, or
  another sport such as volleyball) from only the new tournament's rules.
- **[TRACKER.md](TRACKER.md)** is the build diary up to 2026-11-29 (later history is in §20 here).
- **[DEPLOY.md](DEPLOY.md)** is the short AWS command reference.
- **`Tournament Resources/02_TOURNAMENT_RULES.md`** is the locked tournament format.
  Docs `01` and `03` there are **partly outdated**: they describe the first plan (Postgres,
  Lightsail, Server-Sent Events, team logins, MISID). The code and this handbook win.

Names: this repo is public, so people are called by role here ("the owner", "an admin", "a
judge"). No real names, emails, phone numbers or AWS account ids belong in the repo.

---

## Contents
1. [What the app is](#1-what-the-app-is)
2. [State at shutdown](#2-state-at-shutdown-2026-12-07)
3. [Repository map](#3-repository-map)
4. [Architecture](#4-architecture)
5. [The tournament format the app runs](#5-the-tournament-format-the-app-runs)
6. [Backend](#6-backend)
7. [Data model (DynamoDB)](#7-data-model-dynamodb)
8. [API reference](#8-api-reference)
9. [The game engine: from draw to champion](#9-the-game-engine-from-draw-to-champion)
10. [Real-time updates without refreshing](#10-real-time-updates-without-refreshing)
11. [Frontend: look, layout, every page](#11-frontend-look-layout-every-page)
12. [Roles and permissions](#12-roles-and-permissions)
13. [Registration import (the Excel file)](#13-registration-import-the-excel-file)
14. [Accounts, partners and teams](#14-accounts-partners-and-teams)
15. [The backup Google Sheet](#15-the-backup-google-sheet)
16. [Infrastructure on AWS (Terraform)](#16-infrastructure-on-aws-terraform)
17. [CI and the release process](#17-ci-and-the-release-process)
18. [Local development and tests](#18-local-development-and-tests)
19. [Mock tournaments, load tests, simulations](#19-mock-tournaments-load-tests-simulations)
20. [History and key decisions](#20-history-and-key-decisions)
21. [Game day, 2026-12-06](#21-game-day-2026-12-06)
22. [Runbook: running a tournament day](#22-runbook-running-a-tournament-day)
23. [Shutting down and bringing back](#23-shutting-down-and-bringing-back)
24. [Known leftovers and ideas not built](#24-known-leftovers-and-ideas-not-built)
25. [Working agreement: the owner's role, Claude's role](#25-working-agreement-the-owners-role-claudes-role)

---

## 1. What the app is

**SAMP Cup 2026** was a one-day doubles pickleball tournament for BAPS youth in New England
(Yuvak Mandal, age 22-35), on 9 courts at a rented venue (Rt. 12 Pickle, West Boylston, MA).
"Samp" means unity in Gujarati; the tagline is **"Unity in every rally"**.

The app at **https://sampcup.com** ran the whole event:

| Who | What they did in the app |
|---|---|
| Players (~70 registered) | Created an account from their registration, invited a partner from their own center, saw their team, games, opponents, lunch time and results live on their phone |
| Spectators, parents | Followed the schedule, live scores, standings and bracket with no login |
| 9 judges (one per court) | Ran each game on a phone: start, 12-minute timer, points, timeouts, injury stop, final result, forfeit; worked offline and resent |
| Admins | Imported registrations, managed players, teams, check-in, the draw, the schedule, delays, court moves, the bracket confirmation, corrections, announcements, staff accounts |
| Volunteers | Read the staff-only volunteer guidelines |
| The big TV at the venue | Showed `sampcup.com/live`: every court's live score and clock, read-only |

It is a phone-first web app (installable as a PWA), served from AWS on a near-zero budget,
built and operated by the owner with Claude (Claude Code) writing the code and running the
infrastructure through Terraform.

---

## 2. State at shutdown (2026-12-07)

**Everything was shut down on 2026-12-07, at the owner's request.**

- **AWS: nothing remains.** All three Terraform layers were destroyed: the app (site,
  CloudFront, Lambda, DynamoDB with all data, alarms, dashboard), the foundation (Route 53 zone,
  certificate, log group) and the bootstrap state bucket. Leftovers from early console tests
  (a test Lambda role and policy, an RDS monitoring role, two log groups, Resource Explorer
  indexes) were deleted too. Only AWS's built-in Support and TrustedAdvisor roles remain
  (every account has them), and the owner was to delete the CLI user `mac` in the console.
- **Data: not kept** by decision. The tournament's record is the **backup Google Sheet**
  (§15), which kept its last copy of the finished day. All table snapshots were deleted.
- **Domain:** sampcup.com stays registered at Namecheap, but its nameservers still point to the
  deleted Route 53 zone, so it no longer resolves. Set them back to Namecheap's own DNS (or let
  the domain lapse) before reusing it.
- **Code:** everything is on GitHub `main` (last app deploy was commit `743947d`). The laptop
  clone in `~/dev` was deleted; the old copy in the shared OneDrive folder was left alone.
- **To run it again** there is no state to resume: follow "New AWS account" in §23 (bootstrap,
  foundation, deploy), then create an admin and start fresh.

---

## 3. Repository map

```
SampCup/
├── CLAUDE.md                  Rules for Claude sessions (read first)
├── README.md                  Short intro, local run, checks
├── docker-compose.yml         Local stack: DynamoDB Local + API + Vite dev server
├── docs/
│   ├── HANDBOOK.md            This file
│   ├── BLUEPRINT.md           How to build the next app
│   ├── TRACKER.md             Build diary (to 2026-11-29)
│   └── DEPLOY.md              AWS commands
├── Tournament Resources/      The tournament design (before the app)
│   ├── 00..05_*.md            Spec, rules (02 is the locked format), decisions
│   ├── sampcup_scheduler.py   OR-Tools CP-SAT scheduler (one day, 32-42 teams)
│   ├── check_schedule.py      Rule checker for a generated day
│   ├── simulate_tournament.py 200 random tournaments per team count
│   ├── ranking.py             Standings rules (byte-identical copy in the backend)
│   └── sampcup_40team_*.csv   Example outputs, flowcharts
├── backend/                   FastAPI app (Python 3.12), runs on Lambda
│   ├── app/
│   │   ├── main.py            App factory, middleware (origin secret, cache, headers, logs)
│   │   ├── lambda_handler.py  Mangum adapter (Lambda entry point)
│   │   ├── cli.py             create-admin, create-judges, reset-data, seed-demo, create-table
│   │   ├── models.py          Every record type (dataclasses)
│   │   ├── store.py           DynamoDB access: reads, versioned writes, locks, counters, rate limits
│   │   ├── core/              config.py (settings), security.py (scrypt, tokens)
│   │   ├── api/               Routers: public, registration, auth, judge, crew, admin; deps; serializers
│   │   ├── services/          Business logic (see §6)
│   │   ├── tournament/        ranking.py (rules), templates.py (loads schedules)
│   │   └── schedule_data/     teams_32.json .. teams_42.json (precomputed days)
│   └── tests/                 pytest on moto (fake AWS); 135 tests; 90% coverage gate
├── frontend/                  React 19 + Vite + TypeScript
│   ├── index.html             Meta, icons, manifest
│   ├── public/                brand/ images, icons, manifest.webmanifest
│   └── src/
│       ├── App.tsx            Routes
│       ├── styles.css         The whole design system (one file)
│       ├── components/        Layout, MatchCard, CourtBoard, Ticker, Standings, Intro, ...
│       ├── lib/               api, live (polling), queue (judge offline), auth, clock, ...
│       └── pages/             Home, Schedule, Standings, Bracket, TeamPage, Join, Logins,
│                              PlayerHome, Judge, Live, Display, Rules, Guidelines, admin/*
├── infra/
│   ├── bootstrap/             Terraform: state bucket (once per account)
│   ├── foundation/            Terraform: Route 53 zone, certificate, API log group (long-lived)
│   ├── terraform/             Terraform: the app (S3, CloudFront, Lambda, DynamoDB, alarms)
│   ├── build.sh               Builds api.zip (arm64) and frontend/dist
│   ├── deploy.sh              build + terraform plan|apply
│   ├── destroy.sh             tears the app layer down
│   ├── foundation.sh          terraform for the foundation layer
│   └── ops.sh                 status | logs | errors | cost
├── tools/
│   ├── export_schedules.py    Writes backend/app/schedule_data from the scheduler
│   ├── snapshot.py            Save/restore every item of the table
│   ├── mock_tournament.py     Plays a whole fake day on a deployed site, fast clock
│   ├── mock_steps.py          Same, step by step with a standing clock
│   ├── mock_restore.py        Restores a snapshot, keeping real people's changes
│   ├── dummy_run.py           Full dummy tournament + load against an empty deployment
│   ├── late_day_sim.py        Offline simulation of late games (no AWS)
│   └── backup-sheet/          Google Apps Script (Code.gs) + README for the backup sheet
└── .github/workflows/ci.yml   CI
```

---

## 4. Architecture

```
            Phones, laptops, the venue TV
                       │  HTTPS (sampcup.com, www → 301 to apex)
                       ▼
     ┌──────────────── CloudFront (PriceClass_100) ────────────────┐
     │ viewer-request function: www redirect; paths without a "."  │
     │ get /index.html (single-page app routing)                   │
     │                                                             │
     │  /*            → S3 bucket (private, Origin Access Control) │
     │  /api/public/* → Lambda function URL, cached 3 s per URL    │
     │  /api/*        → Lambda function URL, never cached          │
     │  adds header x-origin-verify: <48-char secret>              │
     └───────────────┬───────────────────────────────┬─────────────┘
                     │                               │
                     ▼                               ▼
          S3: built React site          Lambda "sampcup-prod-api"
          (hashed assets cached          Python 3.12, arm64, 1769 MB, 15 s
           1 year; index.html            FastAPI via Mangum
           revalidated every time)       checks the secret header (hmac)
                                                     │
                                                     ▼
                                    DynamoDB "sampcup-prod" (on-demand,
                                    PITR 35 days, TTL on sessions/rate items)
                                                     │
                     CloudWatch Logs (30 days) ◄─────┘  one JSON line per request
                     Alarms (4) → SNS topic → email (if subscribed)
                     Dashboard "sampcup-prod"
```

Why this shape (owner's rules, 2026-11-17): serverless and free-tier first, nothing that costs
money while idle (no API Gateway, no VPC, no NAT, no server), everything in Terraform, logs and
alarms always on, and the whole app can be torn down and brought back with two commands.

**The one hard limit:** the AWS account allows **10 Lambda runs at once** (new-account
default; the owner chose not to ask for more). Everything about live updates is designed
around it: phones poll URLs that CloudFront caches for 3 seconds, so hundreds of phones cost
about one Lambda call per URL per 3 seconds (§10).

**Time:** everything is stored in UTC and shown in the venue's zone `America/New_York`.

---

## 5. The tournament format the app runs

The locked format is in `Tournament Resources/02_TOURNAMENT_RULES.md`. In short:

**Day plan** (also in `frontend/src/lib/brand.ts` `DAY_PLAN`, shown on the home page):

| Time | What |
|---|---|
| 9:00 AM | Breakfast and check-in |
| 9:45 AM | Aarti |
| 10:00 AM | First serve: group play on 9 courts |
| 12-2 PM | Rolling lunch: each team gets a 51-minute break (3 empty slots) |
| 3:30-4:30 PM | Sabha (no games; standings and bracket confirmed meanwhile) |
| 4:30 PM | Round of 16 (8 courts), 4:47 quarterfinals, 5:21 semifinals |
| 5:55 PM | Best-of-3 Final, games at 5:55 / 6:10 / 6:25 (game 3 only at 1-1) |
| 7:00 PM | Wrap-up |

**Teams:** doubles, two players from the **same center**. 32 to 42 teams (42 is the cap: 43
cannot get 8 games each before Sabha); extra teams go on a waitlist.

**Groups:** after check-in a random draw numbers the teams 1..N; the numbers fill 4 groups
(A-D) of consecutive numbers, as even as possible. Every team plays **at least 8 group games**
inside its group (a group of 8 has only 7 opponents, so one rematch is added).

**Rest rules** (enforced by the scheduler): at most 2 games in a row for any team, all day;
no wait longer than lunch (51 minutes) between a team's games or before its first game (first
game by 10:51); every team gets a 51-minute lunch inside 12:00-2:00.

**Slots:** 17 minutes (12 minutes of play + 5 minutes changeover), 9 courts.

**Game rules** (from the official rules, with the owner's changes of 2026-11-28):
- First to **11**, no win by 2. A **12-minute** clock: when it ends the leader wins; if tied,
  the **next point wins** (sudden death, recorded as one point added to the winner).
- One **30-second timeout** per team per game (timer stops; not counted in game time).
- The referee may stop the clock for an injury, for as long as needed.
- Forfeit: recorded **11-0**, counted as 12:00 of game time.

**Standings** (per group, `ranking.py`): 1) most wins, 2) most points scored, 3) lowest
average game time (real seconds to the 11th point; 720 s when the clock ended it or for a
forfeit), 4) fewest points allowed, 5) head-to-head (only when exactly two teams are still
tied), 6) a seeded random draw (the draw seed, so it is repeatable). Each row says which step
placed it below the team above (`decided_by`).

**Knockout:** top 4 of each group (16 teams). Round of 16 pairings keep teams from one group
apart until the semifinals: A1-B4, C2-D3, D1-C4, B2-A3, C1-D4, A2-B3, B1-A4, D2-C3. Then QF
(winners of R16-1/2, 3/4, 5/6, 7/8), SF, and the best-of-3 Final on court 1 (games F-1, F-2,
F-3; F-3 is cancelled when one team wins the first two). Court 9 is free from 4:30; courts
free up round by round (court release table in doc 02).

**Sabha comes first:** no game may run into Sabha (§9.5).

---

## 6. Backend

FastAPI app in `backend/app`, three layers:

1. **`api/`** routers: validate input (pydantic models), check the caller's role
   (`deps.py`), call a service, shape the answer (`serializers.py`).
2. **`services/`** business rules, one module per area. They raise `ServiceError`
   (400), `NotFound` (404), `Conflict` (409); `main.py` turns them into `{"detail": "..."}`.
3. **`store.py`** the only code that talks to DynamoDB.

### 6.1 Services

| Module | Responsibility |
|---|---|
| `tournament.py` | The single TOURNAMENT record (created on first read), the **mock clock** (`tournament_time`: real time, or a mock run's fast clock, self-expiring after 6 h), `local_to_utc` |
| `auth.py` | Staff login, sessions (`new_session`, `session_for`, `logout`, `end_sessions`), staff creation/update, username locks |
| `accounts.py` | Player account claim (name + registration email), player login, admin set/release of a player login, password rules |
| `players.py` | Registration import (§13), volunteers list, player removal, set center |
| `teams.py` | Partner requests (invite, accept, decline, cancel), team-name locks, team cap/waitlist, admin team create/update/delete |
| `schedule.py` | Draw, schedule generation from templates, lock/clear, `save_match` (versioned write), court change, single-game time move with warnings, whole-day delay (games **and lunches**), `day_timing` |
| `scoring.py` | Start rules, timeouts, injury stop/resume, live score, finish, forfeit, admin correct/reset, backup-sheet results, audit, bracket refresh, champion |
| `standings.py` | Group tables through `ranking.py`; `settled_groups` (a group whose top 4 can no longer change) |
| `bracket.py` | Admin confirmation of Round of 16 games; what is hidden from the public |
| `projection.py` | Expected start of every game not started ("Running late · about h:mm") |
| `sheet_import.py` | Takes back rows from the backup Google Sheet (§15) |
| `errors.py` | `ServiceError`, `NotFound`, `Conflict` |

### 6.2 Middleware (`main.py`)

Every request:
1. If `ORIGIN_SECRET` is set (production), the `x-origin-verify` header must match it
   (`hmac.compare_digest`), else **403**. So the Lambda URL is useless without CloudFront.
2. Unhandled exceptions become a 500 `"Something went wrong. Please try again."` and are
   logged with the path.
3. `GET /api/public/*` answers with status 200 get
   `Cache-Control: public, max-age=0, s-maxage=3, stale-while-revalidate=10, stale-if-error=60`
   (CloudFront keeps them 3 s, may serve the last copy for 10 s while refreshing and for 60 s
   if the API fails). Everything else gets `no-store`.
4. Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
   `Referrer-Policy: same-origin`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`.
5. One JSON log line: `{"method","path","status","ms","request_id"}`; level ERROR for 5xx.
   CloudWatch Logs Insights reads the fields directly (`ops.sh errors`).

API docs (`/api/docs`) exist only outside production.

### 6.3 Security details

- **Passwords:** scrypt (N=2^14, r=8, p=1, 16-byte salt), stored as
  `scrypt$N$r$p$salt$digest`. A login for a missing user is checked against `DUMMY_HASH` so
  it takes the same time.
- **Sessions:** a random 32-byte token (bearer token in `Authorization`); only its SHA-256 is
  stored (SESSION item, id = digest) with `expires_at` (20 hours) and a DynamoDB `ttl`.
  The browser keeps the token in `localStorage` (`sampcup-auth`).
- **Temporary passwords:** when an admin sets a password, `must_change_password` is set; the
  API refuses everything but the change-password call until the user picks their own.
- **Rate limits** (`deps.py`, counters in DynamoDB via `store.hit`, fixed windows, expired by
  TTL). Players at the venue share one Wi-Fi IP, so logins count per IP *and* account:

  | Rule | Limit | Used by |
  |---|---|---|
  | `LOGIN_PER_ACCOUNT` | 10 per 5 min per IP + username | player and staff login |
  | `LOGIN_PER_IP` | 300 per 5 min | player and staff login |
  | `REGISTRATION_PER_IP` | 300 per 10 min | account claim, partner invitations |

  The client IP is the entry CloudFront added to `X-Forwarded-For` (second from the end).
- **Privacy in the API:** player emails and registration columns are admin-only. A player
  sees only players of **their own center** (to pick a partner); two players with the same
  name get an email hint like `abc…@gmail.com`, never the address. Team counts are not shown
  on public pages. Unconfirmed Round of 16 teams are hidden from non-admins.

### 6.4 Concurrency

- **Version check on games:** every MATCH has `version`; `save_match` writes only if the
  stored version is the one read (`ConditionExpression #v = :v`), else 409 "This game was just
  changed on another device". Two phones scoring the same game cannot overwrite each other.
- **Uniqueness by lock items:** `LOCK#USERNAME/<name>`, `LOCK#PLAYERNAME/<username>`,
  `LOCK#TEAMNAME/<name key>`; written in the same DynamoDB transaction as the record, with
  `attribute_not_exists(pk)`, so two people can't take one name.
- **Ids:** `COUNTER/<KIND>` items, `ADD n :count` (atomic), `next_id(kind, count)`.
- **Idempotent judge actions:** a repeated start, timeout, stop or identical final (an offline
  retry) returns the game unchanged instead of failing.
- **Bracket refresh** retries up to 3 times if two results land at once.

### 6.5 Settings (`core/config.py`, environment variables)

| Variable | Default | Production |
|---|---|---|
| `APP_ENV` | development | production (requires `ORIGIN_SECRET`) |
| `TABLE_NAME` | sampcup-local | sampcup-prod |
| `AWS_REGION` | us-east-1 | us-east-1 |
| `DYNAMODB_ENDPOINT` | none | none (local: `http://dynamodb:8000`) |
| `ORIGIN_SECRET` | none | Terraform `random_password` (48 chars) |
| `SESSION_HOURS` | 20 | 20 |

### 6.6 CLI (`python -m app.cli`, with AWS credentials and `TABLE_NAME`)

| Command | Does |
|---|---|
| `create-admin <username>` | Asks for a password, creates an admin |
| `create-judges [--courts 9]` | `court1`..`court9` judges with random PINs (printed once; temporary) |
| `reset-data --yes [--keep-staff] [--event-date YYYY-MM-DD]` | Deletes all tournament data |
| `seed-demo [--teams 40]` | Made-up players and teams (never real data) on an empty table |
| `create-table` | DynamoDB Local only |

---

## 7. Data model (DynamoDB)

One table. Every item: `pk` = record kind, `sk` = id (as a string). A whole kind is read with
one consistent `Query` on `pk` and filtered in Python: the tournament is a few hundred small
items, so this is simple and fast. Dates are ISO strings (UTC).

| Kind (`pk`) | Fields (main) | Notes |
|---|---|---|
| `TOURNAMENT` (id 1) | name, subtitle (red ribbon), venue_name, venue_address, age_group, contacts, volunteer_guidelines, event_date, timezone, registration_open, team_cap (32-42), draw_seed, schedule_locked, mock_started_at, mock_day_start, mock_speed, backup_sheet_url, bracket_confirmed[], bracket_confirmed_at, bracket_confirmed_by | Contacts and guidelines live here (not in git) because they name organizers |
| `PLAYER` | first_name, last_name, center, email, email_key, mis_id, baps_id, card_name, registered_at, zone, region, gender, tshirt_size, active, team_id, username, password_hash, must_change_password | `email_key` = first 32 hex of SHA-256 of the casefolded email |
| `VOLUNTEER` | same identity columns as PLAYER | Rows with Volunteer = Yes; the list follows the latest file |
| `TEAM` | name, name_key, center, status (active/waitlist/withdrawn), checked_in, team_number, group, lunch_start, created_at | `password_hash` is unused (old team logins) |
| `REQUEST` | from_player_id, to_player_id, team_name, name_key, status (pending/accepted/declined/cancelled), created_at, resolved_at | A partner invitation; holds the team name lock while pending |
| `STAFF` | username, display_name, role (admin/judge/volunteer), password_hash, court, active, must_change_password | |
| `SESSION` | id = SHA-256(token), staff_id / player_id, expires_at, ttl | Expired by TTL |
| `MATCH` | code, phase (group/knockout), group, round_label, slot, court, scheduled_at, source_a/b, team_a_id/b_id, prereqs[], winner_goes_to, status, score_a/b, end_reason, seconds, winner_id, started_at, ended_at, paused_at, paused_seconds, timeout_by, timeouts[], stopped_at, version | Codes: `G001`.. group games; `R16-1..8`, `QF-1..4`, `SF-1..2`, `F-1..3` |
| `AUDIT` | match_id, match_code, action (start/final/forfeit/correct/reset/import), old_values, new_values, changed_by, reason, changed_at | Append-only |
| `ANNOUNCEMENT` | title, body, active, created_by, created_at | |
| `DELAY` | minutes, applied_from, matches_moved, created_by, created_at | History of whole-day shifts |
| `COUNTER` | sk = kind, n | Id counters |
| `LOCK#USERNAME`, `LOCK#PLAYERNAME`, `LOCK#TEAMNAME` | sk = value, owner | Uniqueness |
| `RATE` | sk = `<rule>:<ip>[:<account>]#<window>`, hits, ttl | Rate-limit counters |

Match fields worth knowing:
- `source_a/b`: where a knockout team comes from: `"A1"` (group A, 1st) or `"W:QF-1"`
  (winner of QF-1).
- `prereqs`: games that must finish first (F-2 needs F-1, F-3 needs F-2).
- `status`: `scheduled` → `in_progress` → `completed`; `cancelled` only for an unneeded F-3.
- `end_reason`: `reached_11`, `clock_lead`, `sudden_death`, `forfeit`.
- `seconds`: game time for the tiebreak (real seconds when it reached 11, else 720).
- `paused_seconds`: time of finished timeouts and injury stops (not game time).

Production settings: on-demand billing, point-in-time recovery, TTL on `ttl`, deletion
protection (lifted only by `destroy.sh`).

---

## 8. API reference

All paths are under `/api`. Roles: **public** (no login), **player**, **crew** (any staff:
admin, judge, volunteer), **staff** (admin or judge), **admin**.

### Health
| Method & path | Role | Purpose |
|---|---|---|
| GET `/health` | public | Process is up (no database) |
| GET `/ready` | public | Database reachable (503 if not) |

### Public (cached 3 s by CloudFront)
| Method & path | Returns |
|---|---|
| GET `/public/overview` | Tournament info (name, subtitle, venue, age group, contacts, event date, timezone, registration_open, team_cap, `mock_clock`), `phase` (registration / scheduled / group_play / knockout / finished), active announcements (newest first), `live` games, next 9 `upcoming` games, `courts` (each court's game now or next), `champion` |
| GET `/public/schedule?group=&court=&team=` | Games in time order, filtered; `team` is the team **number** |
| GET `/public/standings` | Per group: rows (rank, team, wins, losses, points for/against, avg_seconds, decided_by), played/total, complete |
| GET `/public/bracket` | Knockout games, champion, `confirmed` (false while any Round of 16 game is hidden) |
| GET `/public/teams` | Active teams with number, group, center, players (names), lunch_start |
| GET `/public/teams/{number}` | One team: players, center, status, lunch, all its games, next game, its standing |

Each game in these answers includes `expected_at` when it is running 3+ minutes late.

### Registration and accounts
| Method & path | Role | Purpose |
|---|---|---|
| GET `/registration/status` | public | `{open, loaded}`: teams can form; registrations imported |
| POST `/players/claim` | public (rate-limited) | Claim an account: first, last, registration email, username (phone digits), password → token |
| GET `/registration/players` | player | Players at my center (state free/pending/teamed, namesake hint) |
| POST `/registration/requests` | player (rate-limited) | Invite a partner with a team name |
| POST `/registration/requests/{id}/accept` · `/decline` · `/cancel` | player | Answer or withdraw an invitation |
| POST `/auth/player-login` | public (rate-limited) | Phone number + password → token |
| POST `/auth/staff-login` | public (rate-limited) | Username + password/PIN → token, role, court |
| POST `/auth/change-password` | logged in | Replace a temporary password |
| POST `/auth/logout` | logged in | Ends the session |
| GET `/auth/me` | logged in | Who am I |
| GET `/player/me` | player | My player record, team (with games), incoming invitations, outgoing invitation |
| GET `/crew/guidelines` | crew | The volunteer guidelines text |

### Judge
| Method & path | Body | Purpose |
|---|---|---|
| GET `/judge/matches?court=N` | | The court's board: `current` game (in progress, else next with both teams), `waiting` (why it can't start), `sabha` (held for Sabha), `fixed` (the judge's own court as an admin set it), server `now`, all the court's games. A judge with a court always gets their own court |
| POST `/judge/matches/{id}/start` | `{early?: bool}` | Start (admins may pass `early`) |
| POST `.../timeout` | `{team: "a"\|"b"}` | A team's one 30-s timeout |
| POST `.../stop` · `.../resume` | | Injury stop / play on |
| POST `.../score` | `{score_a, score_b}` | Live score (0-11) |
| POST `.../finish` | `{score_a, score_b, end_reason, sudden_death_winner?}` | Final result; returns bracket warnings |
| POST `.../forfeit` | `{winner: "a"\|"b"}` | 11-0 |

### Admin
| Method & path | Purpose |
|---|---|
| GET `/admin/summary` | Counts (players, on teams, active/waitlist/withdrawn teams, checked in, pending requests, T-shirts) and all settings |
| PATCH `/admin/tournament` | Save settings |
| POST `/admin/players/import?preview=true` | Upload .xlsx/.csv; preview or apply (§13) |
| GET `/admin/players` · `/admin/volunteers` | Lists with every column |
| PATCH `/admin/players/{id}` | Set a player's center |
| PUT · DELETE `/admin/players/{id}/login` | Set a player's login (temporary password) / release it |
| GET · POST `/admin/teams`; PATCH · DELETE `/admin/teams/{id}` | Teams; status, check-in, name, players |
| GET `/admin/requests`; POST `/admin/requests/{id}/cancel` | Pending invitations |
| POST `/admin/draw` | Random team numbers and groups |
| POST · DELETE `/admin/schedule`; POST `/admin/schedule/lock` | Generate / clear / lock or unlock |
| GET `/admin/bracket`; POST · DELETE `/admin/bracket/confirm` | Round of 16 state; confirm ready games / undo |
| PATCH `/admin/matches/{id}` | Move a game: `{court}` or `{scheduled_at}` (returns warnings) |
| POST `/admin/matches/{id}/correct` | Fix a final result (scores, end reason, game time, reason) |
| POST `/admin/matches/{id}/reset` | Back to not started (with a reason) |
| GET · POST `/admin/delays` | History / shift the day |
| POST `/admin/sheet-import` | Rows from the backup sheet |
| GET `/admin/audit` | Score audit log |
| GET · POST `/admin/announcements`; PATCH · DELETE `/admin/announcements/{id}` | Banners |
| GET · POST `/admin/staff`; PATCH `/admin/staff/{id}` | Staff accounts: role, court, active, rename, temporary password |
| GET `/admin/export/results.csv` | Every game: code, round, time, court, teams, scores, end reason, seconds, status |

---

## 9. The game engine: from draw to champion

### 9.1 Schedules are precomputed

Solving a schedule on the day would be slow and risky, so every possible day was solved in
advance. `Tournament Resources/sampcup_scheduler.py` (Google OR-Tools CP-SAT) builds one day
per team count; `check_schedule.py` checks every rule; `simulate_tournament.py` plays 200
random tournaments per count. `tools/export_schedules.py` writes them to
`backend/app/schedule_data/teams_32.json` .. `teams_42.json` (it needs OR-Tools:
`~/dev/.sampcup-tools/bin/python`). The solver runs one CP-SAT model per group with a court
share (2 courts each, the 9th rotating), single-threaded and deterministic (same output every
run), about 1-3 minutes per count.

Template format (`teams_40.json`):
```json
{
  "teams": 40, "slot_minutes": 17, "game_minutes": 12, "courts": 9,
  "first_game": "10:00", "group_play_ends": "15:23", "lunch_minutes": 51,
  "sabha": ["15:30", "16:30"],
  "groups": {"A": [1, 2, ...], "B": [...], "C": [...], "D": [...]},
  "lunch": {"1": "13:07", "2": "12:16", ...},
  "pool": [{"slot": 0, "time": "10:00", "court": 1, "group": "A", "team_a": 2, "team_b": 6}, ...],
  "knockout": [{"code": "R16-1", "round": "Round of 16", "time": "16:30", "court": 1,
                "source_a": "A1", "source_b": "B4", "prereqs": [], "winner_goes_to": "QF-1"}, ...]
}
```
Team numbers in a template are positions; the draw decides which team gets which number.

### 9.2 Draw and schedule (Admin > Draw & schedule)

1. **Check in** teams (Teams tab). The draw uses **active, checked-in** teams; 32-42 needed.
2. **Draw team numbers:** shuffles them with a random seed (stored as `draw_seed`, so it is
   repeatable and also seeds the standings' last tiebreak), numbers 1..N, sets each group from
   the template. Refused while a schedule exists.
3. **Generate schedule:** needs the event date; creates every group game (`G001`...) and the
   17 knockout games with venue times turned into UTC, and sets each team's `lunch_start`.
   Replaces an earlier unlocked schedule (and its audit).
4. **Lock schedule:** stops regeneration; cannot be unlocked once any game has started.
5. **Clear schedule:** deletes games (not team numbers); only when unlocked.

### 9.3 A game's life (judge screen)

```
scheduled ──start──► in_progress ──finish / forfeit──► completed
    ▲                    │  ▲                               │
    │                    │  └── score, timeout, stop/resume │
    └──────────── admin reset (with reason) ◄───────────────┘
                                        admin correct (with reason) keeps it completed
F-3: scheduled ⇄ cancelled (automatic, by the Final's series)
```

**Start rules** (`scoring.start_match`, in this order):
1. A judge with a court can act only on that court's games.
2. Both teams must be known; prerequisite games finished; a Round of 16 game must be
   **confirmed** by an admin; neither team may be playing on another court ("X is still
   playing on court 5").
3. **Never early:** not before `scheduled_at` minus a 1-minute grace (phone clocks). Any time
   after is fine: the referee starts late when the teams are not ready.
4. **Sabha hold:** a game due before Sabha that can no longer finish before Sabha starts
   (now ≥ Sabha start − 12 min) is refused: "Sabha starts at 3:30 PM: play this game after
   Sabha, from 4:30 PM".
5. **Admins** can pass `early: true` to skip rules 3 and 4 ("Start early (admin)", "Start
   anyway (admin)" buttons on the judge screen).

**During play:** live scores (0-11 each); one 30-second timeout per team (the timer stops; it
ends by itself after 30 s or when the referee resumes; a second request from the same team is
refused); an injury stop (any length) ends a running timeout. Stopped time goes into
`paused_seconds` and never counts as game time.

**Ending:**
- "Final: reached 11": `reached_11`, game time = real seconds from start minus pauses.
- "Clock ended": the leader wins (`clock_lead`); if tied the judge picks who won the sudden-death
  point and the app adds it (`sudden_death`). Game time 720 s.
- Forfeit: 11-0, 720 s.
- `ranking.check_game` rejects impossible results (ties, `reached_11` without an 11, clock
  results above 11, sudden death not one point apart, forfeit not 11-0).

Every start, final, forfeit, correction, reset and sheet import writes an AUDIT row.

### 9.4 Running late: expected starts (`projection.py`)

Official times are never rewritten when games run late. Instead every game that has not
started gets an **expected start**, worked out on each request:
- not before its scheduled time, not before now;
- after its court and both its teams are free, plus a 2-minute changeover;
- a game lasts the **median** of today's finished games (clamped to 6-12 min; the full 12
  until 5 games are in; forfeits excluded); a game in progress ends at start + pauses + that;
- knockout games wait for their prerequisites, and for their source groups to finish;
- a game that could not finish before Sabha starts moves to Sabha's end.

If the expected start is **3+ minutes** after the scheduled time, screens show **"Running late
· about 11:47"** (match cards, judge's "Later on this court" list, `/live` tiles). When a court
catches up, the label disappears by itself.

### 9.5 Admin time tools

| Tool | Where | Effect |
|---|---|---|
| **Running behind** (whole-day shift) | Draw & schedule | Every not-started game at/after a venue time moves by −60..+120 minutes; every team's `lunch_start` at/after that time moves too (since 2026-12-07); a game starting at that moment keeps its time. Warnings: games now overlapping Sabha or ending after 6:40 PM. Stored as a DELAY |
| **Move one game's time** | Games table, time box + Move | Only a not-started game. Warns if it now runs into Sabha, meets one of its teams' other games, or meets another game on its court. Later games follow by projection |
| **Move a game's court** | Games table, court dropdown | Any game not over. The judge of the new court sees it at once |
| **Start early / anyway** | Judge screen, admin login | Skips the time rule and the Sabha hold |

### 9.6 Standings and the bracket

- Standings are computed on request from completed group games (`standings.group_standings`
  → `ranking.rank_teams`).
- **Settled groups:** a group's top 4 places are final when all its games are played, or when
  the only games left are between teams that could not reach the 4th team's wins even by
  winning all of them, and the top 4 have no games left. Then its Round of 16 places fill at
  once, without waiting for the meaningless games.
- `refresh_bracket` runs after every result: fills each knockout game from settled places and
  earlier winners. Only not-started games change; a started game whose teams no longer match
  is reported as a warning for an admin. It also cancels F-3 after a 2-0 and re-opens it if a
  correction makes it 1-1.
- **Bracket confirmation** (owner, 2026-11-29): a filled Round of 16 game stays hidden
  ("Group A 1st" etc.) and cannot start until an admin presses **Confirm bracket** (normally
  during Sabha). Confirming takes every ready game; a game filled later needs another press.
  If a correction changes a confirmed game, its confirmation is withdrawn and the admin is told.
  **Undo** hides confirmed games that have not started.
- **Champion:** the team with 2 Final game wins.

### 9.7 Corrections

- **Correct** (Results tab): new scores, end reason, game time (m:ss, counts for tiebreaks)
  and a required reason. Standings and bracket follow; warnings name knockout games already
  started with other teams.
- **Reset**: back to not started (wrong game started, result by mistake), with a reason.
- Both appear in the **Audit log** with old → new score, who, why.

### 9.8 The mock clock

For mock runs (§19) the TOURNAMENT item can carry `mock_started_at`, `mock_day_start`,
`mock_speed`. While set (at most 6 hours), the tournament's time is
`mock_day_start + (now − mock_started_at) × speed`. The server's start rules and game times use
it, and the site shows it: the header clock, countdowns and judge timers read it from
`/public/overview` (`mock_clock`) and show "Mock". Speed 0 makes a standing clock
(`mock_steps.py`). Restoring the snapshot removes it.

---

## 10. Real-time updates without refreshing

No WebSockets or Server-Sent Events: **polling**, which suits Lambda (no long connections) and
the 10-at-once limit when combined with CloudFront caching.

`frontend/src/lib/live.ts`:
- `useLiveUpdates(onChange, everyMs)` calls `onChange` every `everyMs` **only while the page
  is visible**, and at once when the page comes back into view or the network returns.
- `useApi(path, token, everyMs = 4000)` fetches, keeps the last good data on errors, and
  re-fetches on that schedule. `fetch(..., {cache: 'no-cache'})`: the browser always asks;
  CloudFront answers public URLs from its 3-second cache.

Polling intervals (the load test of 2026-11-18 set the slow ones):

| What | URL | Every |
|---|---|---|
| Header banners, mock clock (every page) | `/public/overview` | 4 s |
| Home, Schedule, Standings, Bracket, Team page, `/display` | public URLs | 4 s |
| `/live` TV board | `/public/overview` | 3 s |
| Players' first names (cards, `/live`) | `/public/teams` | 60 s |
| Player's own next game (Home), My team's games | `/public/teams/{n}`, `/public/schedule?team=n` | 10 s |
| My team page (invitations, team) | `/player/me` | 30 s |
| "Which team am I?" (Schedule default, Home buttons) | `/player/me` | 60 s |
| Partner picker | `/registration/players` | 30 s |
| Judge board | `/judge/matches?court=N` | 4 s |
| Judge offline queue retry | (resend) | 5 s and on reconnect |
| Admin tabs | admin URLs (not cached, few users) | 4 s |

Rule of thumb that kept the app inside 10 Lambda runs: **anything many people watch must be
a shared public URL** (cached once for everyone); per-user URLs poll slowly.

**Judge offline queue** (`lib/queue.ts`): every judge action goes into a queue saved in
`localStorage` (`sampcup-judge-queue`) and is sent in order. Only the latest score of a game
is kept. Network errors, timeouts (408), throttling (429) and 5xx keep the action and retry
(every 5 s and on reconnect; the tag turns to Offline and the screen says "No connection.
Scores are saved and will send automatically."). A 401 asks the judge to log in again. Any other refusal drops that one action
(so the queue never blocks), shows the server's message with the game code for 8 seconds, and
reloads the board. The judge's countdown uses the server's `now` to correct the phone's clock.

---

## 11. Frontend: look, layout, every page

### 11.1 Stack

React 19.3, react-router 8.5, Vite 8, TypeScript 6 (not 7: typescript-eslint support),
vitest 5 + Testing Library, lucide-react icons, fonts bundled with @fontsource (Anton,
Bebas Neue, Outfit variable): no outside requests, so pages load on poor venue Wi-Fi.
One stylesheet: `src/styles.css` (~3,000 lines). Node 26 in CI.

### 11.2 Brand and design system (from the official flyer)

| Token | Value | Use |
|---|---|---|
| `--navy-950` | `#060f24` | Darkest (outlines, ink) |
| `--navy-900` | `#0a1733` | Page background, theme color |
| `--navy-800` | `#102349` | Surfaces (cards, header) |
| `--navy-700` | `#183064` | Raised surfaces |
| `--red` | `#d8283c` | Ribbon red (subtitle ribbon, banners, gradient) |
| `--rust` | `#a33c22` | Gradient end, paddle face |
| `--cream` | `#f4ead2` | Text |
| `--gold` | `#e8b22e` | Primary (buttons, active tab, highlights) |
| `--muted` | `#a9b4d0` | Secondary text |
| `--line` | `#24407a` | Borders |
| Group A / B / C / D | `#e5483f` / `#4b9cff` / `#2fbf71` / `#e8b22e` | Group color on avatars, cards, chips |
| Knockout | gradient red → rust | Knockout cards |
| success / danger | `#3ddc97` / `#ff6b7d` | Messages |

- Dark theme only (`color-scheme: dark`). Page background: navy with a soft red glow top
  right and a blue glow bottom left (`background-attachment: fixed`).
- Fonts: **Anton** for the SAMP CUP wordmark, **Bebas Neue** for headings (letter-spaced),
  **Outfit** for body text.
- Radius 18 px (cards), 12 px (small); pill buttons.
- Accessibility: every control has a label; `prefers-reduced-motion` turns off animation.

**Images** (`frontend/public/brand/`, WebP, supplied by the owner):

| File | Size | Where |
|---|---|---|
| `samp-cup-logo.webp` | 532×642 | Header (38 px tall), home hero (`clamp(7rem, 30vw, 8.5rem)` tall, cream halo), auth pages (110 px), `/display` (84 px), `/live` header (72 px) and pre-game hero (180 px). Component `Logo size={h}` keeps the 532:642 shape |
| `swaminarayan.webp` | 497×332 | Bhagwan Swaminarayan murti at the **top of the home hero**, `width: min(15rem, 62%)`, centered, drop shadow. Alt text "Bhagwan Swaminarayan" |
| `baps-footer.webp` | 1425×300 | BAPS artwork (Brahmaswarup Pramukh Swami Maharaj, the BAPS emblem, Pragat Brahmaswarup Mahant Swami Maharaj) in the **footer of every page** and on `/display`, `width: min(100%, 52rem)`, with full descriptive alt text |

Icons: `favicon-32.png`, `apple-touch-icon.png` (180), `icon-192.png`, `icon-512.png`;
`manifest.webmanifest` (name "SAMP Cup 2026", standalone, theme `#0a1733`): installable.

### 11.3 Page frame (`components/Layout.tsx`)

**Header** (sticky, translucent navy with blur, solid on phones):
- Left: logo (38 px) + "SAMP CUP" wordmark (Anton, uppercase) with small "2026 · NEW
  ENGLAND" under it; links home.
- Middle/right: the main nav (pill links; active = gold pill with navy text).
- Right: the **venue clock** pill (h:mm AM/PM, venue time; "Mock" during a mock run).

**Main nav** (lucide icon + label): Home · Rules · *Guidelines* (admins and judges only) ·
Schedule · Standings · Bracket · and one account tab that depends on who is logged in:
visitor → **Join**, player → **My team**, admin → **Admin**, judge → **Judge**, volunteer →
**Guidelines** (short label "Guide").
On phones (< 48 rem) the nav becomes a **fixed bottom tab bar** (icon over a short label,
safe-area padding), and the page gets extra bottom padding.

**Announcement banners** under the header on every page: red-tinted cards with a megaphone
icon, title in bold and details.

**Footer** on every page: links (Rules · Order of play · Group standings · Knockout bracket ·
Player login or My account · Staff area), the BAPS artwork, and "SAMP Cup 2026 · Unity in
every rally". The staff login is reachable only from the footer (no cross-links between the
player and staff logins).

**Intro animation** (`components/Intro.tsx`): once per browser session, 2.4 s: a ball drops on
a paddle, bounces, is struck toward the viewer and fills the screen, then fades into the page.
Tap or Escape skips it; skipped with reduced motion.

### 11.4 Routes

| Path | Page | Who | Data |
|---|---|---|---|
| `/` | Home | everyone | overview, standings, my team |
| `/rules` | Official rules | everyone | static (Rules.tsx) |
| `/guidelines` | Volunteer guidelines | staff | `/crew/guidelines` |
| `/schedule` | Schedule | everyone (players see their own day first) | schedule, teams |
| `/standings` | Group standings | everyone | standings |
| `/bracket` | Knockout bracket | everyone | bracket |
| `/teams/:number` | A team's page | everyone | team |
| `/join` | Create your account | visitors | claim |
| `/login` | Player login | visitors | |
| `/my-team` | My team / invitations / partner picker | players | `/player/me` |
| `/account/password`, `/staff/password` | Choose your own password | after a temporary password | |
| `/staff` | Staff login | staff | |
| `/judge` | Judge screen | judges, admins | judge board |
| `/admin/*` | Admin (8 tabs) | admins | admin APIs |
| `/live` | Venue TV board (full screen, no header/footer) | everyone | overview, teams |
| `/display` | Older projector screen (superseded by `/live`) | everyone | overview, standings |
| anything else | "Page not found." | | |

### 11.5 Home (`pages/Home.tsx`)

The page changes with the tournament's phase (`registration`, `scheduled`, `group_play`,
`knockout`, `finished`). Owner's rule (2026-11-22): once the first game starts, the page is
about play.

**Before the first game:**
1. Hero card (navy gradient with red/blue arcs, a court grid in perspective, a blurred
   pickleball in the corner): murti image → logo → **SAMP CUP** wordmark (cream with a navy
   outline, like the flyer) with **2026** under it → red ribbon with the subtitle ("Yuvak
   Mandal", an admin setting) → "Pickleball Tournament" → tagline.
2. The date in large letters, weekday · "Age 22-35", venue name and address with a **Directions**
   link (Google Maps search), a chip with the phase ("Registration is open").
3. Countdown (days, hours, min, sec) to 10:00 AM on the event date.
4. Buttons: during registration, visitors get **Create your account** (if open) and **Log
   in**; a player gets **My team** or **Pick your partner**; staff get none. After the
   schedule is out: **Full schedule**. Always **Standings**. A note for visitors: "Registered
   on the MySatsang app? Create your account, then invite your partner."
5. "At a glance" strip: 9 Courts · 4 Groups · 8+ Games each · 16 Knockout spots · 3 Game final.

**From the first game on:** the hero stops at the tagline; above it a scrolling **live ticker**
("Court 3 · Team A 7 - 5 Team B"); then the **champion card** when there is one; the player's
**Your game now / Your next game** card; the **Courts** board (9 tiles: Live with score,
Next, or Free); **Up next** (next 9 games); **Leaderboard** (top 4 of each group, W-L);
the venue card; the at-a-glance strip.

**Always at the bottom:** "How SAMP Cup works" (Pair up, Group play, Knockout, The Final) and
"The day" timeline (DAY_PLAN), and **Questions?** with the contacts text (admin setting).

### 11.6 Schedule (`pages/Schedule.tsx`)

- Filters: group chips (All, A-D in their colors), Court select (All, 1-9), Team select
  ("#3 Team Name", sorted by name; only drawn teams). A logged-in player starts on **their
  own team** ("Your schedule"); "All teams" shows everyone. Links like `?team=3` work.
- Order during play: **Your game** card (player), **Playing now**, **Coming up** (or "Your
  next games") grouped by time slot with a clock heading, then **Completed**, most recent first.
- On a player's own schedule each card shows the players' first names under each team name
  ("Aarav & Om"), so they know who they play (owner, 2026-12-07).

**Match card** (`components/MatchCard.tsx`), used everywhere: a header of pills (time, court,
"Group A" or the round, **"Running late · about h:mm"** when late) and a status tag (Live
with a pulsing dot, Final, Not needed); two rows, one per team: avatar (team number in its
group color, or initials before the draw, "?" when unknown), team name (or "Group A 1st" /
"Winner of QF-1" before it is known), optional first names, a check mark for the winner, the
score. The viewer's own team row is highlighted.

### 11.7 Standings, Bracket, Team page

- **Standings:** a card per group in its color: "x of y games played" or "Complete"; columns
  #, Team, W, L, PF, PA (PA hidden on phones); rank 1-3 as medals; the top 4 rows marked as
  qualifying; under a tied team's name the step that placed it ("points scored", "head-to-head",
  ...). Legend: "Top 4 of each group go to the Round of 16" and the tiebreak order.
- **Bracket:** columns Round of 16, Quarterfinals, Semifinals, Final (best of 3) with the
  series line ("Team leads 1-0", "Team wins 2-1"); the champion card; "The bracket fills in
  after group play"; "The Round of 16 teams appear here once the organizers confirm the
  bracket" before confirmation.
- **Team page** (`/teams/3`, also inside My team): header with a large avatar, name, "Team #3
  · Group B"; facts: center, players, group, **lunch** ("12:16 PM, 51 min"), group rank and
  record, average game time; **Next game**; **All games**.

### 11.8 Player pages

- **Join** (`/join`): logo, "Create your account", "Use your name and the email you registered
  with on MySatsang." Fields: first name, last name, registration email, **phone number** (the
  login; "508 555 1234"), password (6+), password again. Messages: registration closed;
  registrations not loaded yet; "This phone number already has an account. Log in with it, or
  ask an admin." On success: logged in, sent to My team.
- **Player login** (`/login`): phone number + password. Phone numbers are cleaned to 10 digits
  (`lib/phone.ts`: `(508) 555-1234`, `+1 508 555 1234` → `5085551234`); text with letters is
  kept as typed (older usernames).
- **My team** (`/my-team`): "Hi Name." Then either the **team view** (the team page, refreshed
  every 10 s) or: incoming invitations (**Accept** / **Decline**), the outgoing invitation
  ("Waiting for Name to accept Team" + **Cancel invitation**), or the **Pick your partner** form
  (players of my center, "has a pending request" marked, namesakes with an email hint; team
  name 2-40 characters). Without a center: "An admin will add your center or pair you up."
  Accepting jumps to the team view. **Log out** at the bottom.
- **Choose your own password**: after a temporary password; minimum 6 (player), 4 (judge or
  volunteer PIN), 8 (admin).

### 11.9 Staff pages

- **Staff login** (`/staff`): username + password or PIN. Admins go to `/admin`, judges to
  `/judge`, volunteers to `/guidelines`.
- **Guidelines** (`/guidelines`): the text an admin pasted (Admin > Overview), shown word for
  word with a tiny markup: `# ` title, `## ` heading, `- ` point, `**bold**`.
- **Rules** (`/rules`, public): the official rules word for word (Rules.tsx), in 9 cards:
  Starting the Game, Serving, Scoring, Two-Bounce Rule, Non-Volley Zone, Faults, Line
  Calls/Legal Shots, Timeouts, Sportsmanship. Never reword them (owner).

### 11.10 Judge screen (`pages/Judge.tsx`)

Header: "Court N", the judge's username, an **Online/Offline** tag, Log out. Admins and judges
without a court get a court picker. "N update(s) waiting to send" while the queue has items.

Before the game starts:
- "Group B · 11:25 AM", "Team 1 vs Team 2".
- **Starts in 4:05** countdown (or "2h 15m"), using the server clock.
- Why it can't start: "Team X is still playing on court 5", "Finish QF-1 first", "Waiting for
  an admin to confirm the bracket", or the Sabha message.
- A big **Start at 11:25 AM** button (locked until the time and no blocker) → **Start game**.
- Admins also see **Start early (admin)** and, when held for Sabha, **Start anyway (admin)**.
- **Forfeit…** → "Which team wins by forfeit (11-0)?".

During the game:
- A ring timer counting down from 12:00 ("Time!" at 0), "Timeout 0:21" or "Stopped" under it.
- **Timeout: Team** buttons (one per team; "timeout used" after), **Resume now** during a
  timeout, **Stop clock (injury)** → "The clock is stopped (not a team's timeout). Resume when
  play restarts." + **Resume game**.
- Per team: name, big score, **+1** (disabled at 11) and **−1**.
- **Final: reached 11** (only when one side has 11 and it isn't tied), **Clock ended** (tied →
  "Who won the sudden-death point?"), **Forfeit…**.
- After sending: "Result sent. The next game loads when it is confirmed."

Below: **Later on this court**: the next 6 games with times and "(now about h:mm)" when late.
When an admin moves the judge to another court (Admin > Judges & admins), the screen follows on
its next refresh (the board says `fixed` court), no log-out needed.

### 11.11 Admin (`/admin`, 8 tabs)

| Tab | Contents |
|---|---|
| **Overview** | Stats: players (on teams), active teams (waitlist, withdrawn), teams checked in, partner requests waiting. Schedule state and draw seed. **Backup sheet** card (open link). **Settings** form: tournament name, subtitle (red ribbon), venue, venue address, age group, contacts on the home page, volunteer guidelines (markup hint), event date, team cap (32-42), "Players can form teams" (registration open), backup sheet address (must be a Google Sheets URL). T-shirt counts by size. **Download results (CSV)** |
| **Players** | **Import registrations**: choose .xlsx/.csv → **Check file** → preview card "Nothing changed yet: this file would add N, update N, leave N unchanged and remove N" with expandable lists (new, updated, center changes, would be removed, no center, no email, skipped rows, possible duplicates, teams with removed players, volunteers added/leaving) → **Import these changes** or Cancel. Players table (search by name, center, email, ID): name, center (**Edit**; blank shows "No center" in gold), email (and card name if different), MISID/BAPS ID, registered date, shirt, team, account (**Set login** = phone + temporary password; **Release**). **Volunteers** table |
| **Teams** | Table: #, team (and center), players, status select (active/waitlist/withdrawn), **Here** check-in box, Delete. **Make a team** from two free players (any centers). **Waiting partner requests** with Cancel |
| **Draw & schedule** | Steps: 1 check in (Teams tab) · 2 **Draw team numbers** · 3 **Generate schedule** · 4 **Lock/Unlock**, **Clear schedule**. **Bracket** card (after group play): each Round of 16 game with state (confirmed / ready to confirm / waiting for its groups), **Confirm bracket** (with a confirm dialog), **Undo**, "Last confirmed by X at h:mm". **Running behind**: From (venue time) + Minutes (−60..120) → **Shift games** ("Moved 12 games and 9 teams' lunches. Check: ..."). **Games** table: time box + **Move** for not-started games, code, teams, court dropdown |
| **Results** | Every played or live game: time, code · court, result and how it ended. **Correct** (scores, how it ended, game time m:ss, why) and **Reset** (asks why) |
| **Announcements** | New: title (≤120) and details (≤2000) → **Post** (banner on every page and on `/live`). List with **Hide/Show** and **Delete** |
| **Judges & admins** | Staff table: username, role line (Admin / Court N / Any court / Volunteer), court dropdown for judges (changes their court live), Active box, **Rename**, **Set password** (temporary). **Add a judge or admin**: username, temporary password or PIN, role (judge / admin with 8+ password / volunteer), court |
| **Audit log** | When, game, "final: - → 11-7", by, why |

### 11.12 `/live`: the venue TV board (`pages/Live.tsx`)

Built 2026-12-02 for the big screen. Full screen, no header/footer, no login, no controls.
- Header: logo, tournament name, tagline; on the right: "Reconnecting…" (no fresh data for 20 s;
  the last scores stay), the phase ("Group play", "Knockouts"), "5 courts live", the clock.
- Body: a grid of court tiles. While 5+ courts are busy all 9 show (each court keeps its
  place); otherwise only the busy courts, larger (1 → 1 column, 2-4 → 2, 5+ → 3).
- A live tile: "Court 3", Live tag, each team with its number badge (group color), name,
  players' first names, the score (pops on each point; the leader highlighted), the game clock
  with a shrinking bar, chips for "Timeout · Team 0:21", "Clock stopped", "Next point wins";
  the next game on that court underneath.
- An idle court: its next game with "Starts in", "Running late", or "Starting soon".
- Before the first game: big logo, the date, "Live scores from every court appear here when
  the games begin", countdown. After the Final: a trophy and "Champions: Team".
- Footer: announcements one at a time (8 s each), or "Follow every court on your phone at
  sampcup.com".
- Keeps the screen awake (Wake Lock), hides the cursor and the **Full screen** button after
  3 s without movement.

### 11.13 Frontend library (`src/lib`)

| File | What |
|---|---|
| `api.ts` | `api(path, {method, body, token, form})`; `ApiError(status, message)` from `detail`; `download()` for the CSV |
| `live.ts` | `useLiveUpdates`, `useApi` (§10) |
| `queue.ts` | Judge offline queue (§10) |
| `auth.tsx` | `AuthProvider`/`useAuth`: `{token, kind: player\|staff, name, role, court, mustChange}` in localStorage |
| `clock.ts` | Mock clock context, `useNow`, `useVenueNow` |
| `format.ts` | Venue-time formatting (`time`, `clock`, `dateLong`, `monthDay`, `venueTimeToIso`) |
| `brand.ts` | Group colors (`accent()`), `TAGLINE`, `DAY_PLAN` |
| `myteam.ts` | `useMyTeam()` (the logged-in player's drawn team) |
| `players.ts` | `firstNames()`, `useTeamPlayers()` (first names by team id) |
| `phone.ts` | `loginName()`, `isPhone()` |
| `storage.ts` | Safe localStorage (private mode) |
| `types.ts` | API types |

---

## 12. Roles and permissions

| Can... | Visitor | Player | Volunteer | Judge | Admin |
|---|:-:|:-:|:-:|:-:|:-:|
| See home, rules, schedule, standings, bracket, team pages, `/live` | ✓ | ✓ | ✓ | ✓ | ✓ |
| Create an account (if registered) | ✓ | | | | |
| See players of their center, invite/accept a partner | | ✓ | | | |
| See their own team, games, opponents' first names, lunch | | ✓ | | | |
| Read volunteer guidelines | | | ✓ | ✓ | ✓ |
| Score games | | | | own court (or any, if no court) | any court |
| Start a game early / during the Sabha hold | | | | | ✓ |
| Everything under `/admin` | | | | | ✓ |

Staff accounts are made by an admin (or the CLI). Judges were `court1`..`court9`, each with a
court; a judge without a court picks one. Admin passwords 8+ characters, PINs 4+.

---

## 13. Registration import (the Excel file)

Players registered on the BAPS **MySatsang** app; an organizer downloaded the export (.xlsx)
and an admin uploaded it in **Admin > Players**. No other registration form existed.

**Reading** (`services/players.py`):
- Files up to 5 MB. `.xlsx` is read with openpyxl in read-only mode (values only, first
  sheet); anything not starting with the ZIP signature is read as UTF-8 CSV.
- **Headers are matched loosely:** lowercased, non-letters removed, and a bracketed note
  dropped ("FirstName (metadata)" → `firstname`). Known columns: MISID, BAPSId, Email /
  Customer Email, Card Name, Created date (UTC), Volunteer, FirstName, LastName, Center, Zone,
  Region, Gender, and any column with "shirt" (T-shirt size). **Every column is kept** on the
  player. FirstName and LastName are required.
- Cell values are cleaned (whitespace collapsed, Excel numbers like `123.0` → `123`, dates
  formatted).
- Duplicate rows of the same person (same name, no conflicting IDs, and a shared ID or the
  same center) are merged; same name at one center is reported as a possible duplicate.

**Matching a row to an existing player** (so re-uploading a newer export updates instead of
duplicating): first **first name + last name + email** (case and spaces ignored; by email
fingerprint); rows or records without an email fall back to name + center, then MISID or BAPS
ID, then a name that is unique in both the app and the file. Two different BAPS IDs are two
people even with the same email (families share emails).

**Applying:**
- Empty cells never erase what the app already has.
- A row with **Volunteer = Yes** is not a player: it goes to the Volunteers list, which always
  equals the latest file's volunteers.
- A row without a center gets a blank center ("No center" in the admin list); that player
  can't pick a partner until an admin sets it (or pairs them in Teams).
- A row without an email: the player can't create their own account; an admin sets their
  login.
- **A player no longer in the file is removed** (owner, 2026-11-29): their login and
  invitations go; their team keeps the other player and is listed in the report.
- **Safety stop:** a file that would remove more than half of the active players (with 6+
  active) is refused: "it may be the wrong file". This exists because on 2026-11-23 an upload
  with the old MISID-only importer switched off all 59 players.
- **Two steps:** **Check file** runs the whole import with `preview=true` (nothing saved) and
  shows every change; **Import these changes** applies it. "Noticing updates" means exactly
  this preview: new players, updated fields, center changes, removals, volunteers in/out.

---

## 14. Accounts, partners and teams

**Player account (claim):** first name + last name + the email they registered with (matched
against the import), plus a phone number (their username, digits only) and a password (6-72).
One account per player; the phone number must be unused (`LOCK#PLAYERNAME`). No email or SMS
verification (owner's call). An admin can set a login (temporary password) or **release** a
wrongly claimed account so the right person can claim it.

**Partner flow:**
1. A player with a center opens My team → **Pick your partner**: a list of active players of
   the **same center** (not yet on a team) and a team name (2-40 characters, unique,
   case-insensitive; held by the pending invitation).
2. The partner sees "You're invited" when they log in → **Accept** or **Decline**. One
   outgoing invitation at a time; the sender can cancel.
3. On accept the TEAM is created (center = the first player's), both players get `team_id`,
   other invitations of both close. After that only an admin can change the team.
4. **Cap:** active teams up to the cap (42); later teams, and any team formed after the schedule
   exists, are created with status **waitlist** (two accepts at once are re-checked after the write).

**Admins** can make a team from any two free players (any centers), change status
(active/waitlist/withdrawn), check teams in, delete (players become free), and cancel pending
invitations; the API also renames teams and swaps players (no screen for it). "Players can
form teams" (registration_open) off stops new invitations and acceptances ("Team registration
is closed. Ask an admin."); claiming accounts stays possible.

**Staff accounts:** usernames unique and renamable (the login); roles admin/judge/volunteer;
court for judges (changing it moves the judge's screen to the new court on its next refresh);
active on/off; temporary passwords. 9 judges (`court1`..`court9`) and several admins ran the day.

---

## 15. The backup Google Sheet

`tools/backup-sheet/Code.gs` (Google Apps Script) + its README (full setup and day-of steps).
Purpose: if the app went down, organizers could run the day from a sheet and hand the results
back afterwards. It was set up and linked (Admin > Overview > Backup sheet) but never needed.

- **AUTO mode:** every minute (hourly at night) it reads the public API and rewrites its tabs:
  Info, Courts, Schedule, Bracket, Standings, Teams (with lunch times). It replaces its copy only
  with a good answer, so an outage leaves the last state.
- **MANUAL mode** (menu "The app is down: switch to manual"): organizers type statuses,
  scores, how each game ended and game times; **Recompute standings and bracket** ranks groups
  with the same rules as the app (a JavaScript port of `ranking.py`), fills knockout games and
  settles the Final. A Check column flags impossible results.
- **Hand back** ("The app is back: send the sheet's changes"): asks an admin username and
  password (not stored), logs in, posts every changed row to `POST /admin/sheet-import`. The app
  applies them **in schedule order** (`sheet_import.py`) so each round's winners fill the next
  round before its results arrive; it never guesses (a game whose teams differ is reported back).
  Results go in through `record_result` (no start rules) and appear in the audit as "From the
  backup sheet".
- Tested by `backend/tests/test_backup_sheet.py`, which runs the real `Code.gs` (Node, with a
  fake Google Sheets in `fake_google_sheet.js`) against a whole simulated day: same rankings as
  the app on 3,000 random groups, and a day finished in the sheet and sent back ends with the
  same standings, bracket and champion.
- Cost: free (Google account's script quota; < half used).

---

## 16. Infrastructure on AWS (Terraform)

Region `us-east-1` (CloudFront certificates must be there; cheapest). All resources tagged
`Project=sampcup, ManagedBy=terraform`. **Nothing was ever created by hand in the console.**

### 16.1 Three layers, three states

| Layer | Folder / script | Holds | Lifetime |
|---|---|---|---|
| Bootstrap | `infra/bootstrap` (`terraform apply` once, local state, git-ignored) | S3 state bucket `sampcup-tfstate-<account>` (versioned, encrypted, private, old versions kept 90 days, `prevent_destroy`) | Forever |
| Foundation | `infra/foundation`, `infra/foundation.sh plan\|apply\|output` | Route 53 zone for sampcup.com, ACM certificate (sampcup.com + www, DNS-validated), API log group `/aws/lambda/sampcup-prod-api` (30 days) | Kept through teardowns |
| App | `infra/terraform`, `infra/deploy.sh plan\|apply`, `infra/destroy.sh` | Everything else (~42 resources) | Torn down when idle |

### 16.2 App layer resources

| File | Resources |
|---|---|
| `site.tf` | Private S3 bucket `sampcup-prod-site-<account>` (all public access blocked, owner-enforced, `force_destroy`), bucket policy allowing only this CloudFront distribution, one `aws_s3_object` per built file with content type and cache control (`assets/*`: `public, max-age=31536000, immutable`; others `no-cache`) |
| `cdn.tf` | Origin Access Control; CloudFront function (www → apex 301, SPA rewrite); cache policy `api-public` (TTL 0-10 s, query string in key, gzip/brotli); response headers policy for the site (CSP `default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`, HSTS 1 year with subdomains, nosniff, DENY, same-origin referrer); the distribution (HTTP/2 and 3, IPv6, PriceClass_100, two origins, three behaviors, custom header `x-origin-verify`); Route 53 A/AAAA alias records for apex and www (when the certificate is issued) |
| `api.tf` | IAM role and least-privilege policy (this table's item actions; this log group); `random_password` origin secret; Lambda `sampcup-prod-api` (python3.12, arm64, 1769 MB, 15 s, env `APP_ENV`, `TABLE_NAME`, `ORIGIN_SECRET`); function URL (auth NONE, protected by the secret header) |
| `data.tf` | DynamoDB table (§7) |
| `monitoring.tf` | SNS topic `sampcup-prod-alerts` (+ email subscription if `alert_email` set); log metric filter `status >= 500` → `SampCup/ServerErrors`; 4 alarms (API 5xx ≥ 1, Lambda errors ≥ 1, Lambda throttles ≥ 1, CloudFront 5xx rate ≥ 5%; 5-minute periods; alarm and OK notifications); dashboard (requests/errors/throttles, p95 duration and concurrency, CloudFront requests and 5xx rate, DynamoDB reads/writes, latest API errors table) |
| `variables.tf` | `environment` (prod), `domain_name`, `enable_custom_domain` (deploy.sh turns it on when the certificate is ISSUED), `alert_email`, `lambda_zip`, `site_dir`, `protect_data` (true; destroy.sh sets false) |
| `outputs.tf` | site_url, cloudfront_url, table_name, log_group, dashboard_url |

**Why 1769 MB:** one full vCPU. Requests are CPU-bound (boto3 parsing DynamoDB replies), so
they run about 3× faster than at 512 MB for the same GB-second bill, and the 10-at-once limit
goes 3× further.

### 16.3 Scripts

| Script | Does |
|---|---|
| `infra/build.sh` | `pip install --platform manylinux2014_aarch64 --only-binary` of `requirements.txt` minus boto3 (Lambda has it) into `infra/build/lambda`, copies `backend/app`, zips to `infra/build/api.zip`; `npm ci && npm run build` → `frontend/dist` |
| `infra/deploy.sh plan\|apply [-target ...]` | build, `terraform init` with the state bucket for the current account, decide `enable_custom_domain` from ACM, run plan/apply |
| `infra/destroy.sh -auto-approve` | lifts deletion protection on the table, then `terraform destroy` of the app layer (**deletes all data**: snapshot first). Terraform runs with `-input=false` there, so it cannot ask for confirmation: pass `-auto-approve` (the earlier teardowns ran `TF_VAR_enable_custom_domain=true infra/destroy.sh -auto-approve`) |
| `infra/foundation.sh` | plan/apply/output for the foundation layer |
| `infra/ops.sh status` | alarm states and last hour's Lambda invocations/errors/throttles |
| `infra/ops.sh logs` | follow the API log |
| `infra/ops.sh errors` | Logs Insights: 5xx and tracebacks in the last 24 h |
| `infra/ops.sh cost` | this month's cost by service |

### 16.4 Domain

sampcup.com is registered at **Namecheap**; its nameservers point to the Route 53 zone
(`infra/foundation.sh output name_servers`). The certificate is issued by ACM via DNS.

### 16.5 Cost

Free tier covered CloudFront, Lambda, DynamoDB storage, logs, alarms. Paid: Route 53 zone
$0.50/month, cents for S3 and DynamoDB requests. The account had $200 of AWS credits. Use
`infra/ops.sh cost` to see the month.

---

## 17. CI and the release process

### 17.1 CI (`.github/workflows/ci.yml`, every push; actions pinned to commit hashes)

| Job | Checks |
|---|---|
| backend | `ruff check`, `ruff format --check`, `pytest` (moto fake AWS; **coverage gate 90%**; ~14 min) |
| frontend | `npm run lint`, `typecheck`, `test:coverage` (gate 90% statements and branches), `build` |
| tournament-rules | runs `Tournament Resources/ranking.py` self-tests |
| infra | `terraform fmt -check`, `validate` of all three layers, `infra/build.sh`, checks the zip has the handler and arm64 binaries and is < 50 MB |
| stack | `docker compose up` (DynamoDB Local + API + web); `/api/ready`, `/api/health` through the web proxy, the page has "SAMP Cup" |
| secrets | gitleaks over the whole history |

`gh` was not installed on the owner's Mac: CI status was read from the public GitHub API
(`/repos/<owner>/<repo>/actions/runs?head_sha=<sha>`).

### 17.2 There is no automatic deploy

Deploys ran from the owner's Mac with AWS CLI credentials. The release routine used near the
event (with real users on the site):
1. Branch, change, tests locally (backend full suite runs ~14 min), push, wait for CI green.
2. **Ask the owner for the go-ahead**, and say who runs the deploy ("I'm running it, don't run
   it yourself": two overlapping deploys once broke an apply because the second build replaced
   `api.zip`).
3. Snapshot the table (`tools/snapshot.py save ~/dev/sampcup-snapshot-<date>.json`, chmod 600).
4. `infra/deploy.sh plan`; read it. If it wants anything unexpected (e.g. the alarm email
   subscription), deploy only what changed:
   `infra/deploy.sh apply -target=aws_lambda_function.api -target=aws_s3_object.site`.
5. Long applies (CloudFront) can exceed 10 minutes: run them in the background; an interrupted
   apply leaves a stale S3 state lock (release it only after checking no Terraform runs).
6. Verify: every page and API endpoint 200, a wrong login 401, the new bundle served (grep the
   new `index-*.js` for new text), data identical to the snapshot except sessions and rate
   counters, `infra/ops.sh status` (0 errors, 0 throttles), `infra/ops.sh errors`.

---

## 18. Local development and tests

```sh
cp .env.example .env
docker compose up --build            # DynamoDB Local :8001, API :8000, web :5173
docker compose exec api python -m app.cli create-admin admin
docker compose exec api python -m app.cli create-judges
docker compose exec api python -m app.cli seed-demo --teams 40
```
Open http://localhost:5173 (the Vite dev server proxies `/api` to the API).

Checks (also in CLAUDE.md):
```sh
cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest
cd frontend && npm run lint && npm run typecheck && npm run test:coverage && npm run build
```

Tests: backend 135 tests on moto, ~97.7% coverage, including `test_full_day.py` (a whole
tournament through the API), `test_running_late.py`, `test_backup_sheet.py` (runs Code.gs),
`test_players_import.py`, `test_bracket_confirm.py`. Frontend ~120 tests (Testing Library):
public pages, accounts, join, logins, judge, admin, live, docs, intro.

Gotchas:
- Work in `~/dev/SampCup`; the OneDrive folder is a stale copy and OneDrive sync breaks git.
- The shell is zsh: quote globs (`--include='*.py'`), wrap loops in `bash -c`.
- python.org Python on macOS needs `SSL_CERT_FILE=/etc/ssl/cert.pem` for HTTPS scripts.
- Don't run prettier over whole files: the repo isn't fully prettier-formatted (style is
  `--single-quote --no-semi --print-width 140`); format only the lines you add.
- `export_schedules.py` needs OR-Tools (`~/dev/.sampcup-tools/bin/python`).

---

## 19. Mock tournaments, load tests, simulations

| Tool | Where it ran | What it proved |
|---|---|---|
| `tools/dummy_run.py` | Empty deployment on real AWS (2026-11-17) | 86 dummy players, 42 teams through the partner flow (43rd → waitlist), draw, 185 games, 9 judges playing all at once in 53 s with 20 spectators: 1,418 requests, no server errors, p50 195 ms, p95 354 ms. Found: the judge queue dropped an action on a 429 (now retried); standings recomputed too often |
| Load test (2026-11-18) | prod | 100 logged-in players, 60 spectators, 9 judges for 3 min hit the 10-run limit (~5% 429). Fixes: Lambda 1769 MB, slower per-user polling, stale-while-revalidate |
| `tools/mock_tournament.py` | prod, with real registrations (2026-11-18, 11-21, 11-22, 11-28, ...) | A whole day on a fast clock (`--speed 30` ≈ 20 s per game, the day in ~17 min), games at their own times, `--late` to make some start late. Pairs unteamed real players within their center (dummy partners fill gaps); real teams stay out |
| `tools/mock_steps.py` | prod (2026-11-29) | Same, in steps with a standing clock: `setup --at 09:00`, `clock --at 09:45`, `play --until 12:00` |
| `tools/late_day_sim.py` | offline (in-memory store, simulated clock) | 627 whole days with lateness scenarios: no stuck days, nothing started into Sabha; normal lateness absorbed |

**Mock protocol on prod** (history; the owner said on game day: **no more mocks**):
1. `tools/snapshot.py save ~/dev/sampcup-snapshot-before-mock.json` right before setup.
2. Temporary admin `mock-admin` (`app.cli create-admin`).
3. Run the mock; watch it to the end (a stalled court worker keeps registration closed).
4. Before restoring, diff the snapshot against the live table for **real** changes made
   meanwhile (an admin import, new accounts), and check the API log for admin writes.
5. `tools/mock_restore.py <snapshot> --dry-run`, then for real: restores the snapshot but keeps
   real players' account claims and password changes, staff changes and their locks,
   partner-request changes, and real logins. Then re-apply any real admin data changes.

**What mocks found and fixed** (each became a permanent rule):
- Games started as soon as a court was free, so teams were in two games at once → start only at
  the scheduled time and only when both teams are free; judge countdown and reasons.
- Court board showed "Free" wrongly → overview sends each court's own game.
- Nobody could tell the mock's time → the mock clock in the header.
- Logs were lost in a teardown → log group moved to the foundation layer.
- The Final's three cards spread down the bracket after delays → grouped with a series score.
- A refused judge message sat on the next game → it names its game and goes after 8 s.
- A judge moved to another court kept the old court → the screen follows the server's court.
- The owner's ideas during mocks: bracket confirmation, timeouts, injury stop, running-late
  times, admin time moves.

---

## 20. History and key decisions

| Date | What happened |
|---|---|
| Oct 2026 | Tournament format designed and locked (scheduler, ranking, docs 00-05). Rejected: Gold/Silver brackets, double elimination |
| 2026-11-02 | Application build started; M0 foundation (Docker, CI) |
| 2026-11-17 | Registration export received. App built (first on Postgres), then the owner chose **serverless AWS + Terraform**: moved to DynamoDB + Lambda + CloudFront; dummy tournament on AWS; torn down |
| 2026-11-18 | Admin created, real export imported, flyer-style redesign, player accounts (replacing team logins), staff renames and temporary passwords, Route 53, **sampcup.com live**; first mocks; load test → 1769 MB. Taken offline at night (snapshot + destroy) |
| 2026-11-21/22 | Back online; second mock; mock clock; official logo; backup sheet; logs kept through teardowns |
| 2026-11-23 | Claim by name + email; import every column; phone-number logins; volunteers list; backup-sheet round trip; judges renamed `court1`..`court9` |
| 2026-11-28 | Running-late projection, Sabha hold, settled groups, admin time moves; Rules and Guidelines tabs; 12-minute clock, first to 11 |
| 2026-11-29 | Step-by-step mock; bracket confirmation; one timeout per team; injury stop; judge follows court moves; import removes players |
| 2026-12-02 | `/live` TV board |
| 2026-12-06 | **Tournament day** (§21) |
| 2026-12-07 | Opponents' first names on players' own game cards; delays move lunches; import header fix. This handbook |

Decisions worth keeping (and why):
- **Serverless, free-tier, IaC-only, tear down when idle** (owner's money and safety rules).
- **Precomputed schedules** for every team count: zero risk on the day.
- **Polling + CloudFront 3-second cache** instead of WebSockets: fits Lambda and the 10-run limit.
- **Never rewrite official times when late:** show expected times; admins shift explicitly.
- **Sabha never moves**; games yield to it; an admin can override.
- **Admin confirms the bracket** before anyone sees Round of 16 teams.
- **Every column of the registration is kept, but private**; personal data never in git.
- **Rules shown word for word**; the app follows the owner's decisions where they differ.
- **Additive changes only while real users are on the site** ("we are adding new things, not
  removing anything"); never erase real accounts.

---

## 21. Game day, 2026-12-06

- 34 teams drawn (groups of 9, 9, 8, 8), **153 games** (136 group + 17 knockout), 9 courts,
  9 judges on phones, several admins, the big TV on `/live`.
- Started **40 minutes late**; admins applied two delays (30 + 10 minutes). The delays moved
  the games but **not the teams' lunch times** (some teams showed lunch at 11:59 with a game at
  12:22). Fixed by hand mid-day (+40 minutes on all 34 teams' `lunch_start`, with the owner's
  OK; lunch may run past 2:00); fixed in code on 2026-12-07.
- Late afternoon, a few group games due at 3:22 PM were held for Sabha ("Running late · about
  4:30 PM"). The owner wanted group play finished before the knockouts and was fine with Sabha
  starting a few minutes late, so admins used **Start anyway (admin)** on the judge screen.
- The owner planned to move the Final to court 3 by hand (the templates put it on court 1;
  court 3 is free after its 4:47 quarterfinal).
- Feedback: the day went very well. Players wanted to see the **names of the players on the
  opposing team** in their own view (only `/live` showed names) → added 2026-12-07.

---

## 22. Runbook: running a tournament day

**Weeks before**
- Settings (Admin > Overview): name, subtitle, venue, address, age group, contacts, guidelines,
  event date, team cap, registration open, backup sheet link.
- Import the registration export; re-import newer exports (always **Check file** first).
- Fix "No center" players; set logins for players without an email.
- Create staff: admins, `court1`..`court9` judges with their courts, volunteers. Hand out
  temporary PINs; everyone chooses their own at first login.
- Players claim accounts and form teams; watch Teams and pending requests.
- Post announcements as needed.

**The day before**
- Close team forming (untick "Players can form teams") when teams are final.
- Snapshot the table. Check `infra/ops.sh status`.
- Print nothing yet (schedule comes after the draw).

**Morning of**
- Check in teams as they arrive (Teams > Here). 32-42 checked-in active teams.
- Draw → Generate schedule → Lock. Print the Schedule and Teams tabs of the backup sheet.
- Judges log in on their court phones; the TV opens `sampcup.com/live` and presses Full screen.

**During play**
- Judges start games at their time; a late start is fine.
- Running late everywhere: **Running behind** with the time and minutes (games and lunches
  move). One game: change its time or court in the Games table.
- Wrong result: Results > Correct (with a reason). Wrong game started: Reset.
- Announcements for lunch, Sabha, awards.
- Watch the Audit log and `infra/ops.sh errors` from time to time.

**Sabha**
- Games that can't finish before Sabha are held; an admin can start one anyway.
- After group play: Draw & schedule > **Bracket** > **Confirm bracket**. A late group's games
  need another confirm.

**Knockouts and Final**
- QF, SF fill automatically. The Final is best of 3; game 3 cancels itself at 2-0.
- The champion appears on Home, Bracket and `/live`.

**After**
- Download results (CSV). Snapshot the table. Decide on teardown (§23).

**If the app goes down:** the backup sheet (§15), paper scores from the judges, then send the
sheet back when the app returns.

---

## 23. Shutting down and bringing back

**Before tearing down**
1. Download **results CSV** (Admin > Overview).
2. Snapshot the whole table: `TABLE_NAME=sampcup-prod python tools/snapshot.py save ~/dev/sampcup-snapshot-final.json`
   then `chmod 600` it. This file holds real personal data: keep it private (not in git, not on
   a shared drive) and delete it when no longer needed. DynamoDB point-in-time recovery also
   keeps 35 days, but it disappears with the table.
3. Optionally export the backup sheet (File > Download > .xlsx) and then stop its trigger
   (Apps Script > Triggers) so it stops polling a dead site.

**Teardown:** `TF_VAR_enable_custom_domain=true infra/destroy.sh -auto-approve`, run in the
background with its output to a log file (it does not ask for confirmation, and CloudFront
takes 10-20 minutes). Removes the app layer: site, CloudFront, Lambda, DynamoDB (with all
data), alarms, dashboard. Check afterwards: `aws dynamodb list-tables`, `aws lambda
list-functions`, `aws cloudfront list-distributions` show nothing of SampCup.
**Stays:** the state bucket (~$0), the Route 53 zone ($0.50/month), the certificate (free),
the API log group (30 days, then empty).

**Going fully to $0:** after the app layer is gone, `infra/foundation.sh destroy` removes the
zone, certificate and logs (then point the domain's nameservers back to Namecheap or let it
lapse). The state bucket has `prevent_destroy`; empty and delete it by hand-editing that
lifecycle rule only if the AWS account itself is being closed. Renew or drop the **domain at
Namecheap** (yearly).

**Bringing it back** (only while the foundation and state bucket still exist; after the
final shutdown of 2026-12-07, use "New AWS account" below):
1. `infra/deploy.sh apply` (one person runs it). 2. `python tools/snapshot.py restore <file>`
(brings back players, teams, staff with their logins). 3. Verify the site. A fresh table has
only a default TOURNAMENT item until restored. For a fresh start instead:
`app.cli create-admin`, `create-judges`, then settings.

**New AWS account:** `cd infra/bootstrap && terraform init && terraform apply`, then
`infra/foundation.sh apply`, point the domain's nameservers at the new zone, wait for the
certificate, then `infra/deploy.sh apply`.

---

## 24. Known leftovers and ideas not built

Leftovers to clean up:
- **Privacy in the public repo:** `docs/TRACKER.md` names real organizers and real usernames;
  some tests and comments use real first names or usernames as examples. Git history keeps
  them even if the files are changed. Options: make the GitHub repo private (simplest), scrub
  the files, and/or rewrite history (destructive; needs a force push).
- `infra/terraform/errored.tfstate` (from an interrupted apply on 2026-11-18) sits in the local
  clone; git-ignored, but it contains secrets (origin secret) and ids: delete it locally.
- Old feature branches on GitHub and locally; stale local `main`.
- Uncommitted mock-tool edits (§2).
- `DEPLOY.md` says judges are `court-1..court-9`; the CLI makes `court1..court9`.
- Templates put the Final on court 1 (home page text too).
- `Team.password_hash` and `PartnerRequest.password_hash` are unused leftovers of team logins.
- `/display` is superseded by `/live`.
- Alarm email has no subscriber.
- Tournament Resources docs 01 and 03 describe the first plan.

Ideas raised but not built (owner's choices at the time):
- Free courts taking over a late court's next game (simulation showed it pushed games past
  Sabha); a minimum break between a team's games; protecting lunch from delays beyond shifting.
- Per-court TV pages (`/court1`..`/court9`): built, then removed when the venue declined the TVs.
- QR code poster for the site; an AWS failure drill (judge phone offline mid-game).
- Email/SMS notifications (owner: in-app banners only).

---

## 25. Working agreement: the owner's role, Claude's role

**The owner** decided everything about the tournament and the product: format, rules, look,
which features, what goes live and when. The owner supplied the flyers, logo, murti and BAPS
artwork, the registration exports, the rules and guidelines documents, the venue facts, and
ran the admin side on the day (with other admins and 9 judges).

**Claude** designed and wrote the code, tests, infrastructure and tools; ran mocks,
simulations and load tests; deployed only with the owner's explicit go-ahead; watched logs and
alarms; kept TRACKER.md and memory notes; and reported plainly what was done and verified.

Rules that held throughout (keep them for any continuation):
- Every cloud resource via Terraform; serverless and free tier first; never over-create.
- Ask before every production deploy, every write to production data, any teardown.
- The repo is public: no secrets, real player data, organizer names, emails, phones, account id.
- With real users on the site: additive changes only; never erase or release real accounts.
- Never reword the official rules or guidelines.
- No mock tournaments on production unless the owner asks anew.
- Keep `/staff` separate from player logins; team counts off public pages.
