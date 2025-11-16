import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_flag():
    env = "dev"
    client.post("/v1/environments", json={"key": env, "name": "Development"})
    client.post("/v1/flags", json={"environment": env, "key": "f1", "name": "F1", "enabled": False, "default_value": False})
    return env

def test_patch_update_name():
    env = setup_flag()
    r = client.patch(f"/v1/flags/{env}/f1", json={"name": "New Name"})
    assert r.status_code == 200
    assert r.json()["name"] == "New Name"

def test_patch_update_enabled_and_default_value():
    env = setup_flag()
    r = client.patch(f"/v1/flags/{env}/f1", json={"enabled": True, "default_value": True})
    assert r.status_code == 200
    body = r.json()
    assert body["enabled"] is True and body["default_value"] is True

def test_patch_version_bumped():
    env = setup_flag()
    r1 = client.get(f"/v1/flags/{env}/f1"); v1 = r1.json()["version"]
    r2 = client.patch(f"/v1/flags/{env}/f1", json={"enabled": True}); v2 = r2.json()["version"]
    assert v2 == v1 + 1

def test_patch_noop_does_not_bump_version():
    env = setup_flag()
    r1 = client.get(f"/v1/flags/{env}/f1"); v1 = r1.json()["version"]
    r2 = client.patch(f"/v1/flags/{env}/f1", json={}); assert r2.status_code == 200
    r3 = client.get(f"/v1/flags/{env}/f1"); v2 = r3.json()["version"]
    assert v2 == v1

def test_patch_404_for_missing_flag():
    env = setup_flag()
    r = client.patch(f"/v1/flags/{env}/nope", json={"name": "x"})
    assert r.status_code == 404

def test_audit_created_on_update():
    env = setup_flag()
    client.patch(f"/v1/flags/{env}/f1", json={"enabled": True})
    audits = client.get("/v1/audits").json()
    assert any(a["action"] == "update" and a["subject_type"] == "flag" for a in audits)

