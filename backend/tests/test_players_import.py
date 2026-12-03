import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.models import PartnerRequest, Player, Volunteer
from app.services.errors import ServiceError
from app.services.players import email_key, import_players, parse_players
from app.store import Store
from tests.factories import HEADER, find, make_team, row, xlsx

# The registration system's newer export (2026-11-23): no MISID values, a BAPS ID and email.
NEW_HEADER = ["Created date (UTC)", "Card Name", "Customer Email", "BAPSId (metadata)"]
NEW_HEADER += ["LastName", "FirstName", "MISID", "Center"]


def new_row(
    first: str, last: str, center: str, baps: str = "", email: str = "", card: str = ""
) -> list:
    email = email or f"{first}.{last}@example.com".lower()
    return ["11/21/26 19:42", card, email, baps, last, first, None, center]


def upload(client: TestClient, headers: dict[str, str], content: bytes, name: str = "export.xlsx"):
    return client.post(
        "/api/admin/players/import", headers=headers, files={"file": (name, content)}
    )


def test_import_adds_players_from_the_registration_export(client: TestClient, admin: dict) -> None:
    content = xlsx(
        [row(123456, "Aarav"), row(234567.0, "Dev"), [None] * 9, row(345678, "Jay", center="South")]
    )
    report = upload(client, admin, content).json()
    assert report["added"] == 3 and report["skipped"] == []
    players = client.get("/api/admin/players", headers=admin).json()
    assert {p["mis_id"] for p in players} == {"123456", "234567", "345678"}
    assert players[0]["tshirt_size"] == "Large"


def test_reimport_matches_players_and_removes_missing_ones(store: Store) -> None:
    """Owner, 2026-11-29: a player no longer in the file is removed from the app (with their
    login and invitations); one an admin switched off by hand stays."""
    import_players(store, xlsx([row(1, "Aarav"), row(2, "Dev"), row(3, "Jay"), row(4, "Ved")]))
    team = make_team(store)
    jay = find(store, Player, mis_id="3")
    jay.username = "5085550003"
    store.transact(
        [store.tx_put(jay), store.tx_lock("PLAYERNAME", jay.username, f"player:{jay.id}")]
    )
    aarav = find(store, Player, mis_id="1")
    invite = PartnerRequest(
        id=store.next_id(PartnerRequest),
        from_player_id=jay.id,
        to_player_id=aarav.id,
        team_name="Gone Soon",
        name_key="gone soon",
    )
    store.transact(
        [store.tx_put(invite), store.tx_lock("TEAMNAME", "gone soon", f"request:{invite.id}")]
    )
    ved = find(store, Player, mis_id="4")
    ved.active = False  # switched off by hand
    store.save(ved)
    file = xlsx([row(1, "Aarav"), row(2, "Devan"), row(5, "Om")])
    preview = import_players(store, file, preview=True)
    assert preview["removed"] == 3 and find(store, Player, mis_id="3")  # a preview removes nobody
    report = import_players(store, file)
    assert {k: report[k] for k in ("added", "updated", "unchanged", "removed")} == {
        "added": 1,  # Om
        "updated": 1,  # Dev -> Devan: the same MISID, a corrected name
        "unchanged": 1,  # Aarav
        "removed": 3,  # Jay, and the two players of the test team
    }
    assert not [p for p in store.all(Player) if p.mis_id == "3"]  # gone, not switched off
    assert store.lock_owner("PLAYERNAME", "5085550003") is None  # the username is free again
    assert store.all(PartnerRequest) == [] and store.lock_owner("TEAMNAME", "gone soon") is None
    assert find(store, Player, mis_id="4").active is False  # switched off by hand: stays
    assert report["added_names"] == ["Om Tester (North)"]
    # the old export has no emails: these players can't create their own accounts
    assert report["no_email"] == ["Aarav Tester", "Devan Tester", "Om Tester"]
    assert report["teams_with_removed_players"] == [team.name] and report["skipped"] == []
    assert find(store, Player, mis_id="2").first_name == "Devan"
    report = import_players(store, xlsx([row(1, "Aarav"), row(2, "Devan"), row(3, "Jay")]))
    assert report["added"] == 1 and find(store, Player, mis_id="3").active  # Jay is back, anew


