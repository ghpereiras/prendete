"""Demo ("guest") accounts: a visitor can try the whole app without registering.

One click creates a throwaway account that already has sample data: an event it owns, a date poll it owns, and an
event owned by someone else that it can join through its invite link. The sample "friends" are real rows too (so
attendee lists, votes and comments look like the real thing) but they cannot log in: no password and a made-up
address on a reserved domain.

Guarantees, because the site is public and the data is not real:

* Demo and real data never mix. A demo event or poll can only be used by demo accounts, and demo accounts can only
  use demo events (``app.auth.ensure_demo_isolation``). Its invite link is a dummy.
* It cleans itself. Every guest and its friends are deleted after ``guest_ttl_hours``; the friends point at their
  guest (``guest_of_id``) with ON DELETE CASCADE, so deleting the guest is enough. There is no scheduler: the
  expired ones are removed whenever a new guest starts.
* It is rate limited: per IP per hour (in memory) and across the app per day (counted in the database). The
  AI limits stay the same as for regular users and still apply per account and globally.
"""

import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.attendee import Attendee
from app.models.event import Event
from app.models.event_poll import EventPoll, EventPollDateOption, EventPollVote
from app.models.user import User

# example.com is reserved (RFC 2606): it validates as an address but can never have a real mailbox.
GUEST_EMAIL_DOMAIN = "guest.example.com"
# What the frontend shows instead of a real invite link for something a guest owns.
DEMO_INVITE_TOKEN = "demo"
DEMO_TZ = ZoneInfo("America/Argentina/Buenos_Aires")



def _embedded_map(place: str) -> str:
    """The URL of an embedded map of a place. The map is shown in an iframe (see the frontend's
    ``isEmbeddableMapsLink``), and this form needs no API key, which the backend does not have: the real
    app's links are built in the browser with the Maps key."""
    return f"https://www.google.com/maps?q={quote_plus(place)}&output=embed"


FRIENDS = [("Lucía", "Fernández"), ("Mateo", "Gómez"), ("Camila", "Ruiz"), ("Joaquín", "Pérez")]
LUCIA, MATEO, CAMILA, JOAQUIN = range(4)


@dataclass(frozen=True)
class DemoText:
    guest_first_name: str
    own_event: dict
    own_event_comments: dict[int, str | None]
    other_event: dict
    other_event_comments: dict[int, str | None]
    poll: dict
    poll_votes: dict[int, list[int]]  # option index -> friends who voted for it


TEXTS = {
    "es": DemoText(
        guest_first_name="Invitado",
        own_event=dict(
            title="Asado en el parque",
            description="Cada uno trae algo para la parrilla. Confirmen si vienen y avisen qué llevan.",
            location="Parque Centenario",
            location_details="Cerca de la fuente",
            maps_link=_embedded_map("Parque Centenario, Buenos Aires"),
            duration_minutes=240,
            max_attendees=10,
        ),
        own_event_comments={LUCIA: "¡Llevo el postre!", CAMILA: "Yo llevo las bebidas", JOAQUIN: None},
        other_event=dict(
            title="Noche de juegos de mesa",
            description="Traigan sus juegos favoritos. Hay lugar para ocho personas.",
            location="Café Tortoni",
            location_details="Salón del fondo",
            maps_link=_embedded_map("Café Tortoni, Buenos Aires"),
            duration_minutes=180,
            max_attendees=8,
        ),
        other_event_comments={LUCIA: "Llevo el Dixit", CAMILA: None},
        poll=dict(
            title="Juntada de cumpleaños: ¿qué día?",
            description="Estamos viendo qué día nos queda mejor para festejar el cumple. Marquen todas las fechas que les sirvan.",
            location="Plaza Serrano, Palermo",
            location_details=None,
            maps_link=_embedded_map("Plaza Serrano, Palermo, Buenos Aires"),
            duration_minutes=180,
        ),
        poll_votes={0: [LUCIA, MATEO], 1: [LUCIA, CAMILA, JOAQUIN], 2: [MATEO]},
    ),
    "en": DemoText(
        guest_first_name="Guest",
        own_event=dict(
            title="Barbecue in the park",
            description="Everyone brings something for the grill. Confirm you are coming and say what you will bring.",
            location="Parque Centenario",
            location_details="Near the fountain",
            maps_link=_embedded_map("Parque Centenario, Buenos Aires"),
            duration_minutes=240,
            max_attendees=10,
        ),
        own_event_comments={LUCIA: "I'll bring dessert!", CAMILA: "I'll bring the drinks", JOAQUIN: None},
        other_event=dict(
            title="Board game night",
            description="Bring your favorite games. There is room for eight people.",
            location="Café Tortoni",
            location_details="Back room",
            maps_link=_embedded_map("Café Tortoni, Buenos Aires"),
            duration_minutes=180,
            max_attendees=8,
        ),
        other_event_comments={LUCIA: "I'm bringing Dixit", CAMILA: None},
        poll=dict(
            title="Birthday get-together: which day?",
            description="We are deciding which day works best to celebrate the birthday. Mark every date that works for you.",
            location="Plaza Serrano, Palermo",
            location_details=None,
            maps_link=_embedded_map("Plaza Serrano, Palermo, Buenos Aires"),
            duration_minutes=180,
        ),
        poll_votes={0: [LUCIA, MATEO], 1: [LUCIA, CAMILA, JOAQUIN], 2: [MATEO]},
    ),
}


