"""One real verb decorator, one level below a repo root that declares nothing."""
from fastapi import APIRouter

router = APIRouter()


@router.get("/widgets")
def list_widgets():
    return []
