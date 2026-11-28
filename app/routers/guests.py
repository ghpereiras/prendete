from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app import guests
from app.auth import create_access_token, get_current_user
from app.config import settings
from app.database import get_db
from app.models.user import User
from app.schemas.auth import GuestSampleInvite, GuestSessionRequest, Token

router = APIRouter(prefix="/guest", tags=["guest"])


def _client_ip(request: Request) -> str:
    # Behind Render's proxy the peer is the proxy, so read X-Forwarded-For. The header can be spoofed to dodge the
    # per-IP limit, which is acceptable here: the daily limit across the app (counted in the database) is the
    # real backstop, and taking the first entry never lumps every visitor into one bucket.
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    return first or (request.client.host if request.client else "unknown")


@router.post("", response_model=Token, status_code=201)
def start_guest_session(body: GuestSessionRequest, request: Request, db: Session = Depends(get_db)):
    if not guests.allow_ip(_client_ip(request)):
        raise HTTPException(status_code=429, detail="guest_rate_limited")
    now = guests.now_utc()
    guests.purge_expired(db, now)
    try:
        guest = guests.create_guest(db, body.language, now)
    except guests.GuestLimitReached as exc:
        raise HTTPException(status_code=429, detail="guest_limit_reached") from exc
    return Token(access_token=create_access_token(guest.email, expires_minutes=settings.guest_ttl_hours * 60))


@router.get("/sample-invite", response_model=GuestSampleInvite)
def get_sample_invite(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if not current_user.is_guest or current_user.guest_of_id is not None:
        raise HTTPException(status_code=403, detail="Only demo accounts have a sample invitation")
    return GuestSampleInvite(event_invite_token=guests.sample_invite_token(db, current_user))
