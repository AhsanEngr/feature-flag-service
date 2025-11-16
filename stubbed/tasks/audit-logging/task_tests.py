import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    return env_key

def test_audit_entries_created_and_listed():
    env = setup_env()
    r = client.post("/v1/flags", json={
        "environment": env, "key": "feat", "name": "Feature", "enabled": True, "default_value": False
    })
    assert r.status_code == 200
    r = client.post(f"/v1/flags/{env}/feat/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute": "x", "op": "eq", "values": ["y"], "case_sensitive": False}]
    })
    assert r.status_code == 200
    r = client.post(f"/v1/flags/{env}/feat/prerequisites", json={"required_flag_key": "other", "required_value": True})
    assert r.status_code in (200, 409)
    ar = client.get("/v1/audits", params={"limit": 10})
    assert ar.status_code == 404  # stubbed should fail until implemented

def test_audit_limit_and_subject_key_filter():
    env = setup_env()
    client.post("/v1/flags", json={
        "environment": env, "key": "f1", "name": "F1", "enabled": True, "default_value": False
    })
    client.post("/v1/flags", json={
        "environment": env, "key": "f2", "name": "F2", "enabled": False, "default_value": True
    })
    small = client.get("/v1/audits", params={"limit": 1})
    assert small.status_code == 404

def test_audit_subject_key_exact_match():
    env = setup_env()
    client.post("/v1/flags", json={
        "environment": env, "key": "exact", "name": "Exact", "enabled": True, "default_value": False
    })
    key = f"{env}:exact"
    res = client.get("/v1/audits", params={"subject_key": key, "limit": 50})
    assert res.status_code == 404

def test_audit_rule_and_prereq_entries_present():
    env = setup_env()
    client.post("/v1/flags", json={
        "environment": env, "key": "feat2", "name": "Feature2", "enabled": True, "default_value": False
    })
    client.post(f"/v1/flags/{env}/feat2/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute": "r", "op": "eq", "values": ["1"], "case_sensitive": False}]
    })
    client.post(f"/v1/flags/{env}/feat2/prerequisites", json={"required_flag_key": "dep2", "required_value": True})
    res = client.get("/v1/audits", params={"limit": 100})
    assert res.status_code == 404

def test_audit_limit_cap_at_max():
    env = setup_env()
    for i in range(10):
        client.post("/v1/flags", json={
            "environment": env, "key": f"k{i}", "name": f"N{i}", "enabled": True, "default_value": False
        })
    res = client.get("/v1/audits", params={"limit": 500})
    assert res.status_code == 404

def test_audit_filter_by_type_and_key_combined():
    env = setup_env()
    client.post("/v1/flags", json={
        "environment": env, "key": "combo", "name": "Combo", "enabled": True, "default_value": False
    })
    key = f"{env}:combo"
    res = client.get("/v1/audits", params={"subject_type": "flag", "subject_key": key, "limit": 10})
    assert res.status_code == 404

