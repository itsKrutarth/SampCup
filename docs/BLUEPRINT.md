# Blueprint: building the next tournament app

This is the recipe for building the next BAPS tournament app, such as another SAMP Cup
(pickleball) or a volleyball, basketball or cricket day. It is based on SampCup 2026, which ran a
153-game, 9-court day on 2026-12-06 on a near-zero AWS bill. With it, the
organizers should only need to supply **the new tournament's rules and the event facts**;
everything else (structure, hosting, look, pages, roles, scheduling, live scoring, backups,
operations) follows from here.

Read it together with **[HANDBOOK.md](HANDBOOK.md)**, which documents every part of the
SampCup app as built. This file says *what to build and why*; the handbook says *how the
previous one did it*, down to each page, box and API.

---

## Contents
0. [How to start a new build (the first conversation)](#0-how-to-start-a-new-build)
1. [Intake sheet: what the organizers provide](#1-intake-sheet-what-the-organizers-provide)
2. [Expectations: BAPS, organizers, users](#2-expectations-baps-organizers-users)
3. [Product: the pages and features to build](#3-product-the-pages-and-features-to-build)
4. [Brand kit: making it look like the flyer](#4-brand-kit-making-it-look-like-the-flyer)
5. [Roles and powers](#5-roles-and-powers)
6. [Designing the tournament format and the schedule](#6-designing-the-tournament-format-and-the-schedule)
7. [Live game operations](#7-live-game-operations)
8. [Real-time updates and offline judges](#8-real-time-updates-and-offline-judges)
9. [Registration, accounts and teams](#9-registration-accounts-and-teams)
10. [Backups: the Google Sheet and paper](#10-backups-the-google-sheet-and-paper)
11. [Architecture, stack and data model](#11-architecture-stack-and-data-model)
12. [Hosting on AWS with Terraform](#12-hosting-on-aws-with-terraform)
13. [CI/CD and quality gates](#13-cicd-and-quality-gates)
14. [Testing and rehearsals](#14-testing-and-rehearsals)
15. [Project plan and timeline](#15-project-plan-and-timeline)
16. [Game-day runbook](#16-game-day-runbook)
17. [Working agreement: the owner's role, Claude's role](#17-working-agreement-the-owners-role-claudes-role)
18. [Lessons learned](#18-lessons-learned)
19. [Adapting to another sport: volleyball worked through](#19-adapting-to-another-sport-volleyball-worked-through)
20. [What to reuse from SampCup, file by file](#20-what-to-reuse-from-sampcup-file-by-file)
21. [Launch checklist](#21-launch-checklist)

---

## 0. How to start a new build

Start the first session with something like:

> Read `docs/HANDBOOK.md` and `docs/BLUEPRINT.md` in the SampCup repo. We are building
> **<event name>** for **<sport>** on **<date>** at **<venue>**. Here are the tournament rules:
> <paste or attach>. Fill in the intake sheet (§1) from them, list what's missing, and ask me.
> Then propose the format (§6), the plan (§15), and start.

Claude should then:
1. Fill the intake sheet (§1) from what was given; ask only the missing questions, grouped.
2. Propose the tournament format and check it fits the day (§6), with numbers: games per team,
   slots, courts, when group play ends, when the Final ends.
3. Confirm the infra plan and costs (§12), then start a **new repo** (copying SampCup's
   structure, §20) or a new branch of this one.
4. Keep a tracker (`docs/TRACKER.md`) and a handbook for the new app from day one.

---

## 1. Intake sheet: what the organizers provide

Fill every line before writing the schedule engine. Values from SampCup 2026 are shown as the
example.

### Event
| Question | SampCup 2026 |
|---|---|
| Event name, year, subtitle (ribbon), tagline | SAMP Cup 2026 · "Yuvak Mandal" · "Unity in every rally" |
| Sport and discipline | Pickleball, doubles |
| Organizing group, region, age group | BAPS Yuvak Mandal, New England, age 22-35 |
| Date, venue name, address | Sunday 2026-12-06, Rt. 12 Pickle, West Boylston, MA |
| Courts/fields available, and their numbers | 9 courts (1-9) |
| Venue hours, Wi-Fi quality, power, screens/TVs | ~9 AM-7 PM; one big TV (used for `/live`) |
| Day program (fixed blocks) | 9:00 breakfast/check-in · 9:45 Aarti · 10:00 first serve · 12-2 rolling lunch · 3:30-4:30 Sabha · 4:30 knockouts · 5:55 Final · 7:00 wrap-up |
| Contacts to show (kept in the database, never in git) | Names and phones of organizers |
| Domain | sampcup.com (Namecheap) |

### Teams and registration
| Question | SampCup 2026 |
|---|---|
| Players per team (min, max, substitutes) | 2 (doubles), no subs |
| Team rules (same center? mixed? age?) | Both players from the same center |
| Expected teams (min-max), hard cap, waitlist | 32-42, cap 42, waitlist beyond |
| Where registrations come from | MySatsang export (.xlsx), uploaded by an admin |
| Columns in the export | Created date, Card Name, Customer Email, BAPSId, FirstName, LastName, MISID, Center, Zone, Region, Gender, T-shirt, Volunteer |
| How teams form | Players invite a partner in the app; admins can pair anyone |
| Player login | Phone number + own password, after claiming with name + registration email |

### Game rules
| Question | SampCup 2026 |
|---|---|
| Scoring (points to win, win by 2?, cap) | First to 11, no win by 2 |
| Time limit, what happens at time | 12 minutes; leader wins; tied → next point wins |
| Sets / best of | One game; Final best of 3 |
| Timeouts | One 30-second timeout per team per game |
| Injury / referee stoppage | Clock stopped as long as needed |
| Forfeit score | 11-0 |
| Changeover between games on a court | 5 minutes (17-minute slots) |

### Format and ranking
| Question | SampCup 2026 |
|---|---|
| Group stage? How many groups, how are they formed | 4 groups by a random draw at check-in |
| Games per team guaranteed | At least 8 |
| Rest rules | Max 2 games in a row; no wait longer than lunch; lunch 51 min inside 12-2 |
| Standings order | Wins → points scored → avg game time → points allowed → head-to-head → seeded draw |
| Who advances, bracket pairings | Top 4 per group → R16 (A1-B4, C2-D3, D1-C4, B2-A3, C1-D4, A2-B3, B1-A4, D2-C3) |
| Knockout rounds and times | R16 4:30, QF 4:47, SF 5:21, Final 5:55 (best of 3, court 1) |
| Must anything never move? | Sabha never moves; games yield to it |

### People and brand
| Question | SampCup 2026 |
|---|---|
| Admins, judges (one per court?), volunteers | Several admins, 9 judges, volunteers |
| The official rules document (shown word for word) | "SAMP CUP 2025: Official Rules" + the owner's changes |
| Staff guidelines (shown to staff only) | "Referee Guidelines" pasted into the admin settings |
| Flyer(s) for the look | Navy, ribbon red, cream, gold; Anton wordmark |
| Logo (transparent PNG/SVG/WebP) | SAMP Cup shield logo |
| Murti image for the home header | Bhagwan Swaminarayan |
| BAPS footer artwork | Pramukh Swami Maharaj, BAPS emblem, Mahant Swami Maharaj |

---

## 2. Expectations: BAPS, organizers, users

### 2.1 BAPS and the organizers
- **It is a satsang event first.** The day carries Aarti before the first game and a Sabha in
  the afternoon. **Sabha never moves and no game runs into it**: games yield, and only an
  admin can override (on the day the organizers chose to let a few late group games finish
  and start Sabha a little late; that was their call, made live).
- **Sacred imagery, as approved by the owner last time:** the Bhagwan Swaminarayan murti at
  the top of the home page hero; the BAPS artwork (Brahmaswarup Pramukh Swami Maharaj, the BAPS
  emblem, Pragat Brahmaswarup Mahant Swami Maharaj) in the footer of every page; respectful,
  complete alt text. Ask the organizers to confirm placement again for a new event; do not
  place these images anywhere else without asking.
- **Tone:** warm, simple, unity-focused. Sportsmanship rules include "No trash talk". No ads,
  no tracking, no third-party scripts or fonts.
- **Privacy:** registrations come from MySatsang and contain personal data. Personal data stays
  in the database and admin screens only; never in git, logs, or public pages. Player names are
  visible to other players only within their own center until teams form; formed teams and
  their members are public. Team counts are kept off public pages.
- **Money:** near-zero cost. Serverless, free tier, nothing running while idle, tear down
  after the event. The previous app's only fixed AWS cost was the Route 53 zone
  ($0.50/month); the rest stayed in the free tier or cents (`infra/ops.sh cost` shows the
  month), plus the yearly domain registration.
- **Control:** organizers decide everything about the format and the rules; the app never
  rewrites rules on its own, and every result change is audited with who and why.
- **Reliability over features:** a backup sheet and paper fallback exist; the app is rehearsed
  with full mock days before the event.

### 2.2 What each user expects
| User | Expectations that shaped the design |
|---|---|
| **Player** | Open the site on a phone, log in with something they remember (their phone number), and immediately see: my next game, the court, the time (and "running late · about"), **who I play, with their players' names**, my lunch time, my results, my group standing. No refresh button |
| **Spectator / parent** | No login. Live scores, schedule by team/group/court, standings, bracket, champion |
| **Judge** | One court, one phone, big buttons. Can't start too early or into Sabha, can't enter an impossible result, works with bad Wi-Fi (scores queue and resend), sees why a game can't start yet and what's next on the court. If an admin moves them to another court, the screen follows |
| **Admin** | Preview before any bulk change (import), undo/correct anything with a reason, warnings before trouble (Sabha overlap, team double-booked), a one-click shift when the day runs late (games and lunches together), bracket confirmation before it goes public, an audit log, a results export |
| **Volunteer** | Read the staff guidelines on a phone |
| **Venue screen** | A read-only full-screen board with every court's live score and clock, readable from far away, that never needs touching |

---

## 3. Product: the pages and features to build

Build the same set of pages; adapt the content to the sport. Each item below is specified in
detail, with its exact behavior last time, in HANDBOOK §11.

### Public (no login)
1. **Home**: phase-aware. Before play: hero (murti, logo, wordmark + year, ribbon subtitle,
   sport line, tagline), date, age group, venue with Directions, countdown to first serve,
   call-to-action buttons (create account / log in / my team), "at a glance" numbers. During
   play: live ticker, champion card, "your game", court board, up next, leaderboard. Always:
   "How it works" (4 steps), the day timeline, contacts.
2. **Rules**: the official rules word for word.
3. **Schedule**: filters (group chips, court, team by name); a player's own day by default;
   playing now → coming up (by time slot) → completed (newest first).
4. **Standings**: one card per group, qualifying places marked, the tiebreak step shown.
5. **Bracket**: rounds as columns, the Final's series score, the champion.
6. **Team page**: team, players, center, group, lunch, rank, next game, all games.
7. **Live board** (`/live`): the venue TV page (HANDBOOK §11.12).

### Players
8. **Join** (claim account), **Login**, **My team** (team view, invitations, partner/roster
   picker), **Choose your own password**.

### Staff
9. **Staff login** (reachable from the footer only), **Guidelines** (staff only),
   **Judge screen**, **Admin** with tabs: Overview/Settings, Players (import), Teams, Draw &
   schedule (draw, generate, lock, bracket confirmation, running behind, per-game time and
   court), Results (correct, reset), Announcements, Staff, Audit log.

### Cross-cutting features
- Announcement banners on every page and on the live board.
- Venue clock in the header (and a "Mock" clock during rehearsals).
- "Running late · about h:mm" on every game card.
- Opponents' player names on a player's own game cards.
- Installable on phones (manifest, icons), a short intro animation once per visit.
- Everything readable on a small phone first; tables become cards on phones.

---

## 4. Brand kit: making it look like the flyer

**Derive the palette from the flyer**, as SampCup did (navy background, ribbon red, cream
text, gold accent):
1. Background: the flyer's darkest dominant color (a 4-step scale: 950/900/800/700 for
   outlines, page, cards, raised cards).
2. Text: the flyer's light color (cream rather than pure white).
3. Primary: the flyer's brightest accent (gold): buttons, active tab, highlights.
4. Ribbon/alert: the flyer's strong secondary (red): subtitle ribbon, banners, knockout gradient.
5. One distinct color per group (red, blue, green, gold last time), used on team badges,
   group cards and filter chips. Check contrast on the background.
6. Dark theme only was fine; it matches the flyer and saves design effort.

**Fonts** (bundled locally with @fontsource, never loaded from Google): a condensed display
face for the wordmark (Anton), a tall all-caps face for headings (Bebas Neue), a clean body
face (Outfit). Pick ones that match the flyer.

**Layout of the frame** (copy SampCup's `Layout.tsx` and `styles.css` shell):
| Element | Spec used last time |
|---|---|
| Header | Sticky, translucent with blur (solid on phones). Logo 38 px tall + uppercase wordmark + small "2026 · New England". Nav pills on the right (active = primary color). Venue clock pill |
| Phone nav | Under 48 rem the nav becomes a fixed bottom tab bar, icons over short labels, up to 7 tabs |
| Banners | Under the header, accent-tinted cards with a megaphone icon |
| Content | Max width 72 rem, 1 rem padding |
| Footer | Links (Rules, Schedule, Standings, Bracket, Login, Staff area), BAPS artwork (max 52 rem wide), "Event · tagline" |
| Home hero | Rounded card with the flyer's motifs (arcs, a court grid, a ball). Murti (max 15 rem / 62% wide), logo (7-8.5 rem tall, soft halo), wordmark (Anton, `clamp(3.4rem, 15vw, 6rem)`, light fill with a dark 5 px outline and drop shadow, like the flyer), year under it, ribbon subtitle (red, notched ends), sport line, tagline, big date |
| Logo elsewhere | Auth pages 110 px, live board 72 px (180 px in its pre-game hero) |

**Assets to request:** logo (transparent, ≥ 600 px tall), murti image, BAPS footer artwork,
the flyer itself (for colors), app icons (or make them from the logo: 32, 180, 192, 512 px).
Convert photos to WebP; give every `<img>` width and height.

---

## 5. Roles and powers

| Role | Powers | Limits |
|---|---|---|
| **Visitor** | All public pages, the live board | None needed |
| **Player** | Claim their account; see center-mates; invite/accept teammates; see their team's day | Their own center; can't change a team once formed |
| **Volunteer** | Guidelines | Nothing else |
| **Judge** | Run games on their court: start, score, timeouts, stoppage, final, forfeit | Their court only (an admin can move them); never start before the time or into Sabha |
| **Admin** | Everything: settings, import, players' logins, teams, check-in, draw, schedule, delays, moves, bracket confirmation, corrections, resets, announcements, staff, audit, export; start games early or anyway | Every result change needs a reason and is audited |

Accounts: staff are created by admins (or the CLI) with a temporary password/PIN that must be
changed at first login. Admin passwords 8+, PINs 4+, player passwords 6+.

---

## 6. Designing the tournament format and the schedule

This is the part that changes most with the sport. Work in this order, and get the
organizers' agreement on the numbers before building screens.

### 6.1 Do the arithmetic first
```
slot length        = play time + changeover                      (pickleball: 12 + 5 = 17 min)
play window        = first serve → start of the blocking program  (10:00 → 3:30 PM)
slots available    = floor(play window / slot) per court           (19 per court)
court-slots        = courts × slots                                (9 × 19 = 171)
games needed       = teams × games per team / 2 (+ rematches)      (42 × 8 / 2 = 168 ≤ 171)
```
That calculation set SampCup's cap at 42 teams (43 would need 172 > 171). Do it for every
team count in the expected range and pick the cap from it.

### 6.2 Format rules to decide
- Groups: how many, sizes as even as possible, formed by a random draw at check-in (team
  numbers → groups), so nobody can pick their group.
- Games per team (a floor every team gets; add rematches in small groups).
- Rest: max games in a row, max wait between games, a guaranteed meal break inside a window,
  latest first game.
- Knockout: how many advance, pairings that keep group-mates apart until late, rounds with
  fixed times and courts, a rest slot before the semis and the Final, the Final's format.
- Ranking order and what "game time" means for a tiebreak (or drop time-based tiebreaks).

### 6.3 Precompute every possible day
Never solve the schedule on the day. For each team count in the range:
1. **Scheduler** (`Tournament Resources/sampcup_scheduler.py`): Google OR-Tools CP-SAT. Model
   one group at a time with a share of the courts (SampCup: 2 courts per group + the 9th
   rotating) so it solves in minutes and deterministically (single thread, fixed seed). A
   whole-field solve with parallel workers failed at 42 teams.
2. **Rule checker** (`check_schedule.py`): verifies every rule on the output independently of
   the solver.
3. **Simulator** (`simulate_tournament.py`): plays 200 random tournaments per team count
   (random results) to prove the knockout and ranking always work.
4. **Export** (`tools/export_schedules.py`): one JSON template per team count into
   `backend/app/schedule_data/`, with times as venue "HH:MM", groups, lunches, group games
   (slot, time, court, group, team numbers) and knockout games (code, round, time, court,
   `source_a/b` like `A1` or `W:QF-1`, prerequisites, where the winner goes). See HANDBOOK §9.1.
5. Also export printable CSVs (per-team slips, court plan) for paper backup.

Put things the organizers may change on the day **in data, not code**: the Final's court, the
day's end time, Sabha/meal windows, courts count. (SampCup hard-coded several; see §18.)

### 6.4 Ranking
Write the ranking as one small pure module (`ranking.py`) with its own self-tests, used by
the backend and ported to the backup sheet. Return for each team the step that separated it
from the team above (`decided_by`), and reject impossible results (ties, a winning score that
isn't the target, etc.). End with a **seeded** random draw so results are repeatable.

---

## 7. Live game operations

Every rule below exists because of a real problem found in rehearsals or on the day.

1. **A game never starts before its time** (1-minute grace for phone clocks), but may start any
   time after (teams not ready). Admins can start early.
2. **A game can't start while one of its teams is still playing** elsewhere; the judge screen
   says why ("Team X is still playing on court 5").
3. **The blocking program comes first** (Sabha): a game that can't finish before it starts is
   held until it ends; admins can override.
4. **Never rewrite official times when late.** Compute an expected start for every game (court
   free, teams free, changeover, median game length so far, program blocks) and show
   "Running late · about h:mm" when 3+ minutes behind. It heals itself when courts catch up.
5. **Whole-day shift** for a late start or long delay: moves every not-started game from a time
   by N minutes **and every team's meal break with them** (forgotten in 2026; fixed after).
   Warn about overlaps with the program and the end of the day.
6. **Move one game** (time or court) with warnings about clashes; the judge of the new court
   sees it at once.
7. **Knockouts fill themselves** from standings and winners, but **an admin confirms the first
   knockout round** before the public sees it (correct standings checked during Sabha). A group
   whose top places can no longer change fills early.
8. **Results:** validated against the rules; every change audited (who, when, old → new, why);
   corrections and resets by admins only, with a reason; downstream knockout games re-fill, and
   started ones are flagged, never silently changed.
9. **Timeouts and stoppages** pause the clock and don't count as game time.
10. **Concurrency:** every game has a version; two devices can't overwrite each other.

---

## 8. Real-time updates and offline judges

- **Polling, not sockets.** Pages re-fetch every few seconds while visible; CloudFront caches
  public answers for 3 seconds (`s-maxage=3, stale-while-revalidate=10, stale-if-error=60`),
  so the API sees about one request per URL per 3 seconds however many phones watch. This was
  essential with a 10-concurrent-Lambda account limit.
- **Design rule:** anything many people watch is a shared public URL; per-user URLs poll
  slowly (30-60 s); the TV polls the same public overview as everyone (3 s).
- **Stale data stays on screen** with a "Reconnecting…" note; never blank a page on an error.
- **Judge offline queue:** every judge action is saved in the browser and sent in order;
  network errors and throttling retry automatically; refusals show a short message naming the
  game and are dropped so the queue never blocks. Server actions are idempotent (a retried
  start/final is accepted).
- Polling intervals used: HANDBOOK §10.

---

## 9. Registration, accounts and teams

### 9.1 The registration export
- Admin uploads the MySatsang export (.xlsx or .csv). **Two steps: Check file (preview of every
  change), then Import.** Keep every column. Match headers loosely (case, spaces, bracketed
  notes). Match people by first + last name + email, with fallbacks (name + center, IDs, unique
  name). Empty cells never erase data. Rows marked Volunteer go to a separate list.
- Re-uploads are normal (registrations keep coming): the preview shows new, updated, center
  changes, removed, missing center, missing email, duplicates.
- **Safety stop:** refuse a file that would remove more than half the players (a wrong file
  once switched off everyone).

### 9.2 Accounts
- A player **claims** their account with name + registration email (proves they are the
  registered person without sending emails), choosing a login (their **phone number**, easy to
  remember on the day) and a password.
- Admins can set a temporary login for anyone, and **release** a wrongly claimed one.
- Staff: admin-created, temporary password/PIN changed at first login.

### 9.3 Forming teams
- Pairs (pickleball): invite → accept, same-center rule, unique team names (case-insensitive),
  a cap with a waitlist, admins can pair anyone. After a team forms only admins change it.
- **Larger rosters** (volleyball etc.): a captain creates the team and invites players of
  their center; players accept; the team is "ready" at the minimum roster size; a maximum
  roster and an admin override. Or, if the organizers prefer, admins build teams from the
  export and players only log in to follow them. Decide this in the intake.
- Check-in on the day decides who is drawn.

---

## 10. Backups: the Google Sheet and paper

- **Backup Google Sheet** (copy `tools/backup-sheet/`): copies the public API every minute;
  in an outage switches to manual, ranks with the same rules, fills the bracket; when the app
  returns it sends every changed row back to an admin endpoint that applies them in schedule
  order. Free; tested against the app in CI. Adapt the ranking port and the score columns to
  the new sport.
- **Paper:** print the schedule and team list after the draw; judges keep paper scores if the
  app and the Wi-Fi both fail.
- **Data snapshots:** a script that saves/restores every table item; take one before every
  deploy and rehearsal, and after the event.

---

## 11. Architecture, stack and data model

Reuse the SampCup architecture unchanged (HANDBOOK §4, §6, §7):

| Layer | Choice | Why |
|---|---|---|
| Frontend | React + TypeScript + Vite, one CSS file with design tokens, lucide icons, bundled fonts | Fast on phones, no outside requests, easy for Claude to maintain |
| API | FastAPI (Python 3.12) on AWS Lambda via Mangum, behind a function URL | Pay per request, no server |
| Data | One DynamoDB table, `pk` = kind, `sk` = id; whole-kind queries; versioned writes; lock items for uniqueness; counters for ids; TTL for sessions and rate limits | Tiny data, zero idle cost, simple code |
| Edge | CloudFront: site from private S3, `/api/public/*` cached 3 s, `/api/*` uncached, secret header to the API | One domain, HTTPS, absorbs load |
| Auth | Bearer tokens (hash stored), scrypt passwords, roles, temporary passwords, rate limits per IP + account | No third-party auth needed |

**Data model to start from** (generalize `Match` for the sport):

| Kind | Notes for a new sport |
|---|---|
| TOURNAMENT | Settings, mock clock, backup sheet link, bracket confirmation. Add: courts count, Final court, day end, sport label |
| PLAYER / VOLUNTEER | Same (every export column) |
| TEAM | Add `captain_id`, roster limits if teams are larger than 2 |
| REQUEST | Invitations (captain → player for rosters) |
| STAFF, SESSION | Same |
| MATCH | Keep code, phase, group, round, court, times, sources, prereqs, status, version, pauses. Replace `score_a/b` with the sport's scoring (e.g. `sets: [[25, 21], [19, 25], [15, 12]]` plus `sets_a/b`), and `end_reason`/`seconds` with what the ranking needs |
| AUDIT, ANNOUNCEMENT, DELAY, COUNTER, LOCK#*, RATE | Same |

---

## 12. Hosting on AWS with Terraform

Copy `infra/` and rename the prefix (`sampcup` → the new event). Same three layers:
1. **bootstrap** (state bucket, once per AWS account),
2. **foundation** (Route 53 zone, ACM certificate, API log group; long-lived),
3. **app** (S3, CloudFront, Lambda, DynamoDB, alarms, dashboard; torn down when idle).

Rules (owner, 2026-11-17, still in force): **every resource via Terraform**, serverless and
free tier first, don't over-create, always keep logs and alarms, tear down when idle.

New-account checklist:
1. AWS account with a CLI user; region us-east-1. Note the account's **Lambda concurrency
   limit** (new accounts: 10). Design polling for it (§8); raising it is a support request,
   not Terraform.
2. `cd infra/bootstrap && terraform init && terraform apply`.
3. `infra/foundation.sh apply`; set the domain's nameservers at the registrar to the zone's four
   name servers; wait for the certificate (`output certificate_status` = ISSUED).
4. `infra/deploy.sh apply` (adds the domain once the certificate is issued).
5. `app.cli create-admin`, `create-judges --courts N`, then settings in Admin > Overview.
6. Alarm email: `-var alert_email=...` and **confirm the subscription email** (it silently
   stays unconfirmed otherwise).

Costs to expect: Route 53 zone $0.50/month; everything else inside the free tier or cents.
Domain registration yearly at the registrar. `infra/ops.sh cost` shows the month.

Improvement for next time: add a **staging stack** (same Terraform with `environment=staging`
and its own state key) for rehearsals, so mocks never run on the production table with real
people's data (§18).

---

## 13. CI/CD and quality gates

Copy `.github/workflows/ci.yml`: backend (ruff check, ruff format, pytest with a 90% coverage
gate), frontend (eslint, typecheck, vitest with 90% gates, build), the ranking module's
self-tests, infra (terraform fmt/validate of all layers, build the Lambda zip and check it),
the local stack in Docker (health checks), gitleaks over history. Pin actions to commit hashes
(public repo).

Deploys are manual, from the owner's machine, only with the owner's go-ahead (§17), with a
snapshot before and a data comparison after (HANDBOOK §17.2). Use `-target` when a plan
contains unrelated changes.

---

## 14. Testing and rehearsals

| Level | What | When |
|---|---|---|
| Unit/API tests | Every service rule, every endpoint, on moto (fake AWS) | Always (CI) |
| Full-day test | A whole tournament through the API in one test | Always (CI) |
| Format proof | Rule checker + 200 simulated tournaments per team count | When the format changes |
| Offline lateness simulation | Hundreds of days with late games on a simulated clock | When start/late rules change |
| Dummy run on AWS | Fake registrations, partner flow, draw, every game played by N judge workers at once, spectators polling | After the first deploy |
| Load test | Realistic players/spectators/judges for minutes; watch throttles | After any change that adds requests |
| Mock tournaments | The whole day on a fast clock on the deployed site, staff using real screens | 2-4 times before the event (on staging next time) |
| Backup-sheet test | The sheet's script run against a simulated day in CI | Always |

Mocks found most of the real problems (HANDBOOK §19): start rules, court board, mock clock,
logs, bracket display, judge messages, court moves. Plan for them.

---

## 15. Project plan and timeline

SampCup's real timeline: format designed and locked in October; app built 2026-11-02 →
2026-12-06 (about 5 weeks), live on the domain from 2026-11-18 while registration ran.

| Weeks before | Milestone |
|---|---|
| T-8 to T-6 | Intake sheet complete; format decided and proven (scheduler, checker, simulator); flyer and assets received |
| T-6 | Repo, CI, local stack (copy SampCup); data model; import of a sample export |
| T-5 | Accounts, teams, admin basics; deploy to AWS; domain live; real export imported; registration opens |
| T-4 | Schedule engine (templates), judge screen, standings, bracket, public pages |
| T-3 | Live updates, live board, announcements, delays, corrections, audit; dummy run and load test |
| T-2 | Backup sheet; first mock; fixes; rules and guidelines pages |
| T-1 | Second/third mock with the real staff on their phones; staff accounts; freeze features |
| T-0 week | Only fixes; snapshot; runbook walkthrough with admins and judges |
| Day | Run it (§16) |
| T+1 | Feedback fixes if the app stays; results export; snapshot; handbook; teardown |

---

## 16. Game-day runbook

Use HANDBOOK §22 as the template. Summary:
1. **Before:** settings, imports, staff accounts (judges' temporary PINs handed out), close
   team forming, snapshot, `ops.sh status`.
2. **Morning:** check in → draw → generate → lock; print backups; judges log in; the TV opens
   `/live` full screen.
3. **During:** judges start at the time; shift the whole day if late (games + meals move); move
   single games; correct with reasons; announcements; watch the audit log and `ops.sh errors`.
4. **Program break:** held games wait (admin override only if the organizers decide); confirm
   the bracket after group play.
5. **Knockouts:** automatic filling; the Final; the champion shows everywhere.
6. **After:** export results, snapshot, feedback, teardown decision.

Roles on the day: one admin at the control desk (delays, moves, bracket), one admin floating
(check-in, corrections), one judge per court, someone watching the TV board, a volunteer lead
with the guidelines.

---

## 17. Working agreement: the owner's role, Claude's role

**The owner (organizer)**
- Decides the format, the rules, the look, the features and their priority.
- Supplies the rules documents, flyers, logo, sacred images, registration exports, venue facts,
  contacts, staff list.
- Gives explicit go-ahead for every production deploy, every production data change, every
  teardown; runs the AWS credentials.
- Tests in rehearsals on real phones; runs the day.

**Claude**
- Turns the rules into the intake sheet, the format, and a plan; asks only what's missing.
- Writes the code, tests, infrastructure and tools; keeps CI green and coverage ≥ 90%.
- Deploys only when told to, says who runs the command, snapshots first and verifies after.
- Watches logs and alarms; reports plainly what was done, what was verified, what failed.
- Keeps the tracker, the handbook and the memory notes current.

**Rules of engagement** (all came from the owner):
- Infrastructure only through Terraform; serverless, free tier, no over-creation.
- The repo is public: no secrets, personal data, organizer names, emails, phones, account ids.
- With real users on the site: additive changes only, never erase or release real accounts.
- Never reword the official rules or guidelines; change the app when the owner decides.
- No rehearsals on production with real data unless the owner asks (use staging).
- Commit/push only when asked; branch first.

---

## 18. Lessons learned

1. **Meals must move with delays.** The whole-day shift moved games but not lunches on the day;
   teams saw lunch at 11:59 with a game at 12:22. Any "shift" must move every time-bound thing.
2. **Players want to know who they play by name**, not just the team name, on their own screens.
3. **Rehearse with the real staff on real phones**: most fixes came from mocks.
4. **Start rules need both "not before the time" and "teams free"**, or teams end up in two
   games at once when courts run fast.
5. **Show expected times; don't rewrite the schedule** when late. People trust the printed
   times and the "about" label together.
6. **A program block (Sabha) needs an explicit hold rule and an admin override**, and the
   organizers will use the override.
7. **Admin confirmation before publishing the bracket** prevented a wrong bracket being seen.
8. **Preview every bulk import** and refuse obviously wrong files.
9. **Polling + edge cache** handles a whole venue on a 10-run Lambda limit; per-user fast polling
   does not. Give Lambda a full vCPU (1769 MB).
10. **Judges need an offline queue** and idempotent server actions.
11. **Keep logs outside the teardown layer**, or a teardown deletes yesterday's evidence.
12. **Rehearse on a separate stack.** Mocks on production with real people forced careful
    restores (keeping real sign-ups made during a mock; once an admin imported a file 20 s after
    the snapshot).
13. **Say who runs each deploy**: two simultaneous deploys broke an apply.
14. **Long Terraform applies** (CloudFront) can outlast tool timeouts: run in the background;
    a killed apply leaves a state lock.
15. **Confirm the alarm email subscription**, and re-check it before the event.
16. **Make venue facts data, not code:** courts count (hard-coded `9` in several frontend files
    and `1 <= court <= 9` in the backend), group letters (`A-D` chips), the 12-minute clock
    (`GAME_SECONDS`, `CLOCK_CAP`), the Final's court (templates and home text), the day end
    (`18:40` in `apply_delay`), the sport text on the home page. Put them in the tournament
    settings or the template next time.
17. **Phone number as login** worked well; claiming with name + registration email avoided
    email verification.
18. **Hidden team counts and same-center-only player lists** kept privacy without friction.
19. **A TV board** at the venue was loved; build it early.
20. **Write the handbook while building**, not after.

---

## 19. Adapting to another sport: volleyball worked through

Everything in §2-§17 stays. What changes (confirm each with the organizers: these are typical
values, not decisions):

| Area | Pickleball (SampCup) | Volleyball: questions and typical answers |
|---|---|---|
| Team | 2 players, same center | Indoor 6 on court (roster maybe 6-10, subs allowed) or grass/beach 2 or 4; mixed-gender rules?; same center or mixed centers? |
| Forming teams | Invite one partner | Captain + roster invites, or admins build teams; minimum roster to be "ready" |
| Courts | 9 pickleball courts | Often 2-4 volleyball courts in a gym: far fewer games at once |
| Game | First to 11, 12-min clock, one game | Rally scoring; e.g. best of 3 sets to 25 (third to 15), win by 2, maybe a point cap; or a single timed set for group play |
| Slot length | 17 min (12 + 5) | Set or match length + warm-up/changeover; often 30-50 min per match: compute §6.1 |
| Games per team | 8+ | Likely 3-5 group matches; groups of 4-5 |
| Timeouts | 1 × 30 s per team per game | Typically 2 per team per set |
| Judge screen | Points, timer, timeouts, injury stop, end reasons | Points per set, set number, set won/lost, side switch reminders, timeouts per set, maybe server rotation (usually not needed) |
| Live board tile | Score + clock | Sets won + current set score (+ a clock if timed) |
| Ranking | Wins → points → avg time → points allowed → H2H → draw | Typical: match wins → sets ratio or difference → points ratio or difference → H2H → draw |
| Forfeit | 11-0 | e.g. 2-0 in sets, 25-0 per set |
| Knockout | Top 4 of 4 groups → R16; best-of-3 Final | Fewer teams likely: top 2 per group → QF/SF; Final best of 3 or 5 sets |
| Program | Aarti, lunch, Sabha | Same blocks; Sabha never moves |

Code to change for volleyball:
- `ranking.py` (+ its sheet port), `check_game` validation, `Match` scoring fields, `scoring.py`
  finish/forfeit, the judge screen, `MatchCard`, `/live` tiles, standings columns, the export CSV.
- The scheduler's constants (slot, courts, games per team, groups, rest rules, knockout
  pairings and times) and the templates' team range.
- Team formation if rosters are larger than 2.
- Home page copy (sport line, "How it works", "At a glance", the intro animation's paddle and
  ball), the Rules page, the day plan.

Code that stays: storage, auth, accounts, import, announcements, delays and projection
(they work on any game length; projection learns the median), bracket confirmation, the backup
sheet's sync and hand-back, infra, CI, tools.

For **pickleball again**: change the year, date, venue, settings; reuse the templates if the
format is unchanged; consider the Final's court and the hard-coded values in §18.16; keep the
2026-12-07 fixes (lunch shift, opponents' names).

---

## 20. What to reuse from SampCup, file by file

| Keep as is (rename only) | Adapt | Rewrite for the sport |
|---|---|---|
| `backend/app/store.py`, `core/security.py`, `core/config.py`, `main.py`, `lambda_handler.py`, `api/deps.py`, `services/auth.py`, `services/accounts.py`, `services/players.py` (import), `services/tournament.py` (mock clock), `services/bracket.py`, `services/projection.py`, `api/crew.py`, `cli.py` | `models.py` (Match scoring, Team roster), `services/teams.py` (rosters), `services/schedule.py` (constants from data), `services/standings.py`, `services/sheet_import.py`, `api/serializers.py`, `api/judge.py`, `api/public.py`, `api/admin.py` | `tournament/ranking.py`, `services/scoring.py` (finish/forfeit/validation), `schedule_data/*.json` (regenerated) |
| `frontend/src/lib/*` (api, live, queue, auth, clock, storage, phone, format), `components/Layout.tsx`, `Status`, `Countdown`, `VenueClock`, `Ticker`, admin tabs Players/Teams/Announcements/Staff/Audit | `styles.css` tokens, `lib/brand.ts`, `pages/Home.tsx`, `Schedule.tsx`, `Standings`, `Bracket`, `TeamPage`, `PlayerHome` (rosters), admin Overview/ScheduleAdmin/Results, `CourtBoard`, `Intro.tsx` | `pages/Judge.tsx` scoring area, `components/MatchCard.tsx` score area, `pages/Live.tsx` tiles, `pages/Rules.tsx` text |
| `infra/*` (prefix and domain), `.github/workflows/ci.yml`, `docker-compose.yml`, `tools/snapshot.py`, `infra/ops.sh` | `tools/backup-sheet/Code.gs` (columns, ranking port), `tools/dummy_run.py`, `tools/mock_*.py`, `tools/late_day_sim.py` | `Tournament Resources/` scheduler, checker, simulator for the new format |

---

## 21. Launch checklist

- [ ] Intake sheet complete and confirmed by the organizers
- [ ] Format proven: checker + simulations pass for every team count in range
- [ ] Rules page word for word; guidelines pasted into settings
- [ ] Brand: logo, murti, footer artwork, colors and fonts match the flyer; icons and manifest
- [ ] Domain live over HTTPS; www redirects
- [ ] Alarms set and the email subscription **confirmed**; dashboard checked
- [ ] Admin and judge accounts made; temporary passwords changed
- [ ] Registration imported (preview checked); "No center" and "no email" players handled
- [ ] Dummy run and load test passed on the deployed stack
- [ ] At least two full rehearsals with the real staff (on staging)
- [ ] Backup sheet set up and linked; printing plan for the schedule
- [ ] Snapshot taken; runbook walked through with the admins
- [ ] The venue TV tested with `/live` in full screen
- [ ] After the event: results export, final snapshot, handbook updated, teardown decided
