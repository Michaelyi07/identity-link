"""Server-side contact_id derivation: token is the only source; client input ignored."""
import uuid

from sqlalchemy import select

from identity_link.models import TrackEvent


def _last_event(session):
    return session.execute(
        select(TrackEvent).order_by(TrackEvent.created_at.desc(), TrackEvent.id)
    ).scalars().first()


def test_server_derives_contact_id_from_token(client, session, token_factory):
    cid, tok = token_factory()
    anon = str(uuid.uuid4())
    r = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "page_view"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["contact_id"] == cid
    event = _last_event(session)
    assert str(event.contact_id) == cid


def test_client_supplied_contact_id_ignored(client, session, token_factory):
    cid, tok = token_factory()
    fake_client_cid = str(uuid.uuid4())
    anon = str(uuid.uuid4())
    r = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "page_view", "contact_id": fake_client_cid},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200
    assert r.json()["contact_id"] == cid  # token-derived, not the client value
    event = _last_event(session)
    assert str(event.contact_id) == cid
    assert event.contact_id != uuid.UUID(fake_client_cid)


def test_no_token_contact_id_unset_event_keeps_anon_id(client, session):
    anon = str(uuid.uuid4())
    r = client.post("/sdk/track", json={"anon_id": anon, "event_type": "page_view"})
    assert r.status_code == 200
    assert r.json()["contact_id"] is None
    event = _last_event(session)
    assert event.contact_id is None
    assert str(event.anon_id) == anon


def test_garbage_token_contact_id_unset(client, session):
    anon = str(uuid.uuid4())
    r = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "page_view"},
        headers={"Authorization": "Bearer not-a-real-token"},
    )
    assert r.status_code == 200
    assert r.json()["contact_id"] is None
    assert _last_event(session).contact_id is None


def test_expired_token_contact_id_unset(client, session, token_factory):
    cid, tok = token_factory(expired=True)
    anon = str(uuid.uuid4())
    r = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "page_view"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200
    assert r.json()["contact_id"] is None
    assert _last_event(session).contact_id is None


def test_tampered_token_rejected(client, session, token_factory):
    cid, tok = token_factory()
    tampered = tok[:-4] + ("0000" if tok[-4:] != "0000" else "1111")
    anon = str(uuid.uuid4())
    r = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "page_view"},
        headers={"Authorization": f"Bearer {tampered}"},
    )
    assert r.status_code == 200
    assert r.json()["contact_id"] is None
