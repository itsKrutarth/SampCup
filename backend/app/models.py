"""Tournament records (stored in DynamoDB through app.store)."""

import dataclasses
import datetime as dt
from typing import Any

from app.store import Record, utcnow

TEAM_STATUSES = ("active", "waitlist", "withdrawn")


@dataclasses.dataclass(kw_only=True)
class Tournament(Record):
    """The one tournament this deployment runs (id 1)."""

    KIND = "TOURNAMENT"
    id: int = 1
    name: str = "SAMP Cup 2026"
    subtitle: str = "Yuvak Mandal"
    venue_name: str = "Rt. 12 Pickle"
    venue_address: str = "184 W. Boylston St, West Boylston, MA 01583"
    age_group: str = "22-35"
    # Who to ask, as the admin types it (kept in the database, not in the public repo).
    contacts: str = ""
    # The volunteer guidelines (referees, water, admins...), as an admin pastes them; shown only
    # to logged-in staff and volunteers. Kept in the database: they name organizers, and the
    # repo and the site's files are public.
    volunteer_guidelines: str = ""
    event_date: dt.date | None = None
    timezone: str = "America/New_York"
    registration_open: bool = True
    team_cap: int = 42
    draw_seed: int | None = None
    schedule_locked: bool = False
    # A mock run's fast clock (tools/mock_tournament.py): from mock_started_at (real time) the
    # tournament's time reads mock_day_start, running mock_speed times faster. Unset otherwise.
    mock_started_at: dt.datetime | None = None
    mock_day_start: dt.datetime | None = None
    mock_speed: float = 1.0
    # The backup Google Sheet (tools/backup-sheet), linked from Admin > Overview. Admins only.
    backup_sheet_url: str = ""
    # The Round of 16 games an admin confirmed (owner, 2026-11-29), and the last confirmation:
    # until a game is confirmed the public sees only "Group A 1st"-style places and it cannot
    # start (app.services.bracket).
    bracket_confirmed: list[str] = dataclasses.field(default_factory=list)
    bracket_confirmed_at: dt.datetime | None = None
    bracket_confirmed_by: str = ""


@dataclasses.dataclass(kw_only=True)
class Player(Record):
    KIND = "PLAYER"
    id: int
    first_name: str
    last_name: str
    # Blank when the registration has none: an admin sets it in the Players tab.
    center: str = ""
    # Every column of the registration export is kept (owner, 2026-11-23). A player is first
    # name + last name + registration email: the import matches on it and players create their
    # account with it. email_key is the email's fingerprint (app.services.players.email_key):
    # what matching compares, and all that the first import of 2026-11-23 kept. Admins only.
    email: str = ""
    email_key: str = ""
    mis_id: str = ""
    baps_id: str = ""
    card_name: str = ""
    registered_at: str = ""  # the export's "Created date (UTC)"
    zone: str = ""
    region: str = ""
    gender: str = ""
    tshirt_size: str = ""
    active: bool = True
    team_id: int | None = None
    # The player's own login, set when they claim their account (or by an admin).
    username: str | None = None
    password_hash: str | None = None
    must_change_password: bool = False

    def __post_init__(self) -> None:
        # The first import of 2026-11-23 wrote "No center provided" where now it stays blank.
        if self.center == "No center provided":
            self.center = ""

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclasses.dataclass(kw_only=True)
class Volunteer(Record):
    """Someone the registration file marks Volunteer = Yes (judges, water, app admins): not a
    player. The list follows the latest file (app.services.players). Admins only."""

    KIND = "VOLUNTEER"
    id: int
    first_name: str
    last_name: str
    center: str = ""
    email: str = ""
    email_key: str = ""
    mis_id: str = ""
    baps_id: str = ""
    card_name: str = ""
    registered_at: str = ""
    zone: str = ""
    region: str = ""
    gender: str = ""
    tshirt_size: str = ""

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclasses.dataclass(kw_only=True)
class Team(Record):
    KIND = "TEAM"
    id: int
    name: str
    name_key: str
    center: str
    password_hash: str = ""  # unused: players log in with their own accounts
    status: str = "active"
    checked_in: bool = False
    team_number: int | None = None
    group: str | None = None
    lunch_start: dt.datetime | None = None
    created_at: dt.datetime = dataclasses.field(default_factory=utcnow)


