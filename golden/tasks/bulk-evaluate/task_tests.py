import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env_and_flags():
    env = "dev"
    client.post("/v1/environments", json={"key": env, "name": "Development"})
    # default off
    client.post("/v1/flags", json={"environment": env, "key": "f_off", "name": "Off", "enabled": True, "default_value": False})
    # default on
    client.post("/v1/flags", json={"environment": env, "key": "f_on", "name": "On", "enabled": True, "default_value": True})
    # rule-based
    client.post("/v1/flags", json={"environment": env, "key": "f_rule", "name": "Rule", "enabled": True, "default_value": False})
    client.post(f"/v1/flags/{env}/f_rule/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute": "tier", "op": "eq", "values": ["pro"], "case_sensitive": False}],
        "percentage_rollout": None
    })
    return env

def test_bulk_happy_path_mixed_results():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={
        "environment": env,
        "userKey": "user-1",
        "attributes": {"tier": "pro"},
        "flags": ["f_off", "f_on", "f_rule"]
    })
    assert r.status_code == 200
    body = r.json()["results"]
    by_flag = {i["flag"]: i for i in body}
    assert by_flag["f_off"]["value"] is False
    assert by_flag["f_on"]["value"] is True
    assert by_flag["f_rule"]["value"] is True and by_flag["f_rule"]["reason"] in ("rule_match","default")

def test_bulk_unknown_flag_graceful():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={
        "environment": env, "userKey": "u", "attributes": {}, "flags": ["nope"]
    })
    assert r.status_code == 200
    res = r.json()["results"][0]
    assert res["flag"] == "nope" and res["matched"] is False

def test_bulk_empty_flags_422():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={
        "environment": env, "userKey": "u", "attributes": {}, "flags": []
    })
    assert r.status_code in (422, 400)

def test_bulk_missing_userkey_422():
    env = setup_env_and_flags()
    r = client.post("/v1/evaluate/bulk", json={
        "environment": env, "attributes": {}, "flags": ["f_off"]
    })
    assert r.status_code in (422, 400)

def test_bulk_large_list_performance_smoke():
    env = setup_env_and_flags()
    flags = ["f_off","f_on","f_rule"] * 5
    r = client.post("/v1/evaluate/bulk", json={
        "environment": env, "userKey": "u", "attributes": {"tier":"basic"}, "flags": flags
    })
    assert r.status_code == 200
    assert len(r.json()["results"]) == len(flags)

def test_bulk_different_attributes_affect_results():
    env = setup_env_and_flags()
    r1 = client.post("/v1/evaluate/bulk", json={
        "environment": env, "userKey": "u1", "attributes": {"tier": "pro"}, "flags": ["f_rule"]
    })
    r2 = client.post("/v1/evaluate/bulk", json={
        "environment": env, "userKey": "u2", "attributes": {"tier": "basic"}, "flags": ["f_rule"]
    })
    assert r1.status_code == 200 and r2.status_code == 200
    v1 = r1.json()["results"][0]["value"]
    v2 = r2.json()["results"][0]["value"]
    assert v1 != v2 or (v1 is True and v2 is False) or (v1 is False and v2 is True)

