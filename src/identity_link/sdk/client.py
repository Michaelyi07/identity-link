"""SDK-side client (integration surface for the member mini-program).

- AnonIdStore: generates a UUID v4 anon_id on first launch and persists it to a
  local file; reuses it afterwards; regenerates a valid v4 id if the store is
  missing, corrupt, or holds a non-v4 id.
- SdkClient.track / SdkClient.set_user: thin HTTP wrappers matching the server
  routes. The SDK never sends a contact_id for identity purposes; the server
  derives it from the member token.
"""
import json
import os
import uuid

import httpx

STORE_VERSION_KEY = "anon_id"


def _is_valid_v4(value: str) -> bool:
    try:
        return uuid.UUID(value).version == 4
    except (ValueError, AttributeError, TypeError):
        return False


class AnonIdStore:
    def __init__(self, path: str):
        self.path = path

    def get_or_create(self) -> str:
        stored = self._load()
        if stored is not None and _is_valid_v4(stored):
            return stored
        fresh = str(uuid.uuid4())  # uuid4 -> version 4
        self._save(fresh)
        return fresh

    def reset(self) -> str:
        fresh = str(uuid.uuid4())
        self._save(fresh)
        return fresh

    def _load(self) -> str | None:
        if not os.path.exists(self.path):
            return None
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            value = data.get(STORE_VERSION_KEY)
            return value if isinstance(value, str) else None
        except (ValueError, OSError):
            return None

    def _save(self, value: str) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp_path = self.path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump({STORE_VERSION_KEY: value}, fh)
        os.replace(tmp_path, self.path)


class SdkClient:
    def __init__(self, store: AnonIdStore, base_url: str, transport: httpx.BaseTransport | None = None):
        self.store = store
        self.base_url = base_url.rstrip("/")
        self._http = httpx.Client(base_url=self.base_url, transport=transport, timeout=10.0)

    @property
    def anon_id(self) -> str:
        return self.store.get_or_create()

    def track(self, event_type: str, props: dict | None = None, token: str | None = None) -> dict:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        resp = self._http.post(
            "/sdk/track",
            json={"anon_id": self.anon_id, "event_type": event_type, "props": props or {}},
            headers=headers,
        )
        resp.raise_for_status()
        return resp.json()

    def set_user(self, token: str) -> dict:
        resp = self._http.post(
            "/sdk/set-user",
            json={"anon_id": self.anon_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return resp.json()
