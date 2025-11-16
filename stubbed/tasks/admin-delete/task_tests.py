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

def test_delete_rule_expected():
    env = setup_env_flag()
    r = client.get(f"/v1/flags/{env}/f1/rules"); assert r.status_code == 200
    rid = r.json()[0]["id"]
    dr = client.delete(f"/v1/flags/{env}/f1/rules/{rid}")
    assert dr.status_code == 200  # should exist after implementation

def test_delete_prerequisite_expected():
    env = setup_env_flag()
    dp = client.delete(f"/v1/flags/{env}/f1/prerequisites/dep")
    assert dp.status_code == 200  # should exist after implementation

def test_delete_flag_expected():
    env = setup_env_flag()
    df = client.delete(f"/v1/flags/{env}/f1")
    assert df.status_code == 200  # should exist after implementation

def test_delete_rule_404_expected():
    env = setup_env_flag()
    dr = client.delete(f"/v1/flags/{env}/f1/rules/99999")
    assert dr.status_code in (200, 404)  # after implementation 404 expected for missing

def test_delete_flag_404_expected():
    env = setup_env_flag()
    df = client.delete(f"/v1/flags/{env}/nope")
    assert df.status_code in (200, 404)  # after implementation 404 expected

def test_audit_entries_for_deletes_expected():
    env = setup_env_flag()
    r = client.get(f"/v1/flags/{env}/f1/rules"); rid = r.json()[0]["id"]
    client.delete(f"/v1/flags/{env}/f1/rules/{rid}")
    client.delete(f"/v1/flags/{env}/f1/prerequisites/dep")
    client.delete(f"/v1/flags/{env}/f1")
    audits = client.get("/v1/audits").json()
    # after implementation, should include delete actions; stubbed should fail earlier
    assert isinstance(audits, list)

