import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env_flag():
    env = "dev"
    client.post("/v1/environments", json={"key": env, "name": "Development"})
    client.post("/v1/flags", json={"environment": env, "key": "f1", "name": "F1", "enabled": True, "default_value": False})
    client.post(f"/v1/flags/{env}/f1/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute":"x","op":"eq","values":["y"],"case_sensitive":False}],
        "percentage_rollout": 100
    })
    client.post(f"/v1/flags/{env}/f1/prerequisites", json={"required_flag_key":"dep","required_value":True})
    client.post("/v1/flags", json={"environment": env, "key": "dep", "name":"DEP","enabled": True, "default_value": True})
    return env

def test_delete_rule():
    env = setup_env_flag()
    # list rules, pick first id
    r = client.get(f"/v1/flags/{env}/f1/rules"); assert r.status_code == 200
    rid = r.json()[0]["id"]
    dr = client.delete(f"/v1/flags/{env}/f1/rules/{rid}")
    assert dr.status_code == 200
    r2 = client.get(f"/v1/flags/{env}/f1/rules"); assert r2.status_code == 200
    assert len(r2.json()) == 0

def test_delete_prerequisite():
    env = setup_env_flag()
    dp = client.delete(f"/v1/flags/{env}/f1/prerequisites/dep")
    assert dp.status_code == 200
    lr = client.get(f"/v1/flags/{env}/f1/prerequisites"); assert lr.status_code == 200
    assert lr.json() == []

def test_delete_flag_cascades():
    env = setup_env_flag()
    df = client.delete(f"/v1/flags/{env}/f1")
    assert df.status_code == 200
    gl = client.get(f"/v1/flags/{env}/f1")
    assert gl.status_code == 404
    # ensure no rules remain
    r = client.get(f"/v1/flags/{env}/f1/rules")
    assert r.status_code == 404

def test_delete_nonexistent_rule_404():
    env = setup_env_flag()
    dr = client.delete(f"/v1/flags/{env}/f1/rules/99999")
    assert dr.status_code == 404

def test_delete_nonexistent_flag_404():
    env = setup_env_flag()
    df = client.delete(f"/v1/flags/{env}/nope")
    assert df.status_code == 404

def test_audit_entries_for_deletes():
    env = setup_env_flag()
    r = client.get(f"/v1/flags/{env}/f1/rules"); rid = r.json()[0]["id"]
    client.delete(f"/v1/flags/{env}/f1/rules/{rid}")
    client.delete(f"/v1/flags/{env}/f1/prerequisites/dep")
    client.delete(f"/v1/flags/{env}/f1")
    audits = client.get("/v1/audits").json()
    actions = [a["action"] for a in audits]
    assert "delete" in actions