def test_rows_with_problems_are_skipped_and_reported() -> None:
    content = xlsx(
        [row(1, "Aarav"), row(1, "Aarav"), row(None, "NoId"), row(2, ""), row(1, "Again")]
    )
    players, skipped, volunteers = parse_players(content)
    assert volunteers is None  # no Volunteer column
    assert [(p["first_name"], p["mis_id"]) for p in players] == [
        ("Aarav", "1"),
        ("NoId", ""),  # a MISID is optional now
        ("Again", "1"),  # a different name: kept (the MISID is then not used to match)
    ]
    assert skipped == [
        {"row": 3, "reason": "same person as row 2"},
        {"row": 5, "reason": "missing first_name"},
    ]


def test_the_newer_export_without_misids(store: Store) -> None:
    """The 2026-11-23 export: players known from the old export are recognised by name and
    center (or by name when their center changed), get their BAPS ID, and nobody is lost."""
    import_players(
        store,
        xlsx([row(11, "Aalay", "Shah", "Westborough"), row(12, "Neel", "Chauhan", "Toronto")]),
    )
    family = "family@example.com"
    rows = [
        new_row("Aalay", "Shah", "Westborough", "AL3838001"),
        new_row("Neel", "Chauhan", "Boston", "NC6219630"),  # moved center
        new_row("Jay", "Patel", "Boston", "JP0567001"),
        new_row("Jay", "Patel", "Boston", "JP1006001"),  # another Jay Patel at Boston
        new_row("Kush", "Patel", "", "KP1006002"),  # no center
        new_row("Ved", "Shah", "Hartford", "", family),
        new_row("Rudra", "Shah", "Hartford", "", family),  # a sibling: the same family email
        new_row("Ved", "Shah", "Hartford", "", family),  # Ved registered twice
    ]
    preview = import_players(store, xlsx(rows, NEW_HEADER), preview=True)
    assert preview["preview"] and preview["added"] == 5 and preview["updated"] == 2
    assert store.all(Player).__len__() == 2  # a preview saves nothing
    report = import_players(store, xlsx(rows, NEW_HEADER))
    assert (report["added"], report["updated"], report["removed"]) == (5, 2, 0)
    assert report["skipped"] == [{"row": 9, "reason": "same person as row 7"}]
    assert report["center_changes"] == ["Neel Chauhan: Toronto -> Boston"]
    assert report["no_center"] == ["Kush Patel"] and report["no_email"] == []
    players = {(p.first_name, p.baps_id): p for p in store.all(Player)}
    aalay = players[("Aalay", "AL3838001")]
    assert aalay.mis_id == "11" and aalay.center == "Westborough"  # empty cells erase nothing
    assert players[("Kush", "KP1006002")].center == ""  # blank until an admin sets it
    assert players[("Ved", "")].email_key == email_key(family) == players[("Rudra", "")].email_key
    assert players[("Ved", "")].email == family  # every column is kept
    assert aalay.registered_at == "11/21/26 19:42" and aalay.email == "aalay.shah@example.com"
    # two Jay Patels at Boston, neither with a login or team: paired in order on the next
    # import of a file that still has no IDs for them (nothing to mix up)
    assert sum(p.first_name == "Jay" for p in store.all(Player)) == 2
    # the same file again: everyone recognised, nothing changes
    again = import_players(store, xlsx(rows, NEW_HEADER))
    assert (again["added"], again["updated"], again["unchanged"]) == (0, 0, 7)


def test_every_column_is_kept_and_name_plus_email_is_the_key(store: Store) -> None:
    when = dt.datetime(2026, 11, 21, 19, 42)
    prem = [when, "Prem Patel", "Prem@Example.com", "", "Patel", "Prem", None, "Westborough"]
    first = [
        prem,
        new_row("Chintan", "Patel", "New Haven", "CP1"),
        # another Chintan Patel (a different email), with no center
        new_row("Chintan", "Patel", "", email="chintan2@example.com", card="CHINTAN PATEL"),
    ]
    report = import_players(store, xlsx(first, NEW_HEADER))
    assert (
        report["added"] == 3
        and report["skipped"] == []
        and report["no_center"] == ["Chintan Patel"]
    )
    made = find(store, Player, first_name="Prem")
    assert (made.email, made.card_name, made.registered_at, made.baps_id) == (
        "Prem@Example.com",
        "Prem Patel",
        "2026-11-21 19:42",
        "",
    )
    # the next export: Prem moved center, the second Chintan has one now; both are found by
    # name + email (capitals and spaces in the email don't count)
    later = [
        [when, "Prem Patel", " prem@example.COM", "", "Patel", "Prem", None, "Boston"],
        new_row("Chintan", "Patel", "New Haven", "CP1"),
        new_row(
            "Chintan", "Patel", "New Haven", email="chintan2@example.com", card="CHINTAN PATEL"
        ),
    ]
    report = import_players(store, xlsx(later, NEW_HEADER))
    assert (report["added"], report["updated"], report["removed"]) == (0, 2, 0)
    assert sorted(report["center_changes"]) == [
        "Chintan Patel: no center -> New Haven",
        "Prem Patel: Westborough -> Boston",
    ]
    # the same name with a new email is someone else: added, and the old record is switched off
    other = [*later[:2], new_row("Chintan", "Patel", "New Haven", email="new@example.com")]
    report = import_players(store, xlsx(other, NEW_HEADER), preview=True)
    assert (report["added"], report["removed"]) == (1, 1)


