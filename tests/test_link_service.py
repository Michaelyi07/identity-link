"""AC1/AC2 link service behaviour: write on auth_success, conflict-safe, idempotent."""
import uuid

from sqlalchemy import select

from identity_link.models import IdentityLinkConflict, TrackEvent, TrackIdentityLink
from identity_link.service import record_auth_success


def _links(session):
    return session.execute(select(TrackIdentityLink)).scalars().all()


def _conflicts(session):
    return session.execute(select(IdentityLinkConflict)).scalars().all()


def test_ac1_auth_success_writes_link(session):
    anon = uuid.uuid4()
    contact = uuid.uuid4()
    result = record_auth_success(session, anon_id=anon, contact_id=contact, source="auth_success")
    assert result["status"] == "linked"
    links = _links(session)
    assert len(links) == 1
    link = links[0]
    assert link.anon_id == anon
    assert link.contact_id == contact
    assert link.source == "auth_success"
    assert link.linked_at is not None and link.linked_at.tzinfo is not None  # server time, tz-aware


def test_ac2_conflict_recorded_and_original_intact(session):
    anon = uuid.uuid4()
    first = uuid.uuid4()
    second = uuid.uuid4()
    r1 = record_auth_success(session, anon_id=anon, contact_id=first)
    assert r1["status"] == "linked"
    before = _links(session)[0]
    r2 = record_auth_success(session, anon_id=anon, contact_id=second)
    assert r2["status"] == "conflict"
    links = _links(session)
    assert len(links) == 1  # still exactly one link row
    after = links[0]
    # original link untouched
    assert after.id == before.id
    assert after.contact_id == first
    assert after.contact_id != second
    conflicts = _conflicts(session)
    assert len(conflicts) == 1
    c = conflicts[0]
    assert c.anon_id == anon
    assert c.existing_contact_id == first
    assert c.attempted_contact_id == second
    assert c.existing_link_id == before.id
    assert c.reason == "anon_id_already_linked_to_different_contact"


def test_same_contact_relink_idempotent(session):
    anon = uuid.uuid4()
    contact = uuid.uuid4()
    r1 = record_auth_success(session, anon_id=anon, contact_id=contact)
    r2 = record_auth_success(session, anon_id=anon, contact_id=contact)
    assert r1["status"] == "linked"
    assert r2["status"] == "already_linked"
    assert len(_links(session)) == 1
    assert len(_conflicts(session)) == 0


def test_different_anon_ids_link_to_same_contact(session):
    anon_a, anon_b = uuid.uuid4(), uuid.uuid4()
    contact = uuid.uuid4()
    assert record_auth_success(session, anon_id=anon_a, contact_id=contact)["status"] == "linked"
    assert record_auth_success(session, anon_id=anon_b, contact_id=contact)["status"] == "linked"
    assert len(_links(session)) == 2


def test_ac1_via_api_ingest(client, session, token_factory):
    cid, tok = token_factory()
    anon = str(uuid.uuid4())
    r = client.post(
        "/events/ingest",
        json={"anon_id": anon, "event_type": "auth_success"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200
    assert r.json()["link_status"] == "linked"
    links = _links(session)
    assert len(links) == 1
    assert str(links[0].contact_id) == cid
    assert links[0].source == "auth_success"


def test_ac1_via_api_set_user(client, session, token_factory):
    cid, tok = token_factory()
    anon = str(uuid.uuid4())
    r = client.post(
        "/sdk/set-user",
        json={"anon_id": anon},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200
    assert r.json()["link_status"] == "linked"
    links = _links(session)
    assert len(links) == 1 and str(links[0].contact_id) == cid
    # the setUser call wrote an auth_success event as well
    events = session.execute(select(TrackEvent)).scalars().all()
    assert any(e.event_type == "auth_success" for e in events)


def test_auth_success_without_token_rejected(client):
    anon = str(uuid.uuid4())
    r = client.post("/events/ingest", json={"anon_id": anon, "event_type": "auth_success"})
    assert r.status_code == 401


def test_ac1_via_sdk_track_auth_success_writes_link(client, session, token_factory):
    """The /sdk/track entry point must also write the link on auth_success."""
    cid, tok = token_factory()
    anon = str(uuid.uuid4())
    r = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "auth_success"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["link_status"] == "linked"
    assert body["conflict_recorded"] is False
    links = _links(session)
    assert len(links) == 1
    assert str(links[0].contact_id) == cid


def test_sdk_track_auth_success_without_token_rejected(client):
    anon = str(uuid.uuid4())
    r = client.post("/sdk/track", json={"anon_id": anon, "event_type": "auth_success"})
    assert r.status_code == 401


def test_sdk_track_auth_success_conflict_path(client, session, token_factory):
    """A second, different contact on the same anon_id via /sdk/track records a conflict."""
    anon = str(uuid.uuid4())
    cid1, tok1 = token_factory()
    cid2, tok2 = token_factory()
    r1 = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "auth_success"},
        headers={"Authorization": f"Bearer {tok1}"},
    )
    r2 = client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "auth_success"},
        headers={"Authorization": f"Bearer {tok2}"},
    )
    assert r1.json()["link_status"] == "linked"
    assert r2.json()["link_status"] == "conflict"
    assert r2.json()["conflict_recorded"] is True
    assert len(_links(session)) == 1
    assert len(_conflicts(session)) == 1
