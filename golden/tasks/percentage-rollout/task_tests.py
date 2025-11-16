import os
import uuid
import hashlib
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env_and_flag(key: str):
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = key
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": key, "enabled": True, "default_value": False
    })
    return env_key, flag_key

def bucket(flag_key: str, user_key: str, salt: str = "") -> int:
    h = hashlib.sha256(f"{flag_key}:{user_key}:{salt}".encode("utf-8")).hexdigest()[:8]
    return int(h, 16) % 100

def find_user_for_threshold(flag_key: str, threshold: int, want_below: bool) -> str:
    i = 0
    while True:
        u = f"user-{i}"
        b = bucket(flag_key, u, "")
        if (want_below and b < threshold) or ((not want_below) and b >= threshold):
            return u
        i += 1

def find_user_for_bucket(flag_key: str, target_bucket: int) -> str:
    i = 0
    while True:
        u = f"user-eq-{i}"
        if bucket(flag_key, u, "") == target_bucket:
            return u
        i += 1

def test_rollout_zero_never_matches():
    env_key, flag_key = setup_env_and_flag("rollout-zero")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "percentage_rollout": 0,
        "clauses": [{"attribute": "group", "op": "eq", "values": ["all"], "case_sensitive": False}]
    })
    assert r.status_code == 200
    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "any", "attributes": {"group": "all"}
    })
    assert ev.status_code == 200
    assert ev.json()["matched"] is False

def test_rollout_hundred_always_matches():
    env_key, flag_key = setup_env_and_flag("rollout-100")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "percentage_rollout": 100,
        "clauses": [{"attribute": "group", "op": "eq", "values": ["all"], "case_sensitive": False}]
    })
    assert r.status_code == 200
    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "any", "attributes": {"group": "all"}
    })
    assert ev.status_code == 200
    assert ev.json()["matched"] is True

def test_rollout_deterministic_split():
    env_key, flag_key = setup_env_and_flag("rollout-30")
    pct = 30
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "percentage_rollout": pct,
        "clauses": [{"attribute": "group", "op": "eq", "values": ["beta"], "case_sensitive": False}]
    })
    assert r.status_code == 200

    low_user = find_user_for_threshold(flag_key, pct, want_below=True)
    high_user = find_user_for_threshold(flag_key, pct, want_below=False)

    ev_low = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": low_user, "attributes": {"group": "beta"}
    })
    ev_high = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": high_user, "attributes": {"group": "beta"}
    })
    assert ev_low.status_code == 200 and ev_high.status_code == 200
    assert ev_low.json()["matched"] is True
    assert ev_high.json()["matched"] is False

def test_rollout_boundary_exclusive():
    env_key, flag_key = setup_env_and_flag("rollout-boundary")
    pct = 50
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "percentage_rollout": pct,
        "clauses": [{"attribute": "group", "op": "eq", "values": ["beta"], "case_sensitive": False}]
    })
    assert r.status_code == 200

    # Find a user whose bucket is exactly equal to threshold -> should NOT match
    eq_user = find_user_for_bucket(flag_key, pct)
    ev_eq = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": eq_user, "attributes": {"group": "beta"}
    })
    assert ev_eq.status_code == 200
    assert ev_eq.json()["matched"] is False

