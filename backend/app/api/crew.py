"""Pages for everyone with a staff login: admins, judges and volunteers."""

from fastapi import APIRouter

from app.api.deps import Crew, Db
from app.services.tournament import get_tournament

router = APIRouter(prefix="/crew", tags=["crew"])


@router.get("/guidelines")
def guidelines(_: Crew, store: Db) -> dict[str, str]:
    """The volunteer guidelines an admin pasted in (Admin > Overview). Staff only."""
    return {"text": get_tournament(store).volunteer_guidelines}
