"""AC3: raw events are never rewritten — no backfill path exists.

Mechanism-level: an engine-level listener fails the test if any UPDATE/DELETE
statement targets track_event during the whole scenario; plus a row snapshot
comparison before/after the link write.
"""
import uuid

from sqlalchemy import event, select, text

from identity_link.models import TrackEvent
from identity_link.service import record_auth_success


def _snapshot(engine):
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, event_type, anon_id, contact_id, props, org_id, site_id, created_at "
                "FROM track_event ORDER BY id"
            )
        ).all()
    return rows


def test_ac3_no_backfill_ever_rewrites_raw_events(engine, session):
    # pre-auth anonymous events
    anon = uuid.uuid4()
    pre1 = TrackEvent(id=uuid.uuid4(), event_type="page_view", anon_id=anon)
    pre2 = TrackEvent(id=uuid.uuid4(), event_type="btn_click", anon_id=anon)
    # one post-auth event with a different anon (no link) for realism
    post = TrackEvent(
        id=uuid.uuid4(), event_type="order_submit", anon_id=uuid.uuid4(), contact_id=uuid.uuid4()
    )
    session.add_all([pre1, pre2, post])
    session.commit()

    forbidden = {"UPDATE", "DELETE"}

    def _guard(conn, cursor, statement, parameters, context, executemany):
        head = statement.lstrip()[:6].upper()
        assert head not in forbidden or "track_event" not in statement, (
            f"raw event rewrite attempted: {statement[:120]}"
        )

    listener = event.listen(engine, "before_cursor_execute", _guard)
    try:
        before = _snapshot(engine)
        record_auth_success(session, anon_id=anon, contact_id=uuid.uuid4())
        after = _snapshot(engine)
    finally:
        event.remove(engine, "before_cursor_execute", _guard)

    assert before == after, "track_event rows changed during identity linking (backfill!)"
    with engine.connect() as conn:
        pre_rows = conn.execute(
            text("SELECT contact_id FROM track_event WHERE anon_id = :a ORDER BY created_at"),
            {"a": str(anon)},
        ).scalars().all()
    assert pre_rows == [None, None], "pre-auth anonymous rows must stay anonymous"


def test_ac3_api_full_flow_leaves_raw_rows_unmodified(client, engine, session, token_factory):
    from identity_link import tokens

    cid = str(uuid.uuid4())
    tok = tokens.issue_token(cid)
    anon = str(uuid.uuid4())
    # pre-auth anonymous events through the SDK route
    client.post("/sdk/track", json={"anon_id": anon, "event_type": "page_view"})
    client.post("/sdk/track", json={"anon_id": anon, "event_type": "btn_click"})
    before = _snapshot(engine)

    client.post(
        "/sdk/set-user",
        json={"anon_id": anon},
        headers={"Authorization": f"Bearer {tok}"},
    )
    client.post(
        "/sdk/track",
        json={"anon_id": anon, "event_type": "member_home"},
        headers={"Authorization": f"Bearer {tok}"},
    )

    after = _snapshot(engine)
    old_rows = {r[0]: r for r in before}
    new_rows = {r[0]: r for r in after}
    for event_id, old in old_rows.items():
        assert new_rows[event_id] == old, f"raw event {event_id} was rewritten"
    # post-auth events (auth_success from setUser + member_home) got token-derived contact_id
    added = [r for eid, r in new_rows.items() if eid not in old_rows]
    member_rows = [r for r in added if r[3] is not None]
    assert len(member_rows) == 2  # auth_success + member_home
    assert all(str(r[3]) == cid for r in member_rows)
