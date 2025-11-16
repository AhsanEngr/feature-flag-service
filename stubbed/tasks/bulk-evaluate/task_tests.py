import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env_and_flags():
    env = "dev"
    client.post("/v1/environments", json={"key": env, "name": "Development"})
    client.post("/v1/flags", json={"environment": env, "key": "f_off", "name": "Off", "enabled": True, "default_value": False})
    client.post("/v1/flags", json={"environment": env, "key": "f_on", "name": "On", "enabled": True, "default_value": True})
    return env

def test_bulk_expected_endpoint():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={
        "environment": env,
        "userKey": "user-1",
        "attributes": {},
        "flags": ["f_off", "f_on"]
    })
    assert r.status_code == 200  # should exist after implementation

def test_bulk_requires_flags():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={"environment": env, "userKey": "u", "attributes": {}, "flags": []})
    assert r.status_code in (200, 400, 422)

def test_bulk_missing_userKey():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={"environment": env, "attributes": {}, "flags": ["f_off"]})
    assert r.status_code in (200, 400, 422)

def test_bulk_unknown_flag_graceful_expected():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={"environment": env, "userKey": "u", "attributes": {}, "flags": ["nope"]})
    assert r.status_code == 200

def test_bulk_multiple_flags_expected():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={"environment": env, "userKey": "u", "attributes": {}, "flags": ["f_off","f_on","nope"]})
    assert r.status_code == 200

def test_bulk_size_smoke_expected():
    env = setup_env_and_flags()
    flags = ["f_off", "f_on"] * 5
    r = client.post("/v1/evaluate/bulk", json={"environment": env, "userKey": "u", "attributes": {}, "flags": flags})
    assert r.status_code == 200

