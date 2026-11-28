from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.models.event import Event
from app.models.event_poll import EventPoll
from app.models.user import User
from tests.conftest import auth_headers, register_and_login
from tests.test_event_polls import create_poll
from tests.test_events import create_event


def start_guest(client, language="es", **headers):
    response = client.post("/guest", json={"language": language}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def me(client, token):
    return client.get("/users/me", headers=auth_headers(token)).json()


def events_of(client, token):
    return client.get("/events", headers=auth_headers(token)).json()


def polls_of(client, token):
    return client.get("/event-polls", headers=auth_headers(token)).json()


def sample_invite(client, token):
    return client.get("/guest/sample-invite", headers=auth_headers(token)).json()["event_invite_token"]


# ---------- the demo account ----------


def test_a_guest_is_verified_has_no_password_and_is_flagged(client):
    token = start_guest(client)
    user = me(client, token)
    assert user["is_guest"] is True
    assert user["has_password"] is False
    assert user["email_verified_at"] is not None
    assert user["email"].endswith("@guest.example.com")
    assert user["full_name"].startswith("Invitado ")


def test_regular_users_are_not_flagged(client):
    token = register_and_login(client, "real@example.com")
    assert me(client, token)["is_guest"] is False


def test_guest_data_follows_the_requested_language(client):
    spanish = start_guest(client, "es")
    english = start_guest(client, "en")
    assert events_of(client, spanish)[0]["title"] == "Asado en el parque"
    assert events_of(client, english)[0]["title"] == "Barbecue in the park"
    assert me(client, english)["language"] == "en" and me(client, english)["full_name"].startswith("Guest ")
    assert polls_of(client, english)[0]["title"] == "Birthday get-together: which day?"


def test_a_guest_starts_with_an_event_and_a_poll_it_owns(client):
    token = start_guest(client)
    events = events_of(client, token)
    assert len(events) == 1
    event = events[0]
    assert event["owner_id"] == me(client, token)["id"]
    assert datetime.fromisoformat(event["starts_at"]) > datetime.now(timezone.utc)

    detail = client.get(f"/events/{event['id']}/attendees", headers=auth_headers(token)).json()
    names = {a["full_name"] for a in detail}
    assert {"Lucía Fernández", "Camila Ruiz", "Joaquín Pérez"} <= names
    assert any(a["comment"] == "¡Llevo el postre!" for a in detail)

    polls = polls_of(client, token)
    assert len(polls) == 1
    options = polls[0]["date_options"]
    assert [len(o["voters"]) for o in options] == [2, 3, 1]
    assert not any(o["voted_by_me"] for o in options)
    assert all(datetime.fromisoformat(o["starts_at"]) > datetime.now(timezone.utc) for o in options)


def test_the_sample_event_of_someone_else_is_reached_only_through_its_invite_and_can_be_joined(client):
    token = start_guest(client)
    invite = sample_invite(client, token)
    assert invite and invite != "demo"
    assert len(events_of(client, token)) == 1  # not there until joined

    preview = client.get(f"/events/invite/{invite}").json()
    assert preview["is_demo"] is True and preview["title"] == "Noche de juegos de mesa"

    joined = client.post(f"/events/invite/{invite}/join", json={}, headers=auth_headers(token))
    assert joined.status_code == 201
    assert len(events_of(client, token)) == 2


def test_each_guest_gets_its_own_friends_and_sample_invite(client):
    first = sample_invite(client, start_guest(client))
    second = sample_invite(client, start_guest(client))
    assert first != second


def test_only_guests_have_a_sample_invitation(client):
    real = register_and_login(client, "real@example.com")
    assert client.get("/guest/sample-invite", headers=auth_headers(real)).status_code == 403
    assert client.get("/guest/sample-invite").status_code == 401


def test_the_made_up_friends_cannot_log_in(client, db_session):
    start_guest(client)
    friend = db_session.query(User).filter(User.guest_of_id.is_not(None)).first()
    response = client.post("/auth/login", data={"username": friend.email, "password": "secret123"})
    assert response.status_code == 401


def test_a_guest_cannot_set_a_password(client):
    token = start_guest(client)
    response = client.patch(
        "/users/me/password",
        json={"current_password": "x", "new_password": "newsecret123"},
        headers=auth_headers(token),
    )
    assert response.status_code == 403


# ---------- demo and real data never mix ----------


def test_a_guests_invite_links_are_dummies_and_the_real_token_never_leaves(client, db_session):
    token = start_guest(client)
    event = events_of(client, token)[0]
    poll = polls_of(client, token)[0]

    link = client.get(f"/events/{event['id']}/invite-link", headers=auth_headers(token)).json()
    assert link == {"invite_token": "demo", "is_demo": True}
    regenerated = client.post(f"/events/{event['id']}/invite-link/regenerate", headers=auth_headers(token)).json()
    assert regenerated == {"invite_token": "demo", "is_demo": True}
    poll_link = client.get(f"/event-polls/{poll['id']}/invite-link", headers=auth_headers(token)).json()
    assert poll_link == {"invite_token": "demo", "is_demo": True}
    assert client.post(f"/event-polls/{poll['id']}/invite-link/regenerate", headers=auth_headers(token)).json() == poll_link

    real_token = db_session.get(Event, event["id"]).invite_token
    assert real_token != "demo"
    assert client.get(f"/events/invite/demo").status_code == 404


def test_a_regular_users_invite_link_is_real(client):
    token = register_and_login(client, "owner@example.com")
    event_id = create_event(client, token).json()["id"]
    link = client.get(f"/events/{event_id}/invite-link", headers=auth_headers(token)).json()
    assert link["is_demo"] is False and link["invite_token"] != "demo"


def test_a_regular_user_cannot_join_a_demo_event(client):
    invite = sample_invite(client, start_guest(client))
    real = register_and_login(client, "real@example.com")
    response = client.post(f"/events/invite/{invite}/join", json={}, headers=auth_headers(real))
    assert response.status_code == 403 and response.json()["detail"] == "demo_event"
    assert events_of(client, real) == []


def test_a_regular_user_cannot_vote_in_a_demo_poll(client, db_session):
    guest = start_guest(client)
    poll_id = polls_of(client, guest)[0]["id"]
    token = db_session.get(EventPoll, poll_id).invite_token
    real = register_and_login(client, "real@example.com")

    preview = client.get(f"/event-polls/invite/{token}").json()
    assert preview["is_demo"] is True
    response = client.post(
        f"/event-polls/invite/{token}/vote",
        json={"option_ids": [preview["date_options"][0]["id"]]},
        headers=auth_headers(real),
    )
    assert response.status_code == 403 and response.json()["detail"] == "demo_event"
    assert polls_of(client, real) == []


def test_a_guest_cannot_join_or_vote_in_real_events_and_polls(client):
    owner = register_and_login(client, "owner@example.com")
    event_id = create_event(client, owner).json()["id"]
    event_token = client.get(f"/events/{event_id}/invite-link", headers=auth_headers(owner)).json()["invite_token"]
    poll_id = create_poll(client, owner).json()["id"]
    poll_token = client.get(f"/event-polls/{poll_id}/invite-link", headers=auth_headers(owner)).json()["invite_token"]
    option_id = client.get(f"/event-polls/invite/{poll_token}").json()["date_options"][0]["id"]
    guest = start_guest(client)

    joined = client.post(f"/events/invite/{event_token}/join", json={}, headers=auth_headers(guest))
    assert joined.status_code == 403 and joined.json()["detail"] == "real_event"
    voted = client.post(
        f"/event-polls/invite/{poll_token}/vote", json={"option_ids": [option_id]}, headers=auth_headers(guest)
    )
    assert voted.status_code == 403 and voted.json()["detail"] == "real_event"
    assert client.get(f"/events/invite/{event_token}").json()["is_demo"] is False


def test_a_poll_created_by_a_guest_is_demo_too(client):
    guest = start_guest(client)
    created = create_poll(client, guest).json()
    link = client.get(f"/event-polls/{created['id']}/invite-link", headers=auth_headers(guest)).json()
    assert link["is_demo"] is True


def test_the_user_directory_is_gone(client):
    real = register_and_login(client, "real@example.com")
    assert client.get("/users", headers=auth_headers(real)).status_code in (404, 405)
    assert client.get("/users/1", headers=auth_headers(real)).status_code in (404, 405)


def test_demo_accounts_send_no_email(client, mock_send_email):
    from app import email

    with patch("app.email.httpx.post") as post:
        email.send_email("guest-1@guest.example.com", "s", "<p>h</p>", "h")
    post.assert_not_called()


# ---------- cleaning up ----------


def test_expired_guests_are_deleted_with_everything_they_own_and_real_data_is_untouched(client, db_session):
    real = register_and_login(client, "real@example.com")
    real_event_id = create_event(client, real).json()["id"]
    old = start_guest(client)
    old_id = me(client, old)["id"]

    db_session.query(User).filter(User.is_guest.is_(True)).update(
        {"created_at": datetime.now(timezone.utc) - timedelta(hours=25)}
    )
    db_session.commit()
    start_guest(client)  # starting a guest cleans up the expired ones

    assert db_session.get(User, old_id) is None
    remaining = db_session.query(User).filter(User.is_guest.is_(True)).all()
    assert len(remaining) == 5  # the new guest and its four friends, none of the old ones
    assert db_session.query(Event).filter(Event.owner_id.in_([u.id for u in remaining])).count() == 2
    assert db_session.query(EventPoll).count() == 1
    assert db_session.get(Event, real_event_id) is not None
    assert client.get("/users/me", headers=auth_headers(old)).status_code == 401


def test_a_fresh_guest_is_not_deleted(client, db_session):
    first = start_guest(client)
    start_guest(client)
    assert client.get("/users/me", headers=auth_headers(first)).status_code == 200
    assert db_session.query(User).filter(User.guest_of_id.is_(None), User.is_guest.is_(True)).count() == 2


# ---------- limits ----------


def test_starting_guests_is_limited_per_ip(client):
    with patch("app.guests.settings.guest_max_per_ip_per_hour", 2):
        start_guest(client, **{"X-Forwarded-For": "203.0.113.5"})
        start_guest(client, **{"X-Forwarded-For": "203.0.113.5"})
        blocked = client.post("/guest", json={}, headers={"X-Forwarded-For": "203.0.113.5, 10.0.0.1"})
        assert blocked.status_code == 429 and blocked.json()["detail"] == "guest_rate_limited"
        start_guest(client, **{"X-Forwarded-For": "203.0.113.9"})


def test_starting_guests_is_limited_across_the_app_per_day(client):
    with patch("app.guests.settings.guest_daily_limit_global", 1):
        start_guest(client)
        blocked = client.post("/guest", json={})
        assert blocked.status_code == 429 and blocked.json()["detail"] == "guest_limit_reached"


def test_the_guest_token_lasts_as_long_as_the_account(client):
    import jwt

    from app.config import settings

    token = start_guest(client)
    exp = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])["exp"]
    remaining = datetime.fromtimestamp(exp, timezone.utc) - datetime.now(timezone.utc)
    assert timedelta(hours=23) < remaining <= timedelta(hours=24)


