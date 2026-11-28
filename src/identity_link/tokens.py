"""S3-MINI member-token stub (integration point, see README).

Token format: base64url(payload_json) + "." + hex(HMAC-SHA256(payload, secret)).
Payload: {"sub": "<contact_id uuid>", "exp": <unix epoch seconds>}.

In production the real S3-MINI token replaces this stub; the server always
derives contact_id from the verified token ("sub"), never from client input.
"""
import base64
import hashlib
import hmac
import json
import time

from . import config


def issue_token(contact_id: str, ttl_seconds: int = 3600, *, now: int | None = None) -> str:
    """Stub-side helper (test fixtures / local dev only)."""
    payload = {
        "sub": contact_id,
        "exp": (now if now is not None else int(time.time())) + ttl_seconds,
        "iss": "s3-mini-stub",
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8"))
    sig = hmac.new(config.token_secret(), raw, hashlib.sha256).hexdigest()
    return raw.decode("ascii") + "." + sig


def verify_token(token: str, *, now: int | None = None) -> dict | None:
    """Return payload dict if signature and expiry are valid, else None."""
    try:
        raw, sig = token.split(".", 1)
        raw_b = raw.encode("ascii")
        expected = hmac.new(config.token_secret(), raw_b, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(base64.urlsafe_b64decode(raw_b))
        if int(payload["exp"]) < (now if now is not None else int(time.time())):
            return None
        return payload
    except (ValueError, KeyError, TypeError):
        return None


def contact_id_from_token(token: str, *, now: int | None = None) -> str | None:
    payload = verify_token(token, now=now)
    return payload["sub"] if payload else None
