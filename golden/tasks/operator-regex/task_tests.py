import os
import uuid
import re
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

def test_regex_case_insensitive_match():
    env_key, flag_key = setup_env_and_flag("regex-ci")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "email",
            "op": "regex",
            "values": [r".+@example\.com$"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200
    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u1", "attributes": {"email": "USER@EXAMPLE.COM"}
    })
    assert ev.status_code == 200
    body = ev.json()
    assert body["matched"] is True and body["value"] is True

def test_regex_case_sensitive_mismatch():
    env_key, flag_key = setup_env_and_flag("regex-cs")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "id",
            "op": "regex",
            "values": [r"^AB\d+$"],
            "case_sensitive": True
        }]
    })
    assert r.status_code == 200
    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u2", "attributes": {"id": "ab123"}
    })
    assert ev.status_code == 200
    assert ev.json()["matched"] is False

def test_regex_invalid_pattern_rejected():
    env_key, flag_key = setup_env_and_flag("regex-invalid")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "path",
            "op": "regex",
            "values": ["[invalid"],  # unbalanced bracket
            "case_sensitive": False
        }]
    })
    assert r.status_code == 422

def test_regex_multiple_patterns_or_logic():
    env_key, flag_key = setup_env_and_flag("regex-or")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "tag",
            "op": "regex",
            "values": [r"^alpha-", r"-beta$"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200
    ev1 = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u3", "attributes": {"tag": "alpha-123"}
    })
    ev2 = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u4", "attributes": {"tag": "v2-beta"}
    })
    assert ev1.status_code == 200 and ev2.status_code == 200
    assert ev1.json()["matched"] is True and ev2.json()["matched"] is True

def test_regex_with_eq_clause_must_both_match():
    env_key, flag_key = setup_env_and_flag("regex-and-eq")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [
            {"attribute": "env", "op": "eq", "values": ["prod"], "case_sensitive": False},
            {"attribute": "svc", "op": "regex", "values": [r"^web-\d+$"], "case_sensitive": False},
        ]
    })
    assert r.status_code == 200
    ok = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u5", "attributes": {"env": "PROD", "svc": "web-12"}
    })
    miss = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u6", "attributes": {"env": "PROD", "svc": "api-12"}
    })
    assert ok.status_code == 200 and ok.json()["matched"] is True
    assert miss.status_code == 200 and miss.json()["matched"] is False

