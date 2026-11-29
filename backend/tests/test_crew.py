"""Volunteer guidelines (owner, 2026-11-28): only admins, judges and volunteers read them."""

from fastapi.testclient import TestClient

from app.store import Store
from tests.conftest import login
from tests.factories import make_player, player_headers

GUIDELINES = "## Calling Score\n- Serving team score → Receiving team score → Server number"


def test_volunteers_read_the_guidelines_and_nothing_else(
    client: TestClient, store: Store, admin: dict, judge: dict
) -> None:
    saved = client.patch(
        "/api/admin/tournament", headers=admin, json={"volunteer_guidelines": GUIDELINES}
    )
    assert saved.status_code == 200
    assert (
        client.get("/api/admin/summary", headers=admin).json()["tournament"]["volunteer_guidelines"]
        == GUIDELINES
    )
    # an admin gives a volunteer a login; volunteers have no court
    made = client.post(
        "/api/admin/staff",
        headers=admin,
        json={"username": "water1", "password": "1234", "role": "volunteer"},
    )
    assert made.status_code == 201 and made.json()["role"] == "volunteer"
    courted = client.post(
        "/api/admin/staff",
        headers=admin,
        json={"username": "water2", "password": "1234", "role": "volunteer", "court": 3},
    )
    assert courted.status_code == 400 and "no court" in courted.json()["detail"]
    volunteer = login(client, "water1", "1234")
    assert (
        client.get("/api/crew/guidelines", headers=volunteer).status_code == 403
    )  # own password first
    changed = client.post(
        "/api/auth/change-password",
        headers=volunteer,
        json={"current_password": "1234", "new_password": "water-mine"},
    )
    assert changed.json()["user"]["role"] == "volunteer"
    assert client.get("/api/crew/guidelines", headers=volunteer).json() == {"text": GUIDELINES}
    assert client.get("/api/crew/guidelines", headers=judge).json() == {"text": GUIDELINES}
    assert client.get("/api/crew/guidelines", headers=admin).status_code == 200
    # a volunteer can't judge or run the day; players and the public can't read the guidelines
    assert client.get("/api/judge/matches", headers=volunteer).status_code == 403
    assert client.get("/api/admin/summary", headers=volunteer).status_code == 403
    assert client.get("/api/crew/guidelines").status_code == 401
    player = player_headers(client, store, make_player(store))
    assert client.get("/api/crew/guidelines", headers=player).status_code == 403
    # nor are they in anything public
    assert "Calling Score" not in client.get("/api/public/overview").text