def test_guests_use_the_same_ai_limit_as_everyone(client):
    token = start_guest(client)
    with patch("app.routers.ai.settings.ai_daily_limit_per_user", 0), patch("app.routers.ai.settings.bedrock_model_id", "m"):
        response = client.post("/ai/plan-draft", json={"text": "cena el viernes"}, headers=auth_headers(token))
    assert response.status_code == 429


# ---------- admin figures ----------


def test_admin_figures_leave_demo_accounts_out(client, db_session):
    with patch("app.models.user.settings.admin_emails", "admin@example.com"):
        admin_token = register_and_login(client, "admin@example.com")
        user = db_session.query(User).filter_by(email="admin@example.com").one()
        user.email_verified_at = datetime.now(timezone.utc)
        db_session.commit()
        start_guest(client)
        stats = client.get("/admin/stats", headers=auth_headers(admin_token)).json()

    assert stats["users"]["registered"]["total"] == 1
    assert stats["events"]["created"]["total"] == 0
    assert stats["polls"]["created"]["total"] == 0
    assert stats["attendances"]["total"] == 0
    assert [u["email"] for u in stats["users"]["recent_signups"]] == ["admin@example.com"]


def test_sample_dates_are_sensible_whatever_day_it_is(db_session):
    from app import guests

    start = datetime(2027, 3, 1, 15, 0, tzinfo=timezone.utc)  # any Monday; the loop covers the whole week
    for offset in range(7):
        now = start + timedelta(days=offset)
        guest = guests.create_guest(db_session, "es", now)
        events = {e.title: e for e in db_session.query(Event).filter(Event.owner_id.in_(
            [guest.id] + [u.id for u in db_session.query(User).filter_by(guest_of_id=guest.id)]))}
        own, other = events["Asado en el parque"], events["Noche de juegos de mesa"]
        poll = db_session.query(EventPoll).filter_by(owner_id=guest.id).one()
        options = sorted(o.starts_at for o in poll.date_options)

        assert own.starts_at - now >= timedelta(days=3) - timedelta(hours=24)  # a Saturday, at least ~3 days out
        assert other.starts_at - now >= timedelta(days=2) - timedelta(hours=24)
        assert options[0] - now >= timedelta(days=7) - timedelta(hours=24)
        assert [o.starts_at for o in sorted(poll.date_options, key=lambda o: o.id)] == options  # created in order
        assert len(options) == 3 and options[0] < options[1] < options[2]


def test_every_sample_event_and_poll_has_an_embeddable_map_without_an_api_key(client, db_session):
    from urllib.parse import parse_qs, urlparse

    token = start_guest(client)
    sample_invite(client, token)
    items = [*db_session.query(Event).all(), *db_session.query(EventPoll).all()]
    assert len(items) == 3
    for item in items:
        url = urlparse(item.maps_link)
        assert (url.hostname, url.path) == ("www.google.com", "/maps"), item.title
        query = parse_qs(url.query)
        assert query["output"] == ["embed"] and query["q"][0], item.title  # what the frontend treats as embeddable
        assert "key" not in query  # the backend has no Maps key, and none must be stored
