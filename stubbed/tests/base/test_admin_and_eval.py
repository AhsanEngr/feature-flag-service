import os
import uuid
import pytest
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def test_environment_and_flag_crud_and_evaluate_default():
    # Create environment
    env_key = "dev"
    r = client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    assert r.status_code == 200
    assert r.json()["key"] == env_key

    # List environments
    r = client.get("/v1/environments")
    assert r.status_code == 200
    assert any(e["key"] == env_key for e in r.json())

    # Create flag (disabled with default false)
    flag_key = "new-homepage"
    r = client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "New Homepage", "enabled": False, "default_value": False
    })
    assert r.status_code == 200
    body = r.json()
    assert body["key"] == flag_key
    assert body["enabled"] is False
    assert body["default_value"] is False
    assert body["version"] == 1

    # Get flag
    r = client.get(f"/v1/flags/{env_key}/{flag_key}")
    assert r.status_code == 200
    assert r.json()["key"] == flag_key

    # List flags
    r = client.get(f"/v1/flags", params={"environment": env_key})
    assert r.status_code == 200
    assert any(f["key"] == flag_key for f in r.json())

    # Evaluate (disabled -> default false)
    r = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "user-123", "attributes": {"country": "us"}
    })
    assert r.status_code == 200
    ev = r.json()
    assert ev["value"] is False
    assert ev["reason"] in ("flag_disabled", "default")
    assert ev["matched"] is False
    assert isinstance(ev["version"], int)

