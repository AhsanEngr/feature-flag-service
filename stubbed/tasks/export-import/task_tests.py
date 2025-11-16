import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env():
    env_key = "dev"
    r = client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    assert r.status_code in (200, 409)
    return env_key

def test_export_endpoint_expected_but_missing():
    setup_env()
    r = client.get("/v1/export")
    assert r.status_code == 200  # should exist after implementation

def test_import_endpoint_expected_but_missing():
    setup_env()
    r = client.post("/v1/import", json={"environments": []})
    assert r.status_code == 200  # should exist after implementation

def test_export_filtering_expected():
    env = setup_env()
    r = client.get("/v1/export", params={"environment": env})
    assert r.status_code == 200  # should support filter

def test_export_structure_expected():
    setup_env()
    r = client.get("/v1/export")
    assert r.status_code == 200
    body = r.json()
    assert "environments" in body  # structure expected

def test_import_round_trip_expected():
    env = setup_env()
    # minimal structure
    payload = {"environments": [{"key": env, "name": "Development", "flags": []}]}
    r = client.post("/v1/import", json=payload)
    assert r.status_code == 200

def test_import_idempotent_expected():
    env = setup_env()
    payload = {"environments": [{"key": env, "name": "Development", "flags": []}]}
    r1 = client.post("/v1/import", json=payload); assert r1.status_code == 200
    r2 = client.post("/v1/import", json=payload); assert r2.status_code == 200