def test_rows_marked_volunteer_go_to_the_volunteers_list(
    client: TestClient, store: Store, admin: dict, judge: dict
) -> None:
    header = [*NEW_HEADER, "Volunteer"]
    rows = [
        [*new_row("Aarav", "Patel", "Boston"), ""],
        [*new_row("Dev", "Shah", "Boston"), "No"],
        [*new_row("Om", "Amin", "Hartford"), "Yes"],
        [*new_row("Jay", "Joshi", "", card="Jay Joshi"), " yes "],
        [*new_row("Jay", "Joshi", ""), "Yes"],  # the same volunteer twice
    ]
    response = upload(client, admin, xlsx(rows, header))
    assert response.status_code == 200
    report = response.json()
    assert (report["added"], report["volunteers"]) == (2, 2)
    assert (
        report["volunteers_added"] == ["Jay Joshi", "Om Amin"]
        and report["volunteers_removed"] == []
    )
    assert report["skipped"] == [{"row": 6, "reason": "same person as row 5"}]
    assert {p.first_name for p in store.all(Player)} == {
        "Aarav",
        "Dev",
    }  # volunteers aren't players
    listed = client.get("/api/admin/volunteers", headers=admin).json()
    assert [(v["first_name"], v["center"], v["email"]) for v in listed] == [
        ("Jay", "", "jay.joshi@example.com"),
        ("Om", "Hartford", "om.amin@example.com"),
    ]
    assert client.get("/api/admin/volunteers", headers=judge).status_code == 403
    om = find(store, Volunteer, first_name="Om")
    # the next file: Om has a center change, Jay is gone, Dev now volunteers instead of playing
    later = [
        rows[0],
        [*new_row("Dev", "Shah", "Boston"), "Yes"],
        [*new_row("Om", "Amin", "Boston"), "Yes"],
    ]
    check = import_players(store, xlsx(later, header), preview=True)
    assert len(store.all(Volunteer)) == 2  # a preview saves nothing
    report = import_players(store, xlsx(later, header))
    assert report == check | {"preview": False}
    assert report["removed_names"] == ["Dev Shah (Boston)"]
    assert (report["volunteers_added"], report["volunteers_removed"]) == (
        ["Dev Shah"],
        ["Jay Joshi"],
    )
    assert store.get(Volunteer, om.id).center == "Boston"  # the same volunteer, updated
    assert sorted(v.first_name for v in store.all(Volunteer)) == ["Dev", "Om"]
    # an older file without the Volunteer column leaves the list alone
    report = import_players(store, xlsx([new_row("Aarav", "Patel", "Boston")], NEW_HEADER))
    assert report["volunteers"] is None and len(store.all(Volunteer)) == 2


def test_an_import_that_would_switch_off_most_players_is_refused(store: Store) -> None:
    import_players(store, xlsx([row(i, f"Player{i}") for i in range(1, 9)]))
    wrong = xlsx([new_row("Someone", "Else", "Boston")], NEW_HEADER)
    with pytest.raises(ServiceError, match="would remove 8 of the 8 active players"):
        import_players(store, wrong)
    assert all(p.active for p in store.all(Player)) and len(store.all(Player)) == 8
    with pytest.raises(ServiceError, match="No usable rows"):
        import_players(store, xlsx([new_row("", "", "Boston")], NEW_HEADER))
    # after an accident like 2026-11-23 (everyone switched off), the right file brings them back
    for player in (everyone := store.all(Player)):
        player.active = False
    store.save_many(everyone)
    report = import_players(store, xlsx([row(i, f"Player{i}") for i in range(1, 9)]))
    assert report["updated"] == 8 and all(p.active for p in store.all(Player))


