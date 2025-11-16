import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env_and_flag():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = "greeting-flag"
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "Greeting Flag", "enabled": True, "default_value": False
    })
    return env_key, flag_key

def test_rule_eq_match_and_ordering():
    env_key, flag_key = setup_env_and_flag()

    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "country",
            "op": "eq",
            "values": ["us"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200

    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": False,
        "clauses": [{
            "attribute": "plan",
            "op": "ne",
            "values": ["free"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200

    ev = client.post("/v1/evaluate", json={
        "environment": env_key,
        "flag": flag_key,
        "userKey": "u1",
        "attributes": {"country": "US", "plan": "free"}
    })
    assert ev.status_code == 200
    body = ev.json()
    assert body["matched"] is True
    assert body["reason"] == "rule_match"
    assert body["value"] is True



def test_case_insensitive_eq_matching():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = "ci-flag"
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "CI Flag", "enabled": True, "default_value": False
    })
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "region",
            "op": "eq",
            "values": ["emea"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200
    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u4", "attributes": {"region": "EMEA"}
    })
    assert ev.status_code == 200
    body = ev.json()
    assert body["matched"] is True
    assert body["value"] is True

def test_rules_list_ordering():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = "order-flag"
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "Order Flag", "enabled": True, "default_value": False
    })
    r1 = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": False,
        "clauses": [{"attribute": "tier", "op": "eq", "values": ["gold"], "case_sensitive": False}]
    })
    r2 = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute": "tier", "op": "eq", "values": ["silver"], "case_sensitive": False}]
    })
    assert r1.status_code == 200 and r2.status_code == 200
    lr = client.get(f"/v1/flags/{env_key}/{flag_key}/rules")
    assert lr.status_code == 200
    rules = lr.json()
    assert len(rules) == 2
    assert rules[0]["order_index"] == 0
    assert rules[1]["order_index"] == 1

def test_ne_case_insensitive_positive():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = "ne-flag"
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "NE Flag", "enabled": True, "default_value": False
    })
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "plan",
            "op": "ne",
            "values": ["pro"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200
    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u5", "attributes": {"plan": "FREE"}
    })
    assert ev.status_code == 200
    body = ev.json()
    assert body["matched"] is True
    assert body["value"] is True

def test_invalid_operator_rejected():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = "invalid-op-flag"
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "Invalid Op Flag", "enabled": True, "default_value": False
    })
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "tier",
            "op": "gt",
            "values": ["gold"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 422

def test_values_bounds_rejected_empty():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = "empty-values-flag"
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "Empty Values Flag", "enabled": True, "default_value": False
    })
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "tier",
            "op": "eq",
            "values": [],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 422

def test_multiple_clauses_and_matching():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    flag_key = "multi-clause-flag"
    client.post("/v1/flags", json={
        "environment": env_key, "key": flag_key, "name": "Multi Clause Flag", "enabled": True, "default_value": False
    })
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [
            {"attribute": "country", "op": "eq", "values": ["us"], "case_sensitive": False},
            {"attribute": "tier", "op": "eq", "values": ["gold"], "case_sensitive": False},
        ]
    })
    assert r.status_code == 200
    # Both match -> rule fires
    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u6", "attributes": {"country": "US", "tier": "gold"}
    })
    assert ev.status_code == 200
    assert ev.json()["matched"] is True
    # One missing -> default
    ev2 = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u7", "attributes": {"country": "US"}
    })
    assert ev2.status_code == 200
    assert ev2.json()["matched"] is False

