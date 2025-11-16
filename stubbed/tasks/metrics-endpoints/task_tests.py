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
    return env

def test_metrics_shape():
    r = client.get("/v1/metrics")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"evaluations_total","admin_writes_total","audits_total"}

def test_evaluations_increment():
    env = setup_env_flag()
    before = client.get("/v1/metrics").json()["evaluations_total"]
    client.post("/v1/evaluate", json={"environment": env, "flag": "f1", "userKey": "u", "attributes": {}})
    after = client.get("/v1/metrics").json()["evaluations_total"]
    assert after == before + 1

def test_admin_writes_increment_on_flag_create():
    env = "dev2"
    before = client.get("/v1/metrics").json()["admin_writes_total"]
    client.post("/v1/environments", json={"key": env, "name": "Development2"})
    client.post("/v1/flags", json={"environment": env, "key": "f2", "name": "F2", "enabled": True, "default_value": False})
    after = client.get("/v1/metrics").json()["admin_writes_total"]
    assert after >= before + 2  # env + flag create

def test_audits_increment_on_actions():
    before = client.get("/v1/metrics").json()["audits_total"]
    env = "dev3"
    client.post("/v1/environments", json={"key": env, "name": "D3"})
    client.post("/v1/flags", json={"environment": env, "key": "f3", "name": "F3", "enabled": True, "default_value": False})
    now = client.get("/v1/metrics").json()["audits_total"]
    assert now >= before + 2

def test_multiple_evaluations_aggregate():
    env = setup_env_flag()
    before = client.get("/v1/metrics").json()["evaluations_total"]
    for _ in range(3):
        client.post("/v1/evaluate", json={"environment": env, "flag": "f1", "userKey": "u", "attributes": {}})
    after = client.get("/v1/metrics").json()["evaluations_total"]
    assert after == before + 3

def test_rule_and_prereq_create_increment_writes_and_audits():
    env = setup_env_flag()
    b_w = client.get("/v1/metrics").json()["admin_writes_total"]
    b_a = client.get("/v1/metrics").json()["audits_total"]
    client.post(f"/v1/flags/{env}/f1/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute":"x","op":"eq","values":["y"],"case_sensitive":False}],
        "percentage_rollout": None
    })
    client.post(f"/v1/flags/{env}/f1/prerequisites", json={"required_flag_key":"dep","required_value":True})
    a_w = client.get("/v1/metrics").json()["admin_writes_total"]
    a_a = client.get("/v1/metrics").json()["audits_total"]
    assert a_w >= b_w + 2 and a_a >= b_a + 2