def test_admins_set_a_players_center(
    client: TestClient, store: Store, admin: dict, judge: dict
) -> None:
    import_players(store, xlsx([new_row("Kush", "Patel", "")], NEW_HEADER))
    kush = store.all(Player)[0]
    assert kush.center == ""
    url = f"/api/admin/players/{kush.id}"
    saved = client.patch(url, headers=admin, json={"center": "  Boston "})
    assert saved.status_code == 200 and saved.json()["center"] == "Boston"
    assert client.patch(url, headers=admin, json={"center": ""}).status_code == 422
    assert client.patch(url, headers=admin, json={"center": "   "}).status_code == 400
    assert (
        client.patch("/api/admin/players/999", headers=admin, json={"center": "X"}).status_code
        == 404
    )
    assert client.patch(url, headers=judge, json={"center": "X"}).status_code == 403
    listed = client.get("/api/admin/players", headers=admin).json()
    assert listed[0]["baps_id"] == "" and listed[0]["center"] == "Boston"
    assert listed[0]["has_email"] is True
    # the next export still has no center for him: the admin's center stays
    again = import_players(store, xlsx([new_row("Kush", "Patel", "")], NEW_HEADER))
    assert again["unchanged"] == 1 and store.get(Player, kush.id).center == "Boston"
    # players saved by the first import of 2026-11-23 read "No center provided": now blank
    store.save(Player(id=50, first_name="Old", last_name="Label", center="No center provided"))
    assert store.get(Player, 50).center == ""


def test_same_names_in_one_center_are_flagged_not_merged(store: Store) -> None:
    report = import_players(store, xlsx([row(1, "Aarav", "Patel"), row(2, "aarav", "PATEL")]))
    assert report["added"] == 2
    assert report["possible_duplicates"] == ["Aarav Patel (North)"]


def test_the_december_export_with_notes_in_its_headers(store: Store) -> None:
    # 2026-12-03: "FirstName (metadata)", an Amount column, emails and centers as before
    header = ["Amount", "Customer Email", "LastName (metadata)", "FirstName (metadata)"]
    header += ["MISID", "Center", "Volunteer"]
    rows = [
        [50, "aarav.patel@example.com", "Patel", "Aarav", None, "Boston", None],
        [15, "om.amin@example.com", "Amin", "Om", None, "Hartford", "Yes"],
    ]
    report = import_players(store, xlsx(rows, header))
    assert (report["added"], report["volunteers"]) == (1, 1)
    player = find(store, Player, first_name="Aarav")
    assert (player.center, player.email) == ("Boston", "aarav.patel@example.com")


def test_csv_exports_work_too(store: Store) -> None:
    content = ("﻿" + ",".join(HEADER) + "\n" + "NE,Cup,North,Z,Aarav,Tester,Male,77,M\n").encode()
    assert import_players(store, content)["added"] == 1


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"\xff\xfe\x00bad", "Upload the .xlsx or .csv"),
        (b"PK\x03\x04 not really a workbook", "Could not read"),
        (b"Name,Email\nA,b\n", "Missing columns: first_name, last_name"),
        (b"x" * (5 * 1024 * 1024 + 1), "larger than 5 MB"),
    ],
)
def test_bad_files_are_refused(content: bytes, message: str) -> None:
    with pytest.raises(ServiceError, match=message):
        parse_players(content)


def test_import_endpoint_reports_errors_and_needs_an_admin(
    client: TestClient, admin: dict, judge: dict
) -> None:
    response = upload(client, admin, b"Name\nA\n", "x.csv")
    assert response.status_code == 400 and "Missing columns" in response.json()["detail"]
    assert upload(client, judge, b"").status_code == 403
    assert client.get("/api/admin/players").status_code == 401


def test_namesakes_at_one_center_are_paired_only_when_nothing_can_be_mixed_up(
    store: Store,
) -> None:
    import_players(
        store, xlsx([row(1, "Jay", "Patel", "Boston"), row(2, "Jay", "Patel", "Boston")])
    )
    rows = [new_row("Jay", "Patel", "Boston", "JP1"), new_row("Jay", "Patel", "Boston", "JP2")]
    report = import_players(store, xlsx(rows, NEW_HEADER))
    assert (report["added"], report["updated"], report["removed"]) == (0, 2, 0)
    assert sorted(p.baps_id for p in store.all(Player)) == ["JP1", "JP2"]
    # once one of them has a login, a file that cannot tell them apart changes neither
    for player in (both := store.all(Player)):
        player.baps_id = ""
    both[0].username = "jay1"
    store.save_many(both)
    report = import_players(store, xlsx(rows, NEW_HEADER), preview=True)
    assert report["added"] == 2 and report["removed"] == 2
