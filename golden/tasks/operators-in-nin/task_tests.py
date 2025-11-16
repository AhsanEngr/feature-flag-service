import os
import uuid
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

def test_in_operator_basic():
    env_key, flag_key = setup_env_and_flag("in-basic")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "role",
            "op": "in",
            "values": ["admin", "owner"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200

    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u1", "attributes": {"role": "OWNER"}
    })
    assert ev.status_code == 200
    body = ev.json()
    assert body["matched"] is True
    assert body["value"] is True

def test_nin_operator_basic():
    env_key, flag_key = setup_env_and_flag("nin-basic")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "tier",
            "op": "nin",
            "values": ["gold", "platinum"],
            "case_sensitive": False
        }]
    })
    assert r.status_code == 200

    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u2", "attributes": {"tier": "silver"}
    })
    assert ev.status_code == 200
    body = ev.json()
    assert body["matched"] is True
    assert body["value"] is True

def test_in_operator_case_sensitive():
    env_key, flag_key = setup_env_and_flag("in-case")
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "region",
            "op": "in",
            "values": ["EMEA"],
            "case_sensitive": True
        }]
    })
    assert r.status_code == 200

    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u3", "attributes": {"region": "EMEA"}
    })
    assert ev.status_code == 200
    assert ev.json()["matched"] is True

    ev2 = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u4", "attributes": {"region": "emea"}
    })
    assert ev2.status_code == 200
    assert ev2.json()["matched"] is False

def test_mixed_rules_order():
    env_key, flag_key = setup_env_and_flag("mixed-order")
    # First rule nin excludes test
    r1 = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": False,
        "clauses": [{
            "attribute": "country",
            "op": "nin",
            "values": ["us"],
            "case_sensitive": False
        }]
    })
    # Second rule in includes beta countries
    r2 = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{
            "attribute": "country",
            "op": "in",
            "values": ["us", "ca"],
            "case_sensitive": False
        }]
    })
    assert r1.status_code == 200 and r2.status_code == 200

    ev = client.post("/v1/evaluate", json={
        "environment": env_key, "flag": flag_key, "userKey": "u5", "attributes": {"country": "US"}
    })
    assert ev.status_code == 200
    body = ev.json()
    assert body["matched"] is True
    assert body["value"] is True