@dataclasses.dataclass(kw_only=True)
class PartnerRequest(Record):
    """Player A asks player B to form a team; the team exists once B accepts."""

    KIND = "REQUEST"
    id: int
    from_player_id: int
    to_player_id: int
    team_name: str
    name_key: str
    password_hash: str = ""  # unused: players log in with their own accounts
    status: str = "pending"
    created_at: dt.datetime = dataclasses.field(default_factory=utcnow)
    resolved_at: dt.datetime | None = None


@dataclasses.dataclass(kw_only=True)
class StaffUser(Record):
    KIND = "STAFF"
    id: int
    username: str
    display_name: str
    role: str
    password_hash: str
    court: int | None = None
    active: bool = True
    # Set when an admin chooses the password: the user must pick their own at next login.
    must_change_password: bool = False


@dataclasses.dataclass(kw_only=True)
class Session(Record):
    """A login. `id` is the SHA-256 of the token; `ttl` lets DynamoDB expire it."""

    KIND = "SESSION"
    id: str
    staff_id: int | None = None
    team_id: int | None = None
    player_id: int | None = None
    expires_at: dt.datetime
    ttl: int


@dataclasses.dataclass(kw_only=True)
class Match(Record):
    """One game: a group game, a knockout game, or one game of the best-of-3 Final."""

    KIND = "MATCH"
    id: int
    code: str
    phase: str
    group: str | None = None
    round_label: str
    slot: int | None = None
    court: int
    scheduled_at: dt.datetime
    source_a: str | None = None
    source_b: str | None = None
    team_a_id: int | None = None
    team_b_id: int | None = None
    prereqs: list[str] = dataclasses.field(default_factory=list)
    winner_goes_to: str | None = None
    status: str = "scheduled"
    score_a: int | None = None
    score_b: int | None = None
    end_reason: str | None = None
    seconds: int | None = None
    winner_id: int | None = None
    started_at: dt.datetime | None = None
    ended_at: dt.datetime | None = None
    # Timeouts (owner, 2026-11-29): each team ("a", "b") gets one 30-second timeout a game,
    # and the game timer stops meanwhile. `paused_at` is the timeout under way (`timeout_by`
    # called it), `paused_seconds` the timeout time already over, `timeouts` who has used
    # theirs. Timeout time is not game time: not on the timer, not in the tiebreak.
    paused_at: dt.datetime | None = None
    paused_seconds: int = 0
    timeout_by: str | None = None
    timeouts: list[str] = dataclasses.field(default_factory=list)
    # The referee stopped the clock (an injury...): for as long as it takes, not a team's
    # timeout; the stopped time goes into `paused_seconds` when play resumes.
    stopped_at: dt.datetime | None = None
    version: int = 1


@dataclasses.dataclass(kw_only=True)
class ScoreAudit(Record):
    """Append-only record of every result change."""

    KIND = "AUDIT"
    id: int
    match_id: int
    match_code: str
    action: str
    old_values: dict[str, Any]
    new_values: dict[str, Any]
    changed_by: str
    reason: str = ""
    changed_at: dt.datetime = dataclasses.field(default_factory=utcnow)


@dataclasses.dataclass(kw_only=True)
class Announcement(Record):
    KIND = "ANNOUNCEMENT"
    id: int
    title: str
    body: str = ""
    active: bool = True
    created_by: str
    created_at: dt.datetime = dataclasses.field(default_factory=utcnow)


@dataclasses.dataclass(kw_only=True)
class Delay(Record):
    KIND = "DELAY"
    id: int
    minutes: int
    applied_from: dt.datetime
    matches_moved: int
    created_by: str
    created_at: dt.datetime = dataclasses.field(default_factory=utcnow)
