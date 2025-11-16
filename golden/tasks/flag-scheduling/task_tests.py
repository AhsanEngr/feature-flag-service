import os
import uuid
from datetime import datetime, timedelta
from fastapi.testclient import TestClient

os.environ["FLAG_DB_PATH"] = f"test_flags_{uuid.uuid4().hex}.sqlite"

from app.main import app  # noqa: E402

client = TestClient(app)

def setup_env_flag():
    env = "dev"
    client.post("/v1/environments", json={"key": env, "name": "Development"})
    client.post("/v1/flags", json={"environment": env, "key": "sched", "name": "S", "enabled": True, "default_value": False})
    return env

def test_before_start_returns_default():
    env = setup_env_flag()
    start = (datetime.utcnow() + timedelta(hours=1)).isoformat()
    client.patch(f"/v1/flags/{env}/sched", json={"start_at": start})
    r = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r.status_code == 200 and r.json()["reason"] == "scheduled_window_inactive" and r.json()["value"] is False

def test_at_start_inclusive_active():
    env = setup_env_flag()
    start = datetime.utcnow().isoformat()
    client.patch(f"/v1/flags/{env}/sched", json={"start_at": start})
    r = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r.status_code == 200 and r.json()["reason"] in ("default","rule_match")  # active path

def test_before_end_active_and_at_end_inactive():
    env = setup_env_flag()
    end = (datetime.utcnow() + timedelta(seconds=1)).isoformat()
    client.patch(f"/v1/flags/{env}/sched", json={"end_at": end})
    r1 = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r1.status_code == 200 and r1.json()["reason"] in ("default","rule_match")
    # wait boundary by setting end to now then evaluate
    end_now = datetime.utcnow().isoformat()
    client.patch(f"/v1/flags/{env}/sched", json={"end_at": end_now})
    r2 = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r2.status_code == 200 and r2.json()["reason"] == "scheduled_window_inactive"

def test_end_in_past_disables():
    env = setup_env_flag()
    end = (datetime.utcnow() - timedelta(days=1)).isoformat()
    client.patch(f"/v1/flags/{env}/sched", json={"end_at": end})
    r = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r.status_code == 200 and r.json()["reason"] == "scheduled_window_inactive"

def test_clear_schedule_restores_behavior():
    env = setup_env_flag()
    end = (datetime.utcnow() - timedelta(days=1)).isoformat()
    client.patch(f"/v1/flags/{env}/sched", json={"end_at": end})
    r1 = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r1.json()["reason"] == "scheduled_window_inactive"
    client.patch(f"/v1/flags/{env}/sched", json={"start_at": None, "end_at": None})
    r2 = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r2.json()["reason"] in ("default","rule_match")

def test_start_and_end_window_both_set():
    env = setup_env_flag()
    start = datetime.utcnow().isoformat()
    end = (datetime.utcnow() + timedelta(minutes=5)).isoformat()
    client.patch(f"/v1/flags/{env}/sched", json={"start_at": start, "end_at": end})
    r = client.post("/v1/evaluate", json={"environment": env, "flag": "sched", "userKey": "u", "attributes": {}})
    assert r.status_code == 200 and r.json()["reason"] in ("default","rule_match")

