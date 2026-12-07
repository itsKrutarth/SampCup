# SampCup

Web app to run SAMP Cup, a one-day pickleball tournament.

**Start every session by reading `docs/HANDBOOK.md`.** It explains the whole app as built
(architecture, every page, API, data, operations, history) and its state at the end of the
2026 tournament. **Building a new event or another sport? Read `docs/BLUEPRINT.md` next:** it
turns the new tournament's rules into the app.

- `docs/TRACKER.md` is the build diary up to 2026-11-29 (later history is in the handbook).
  Keep a tracker for new work and update the handbook when something changes.
- Requirements: `Tournament Resources/` (read `00_README_START_HERE.md` first).
  `02_TOURNAMENT_RULES.md` is the locked source of truth; change a rule there first.
  Docs `01` and `03` there describe the first plan (Postgres, Lightsail, SSE, team logins)
  and are partly outdated: the code and the handbook win.
- This repo is PUBLIC. Never commit secrets, real player or organizer names, usernames, emails,
  phone numbers or the AWS account id.
- Production deploys, writes to production data and teardowns only with the owner's explicit
  go-ahead each time (handbook §25).
- Work on a branch, one small chunk at a time. Test coverage must stay at 90% or more on
  backend and frontend (CI enforces it).
- Do the work in a clone outside OneDrive (`~/dev/SampCup`), never in the OneDrive folder.

## Commands
Backend (from `backend/`): `.venv/bin/ruff check .`, `.venv/bin/pytest`
Frontend (from `frontend/`): `npm run lint`, `npm run typecheck`, `npm run test:coverage`, `npm run build`
Everything: `docker compose up --build`
- Schedules: `~/dev/.sampcup-tools/bin/python tools/export_schedules.py` (needs OR-Tools; rerun only if the rules change).
- AWS: everything through Terraform in `infra/` (deploy.sh, destroy.sh, ops.sh); never create resources by hand. Keep costs near zero (serverless, free tier).
