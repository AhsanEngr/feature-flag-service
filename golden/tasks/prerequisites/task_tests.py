import os
import uuid
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def create_flag(env_key: str, key: str, enabled: bool = True, default_value: bool = False):
    r = client.post("/v1/flags", json={
        "environment": env_key, "key": key, "name": key, "enabled": enabled, "default_value": default_value
    })
    assert r.status_code == 200

def setup_env():
    env_key = "dev"
    client.post("/v1/environments", json={"key": env_key, "name": "Development"})
    return env_key

def add_true_rule(env_key: str, flag_key: str):
    r = client.post(f"/v1/flags/{env_key}/{flag_key}/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute": "x", "op": "eq", "values": ["y"], "case_sensitive": False}]
    })
    assert r.status_code == 200

def test_prerequisite_chain_success():
    env = setup_env()
    create_flag(env, "c", True, False)
    create_flag(env, "b", True, False)
    create_flag(env, "a", True, False)

    add_true_rule(env, "c")
    add_true_rule(env, "b")

    # b depends on c==true
    r = client.post(f"/v1/flags/{env}/b/prerequisites", json={"required_flag_key": "c", "required_value": True})
    assert r.status_code == 200
    # a depends on b==true
    r = client.post(f"/v1/flags/{env}/a/prerequisites", json={"required_flag_key": "b", "required_value": True})
    assert r.status_code in (200, 409)

    ev = client.post("/v1/evaluate", json={
        "environment": env, "flag": "a", "userKey": "u1", "attributes": {"x": "y"}
    })
    assert ev.status_code == 200
    assert ev.json()["reason"] != "prerequisite_not_met"

def test_prerequisite_unmet_defaults():
    env = setup_env()
    create_flag(env, "base", True, False)
    create_flag(env, "top", True, False)
    # base never matches
    # top depends on base==true
    r = client.post(f"/v1/flags/{env}/top/prerequisites", json={"required_flag_key": "base", "required_value": True})
    assert r.status_code == 200
    ev = client.post("/v1/evaluate", json={
        "environment": env, "flag": "top", "userKey": "u2", "attributes": {}
    })
    assert ev.status_code == 200
    assert ev.json()["reason"] == "prerequisite_not_met"

def test_prerequisite_required_false_success():
    env = setup_env()
    create_flag(env, "dep", True, False)  # default false
    create_flag(env, "main", True, False)
    # Require dep == false (met because dep evaluates to false by default)
    r = client.post(f"/v1/flags/{env}/main/prerequisites", json={"required_flag_key": "dep", "required_value": False})
    assert r.status_code in (200, 409)
    # Add a simple true rule on main
    add_true_rule(env, "main")
    ev = client.post("/v1/evaluate", json={
        "environment": env, "flag": "main", "userKey": "u6", "attributes": {"x": "y"}
    })
    assert ev.status_code == 200
    assert ev.json()["reason"] != "prerequisite_not_met"

def test_multiple_prerequisites_all_met_success():
    env = setup_env()
    create_flag(env, "p1", True, False)
    create_flag(env, "p2", True, False)
    create_flag(env, "main2", True, False)
    add_true_rule(env, "p1")
    add_true_rule(env, "p2")
    r = client.post(f"/v1/flags/{env}/main2/prerequisites", json={"required_flag_key": "p1", "required_value": True}); assert r.status_code in (200, 409)
    r = client.post(f"/v1/flags/{env}/main2/prerequisites", json={"required_flag_key": "p2", "required_value": True}); assert r.status_code in (200, 409)
    add_true_rule(env, "main2")
    ev = client.post("/v1/evaluate", json={
        "environment": env, "flag": "main2", "userKey": "u7", "attributes": {"x": "y"}
    })
    assert ev.status_code == 200
    assert ev.json()["reason"] != "prerequisite_not_met"



