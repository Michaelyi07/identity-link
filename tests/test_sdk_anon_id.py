"""SDK anon_id store: v4 generation, persistence, reuse, corruption regeneration."""
import json
import uuid

from identity_link.sdk.client import AnonIdStore, _is_valid_v4


def test_first_launch_generates_v4(tmp_path):
    store = AnonIdStore(str(tmp_path / "anon.json"))
    anon = store.get_or_create()
    assert _is_valid_v4(anon)
    assert uuid.UUID(anon).version == 4


def test_reused_on_relaunch(tmp_path):
    path = str(tmp_path / "anon.json")
    store = AnonIdStore(path)
    first = store.get_or_create()
    # a brand-new store object over the same file = a later launch
    second = AnonIdStore(path).get_or_create()
    assert first == second


def test_corrupted_store_regenerated(tmp_path):
    path = tmp_path / "anon.json"
    path.write_text("this is not json", encoding="utf-8")
    anon = AnonIdStore(str(path)).get_or_create()
    assert _is_valid_v4(anon)
    assert json.loads(path.read_text(encoding="utf-8"))["anon_id"] == anon


def test_non_v4_id_regenerated(tmp_path):
    path = tmp_path / "anon.json"
    stale = str(uuid.uuid1())  # version 1, not v4
    path.write_text(json.dumps({"anon_id": stale}), encoding="utf-8")
    anon = AnonIdStore(str(path)).get_or_create()
    assert _is_valid_v4(anon)
    assert anon != stale
