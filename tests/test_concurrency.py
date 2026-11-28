"""Concurrency: exactly one link wins; the loser records a conflict (real PG, two sessions)."""
import threading
import uuid

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from identity_link import config
from identity_link.models import IdentityLinkConflict, TrackIdentityLink
from identity_link.service import record_auth_success


def test_concurrent_auth_single_winner(clean_tables):
    anon = uuid.uuid4()
    contact_a = uuid.uuid4()
    contact_b = uuid.uuid4()
    engines = [create_engine(config.database_url()), create_engine(config.database_url())]
    results = [None, None]
    barrier = threading.Barrier(2)

    def attempt(idx, contact):
        session = Session(engines[idx])
        try:
            barrier.wait(timeout=10)
            results[idx] = record_auth_success(
                session, anon_id=anon, contact_id=contact, source="auth_success"
            )
        finally:
            session.close()

    threads = [
        threading.Thread(target=attempt, args=(0, contact_a)),
        threading.Thread(target=attempt, args=(1, contact_b)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    statuses = sorted(r["status"] for r in results if r)
    assert statuses == ["conflict", "linked"], f"unexpected statuses: {results}"

    with Session(engines[0]) as verify:
        links = verify.execute(select(TrackIdentityLink)).scalars().all()
        conflicts = verify.execute(select(IdentityLinkConflict)).scalars().all()

    assert len(links) == 1, "exactly one link row must exist after concurrent auth"
    link = links[0]
    assert link.contact_id in (contact_a, contact_b)
    winner_contact = link.contact_id
    loser_contact = contact_b if winner_contact == contact_a else contact_a

    assert len(conflicts) == 1, "the losing auth must be recorded as a conflict"
    conflict = conflicts[0]
    assert conflict.existing_contact_id == winner_contact
    assert conflict.attempted_contact_id == loser_contact
    assert conflict.anon_id == anon
    assert conflict.existing_link_id == link.id

    for eng in engines:
        eng.dispose()