class GuestLimitReached(Exception):
    pass


# ---------- rate limits ----------

_started_by_ip: dict[str, deque[float]] = defaultdict(deque)


def allow_ip(ip: str, *, now: float | None = None) -> bool:
    """Records an attempt for this IP and says whether it is within the hourly limit."""
    now = time.monotonic() if now is None else now
    attempts = _started_by_ip[ip]
    while attempts and now - attempts[0] > 3600:
        attempts.popleft()
    if len(attempts) >= settings.guest_max_per_ip_per_hour:
        return False
    attempts.append(now)
    return True


def reset_ip_limits() -> None:
    _started_by_ip.clear()


def _guest_accounts():
    """Only the visitors' own accounts, not the made-up friends created with them."""
    return (User.is_guest.is_(True), User.guest_of_id.is_(None))


def started_in_last_day(db: Session, now: datetime) -> int:
    stmt = select(func.count()).select_from(User).where(*_guest_accounts(), User.created_at > now - timedelta(days=1))
    return db.scalar(stmt) or 0


def purge_expired(db: Session, now: datetime) -> int:
    """Deletes the guests older than the lifetime; the database cascades to their friends and everything they own."""
    cutoff = now - timedelta(hours=settings.guest_ttl_hours)
    result = db.execute(delete(User).where(*_guest_accounts(), User.created_at < cutoff))
    db.commit()
    return result.rowcount


# ---------- creation ----------


def _next_weekday_at(now_local: datetime, weekday: int, hour: int, *, min_days: int) -> datetime:
    """The first day at least ``min_days`` ahead that falls on ``weekday``, at ``hour`` local time."""
    day = (now_local + timedelta(days=min_days)).date()
    day += timedelta(days=(weekday - day.weekday()) % 7)
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=DEMO_TZ)


def create_guest(db: Session, language: str | None, now: datetime) -> User:
    if started_in_last_day(db, now) >= settings.guest_daily_limit_global:
        raise GuestLimitReached
    text = TEXTS["en" if language == "en" else "es"]
    code = secrets.token_hex(6)
    now_local = now.astimezone(DEMO_TZ)

    guest = User(
        email=f"guest-{code}@{GUEST_EMAIL_DOMAIN}",
        first_name=text.guest_first_name,
        last_name=str(1000 + secrets.randbelow(9000)),
        hashed_password=None,
        language="en" if language == "en" else "es",
        email_verified_at=now,
        is_guest=True,
    )
    db.add(guest)
    db.flush()

    friends = [
        User(
            email=f"friend{index}-{code}@{GUEST_EMAIL_DOMAIN}",
            first_name=first_name,
            last_name=last_name,
            hashed_password=None,
            language=guest.language,
            email_verified_at=now,
            is_guest=True,
            guest_of_id=guest.id,
        )
        for index, (first_name, last_name) in enumerate(FRIENDS)
    ]
    db.add_all(friends)
    db.flush()

    own_event = Event(
        **text.own_event, starts_at=_next_weekday_at(now_local, 5, 21, min_days=3), owner_id=guest.id
    )
    other_event = Event(
        **text.other_event, starts_at=_next_weekday_at(now_local, 4, 21, min_days=2), owner_id=friends[MATEO].id
    )
    db.add_all([own_event, other_event])
    db.flush()
    for event, comments in ((own_event, text.own_event_comments), (other_event, text.other_event_comments)):
        for friend_index, comment in comments.items():
            db.add(Attendee(event_id=event.id, user_id=friends[friend_index].id, comment=comment))

    # Friday night, Saturday night and Sunday afternoon of the same weekend, a week or more away. Chained from
    # the Friday so they stay in order whatever day it is today.
    friday = _next_weekday_at(now_local, 4, 21, min_days=7)
    poll = EventPoll(
        **text.poll,
        owner_id=guest.id,
        date_options=[
            EventPollDateOption(starts_at=friday),
            EventPollDateOption(starts_at=friday + timedelta(days=1)),
            EventPollDateOption(starts_at=(friday + timedelta(days=2)).replace(hour=14)),
        ],
    )
    db.add(poll)
    db.flush()
    for option_index, voters in text.poll_votes.items():
        option = poll.date_options[option_index]
        for friend_index in voters:
            db.add(EventPollVote(date_option_id=option.id, user_id=friends[friend_index].id))

    db.commit()
    db.refresh(guest)
    return guest


def sample_invite_token(db: Session, guest: User) -> str | None:
    """The invite token of the sample event owned by one of this guest's friends."""
    friends = select(User.id).where(User.guest_of_id == guest.id)
    return db.scalar(select(Event.invite_token).where(Event.owner_id.in_(friends)).order_by(Event.id))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
