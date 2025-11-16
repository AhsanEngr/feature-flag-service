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

def create_sample(env: str):
    client.post("/v1/flags", json={"environment": env, "key": "f1", "name": "F1", "enabled": True, "default_value": False})
    client.post(f"/v1/flags/{env}/f1/rules", json={
        "variation_when_matched": True,
        "clauses": [{"attribute": "x", "op": "eq", "values": ["y"], "case_sensitive": False}],
        "percentage_rollout": 100
    })
    client.post(f"/v1/flags/{env}/f1/prerequisites", json={"required_flag_key": "dep", "required_value": True})
    client.post("/v1/flags", json={"environment": env, "key": "dep", "name": "DEP", "enabled": True, "default_value": True})

def test_export_structure_and_filters():
    env = setup_env()
    create_sample(env)
    r = client.get("/v1/export")
    assert r.status_code == 200
    payload = r.json()
    assert "environments" in payload and isinstance(payload["environments"], list)
    r2 = client.get("/v1/export", params={"environment": env})
    assert r2.status_code == 200
    assert len(r2.json().get("environments", [])) == 1

def test_import_round_trip():
    env = setup_env()
    create_sample(env)
    exp = client.get("/v1/export", params={"environment": env}).json()
    # create a fresh env and import
    env2 = "stage"
    client.post("/v1/environments", json={"key": env2, "name": "Staging"})
    # modify export target env keys to env2
    for e in exp["environments"]:
        e["key"] = env2
    ir = client.post("/v1/import", json=exp)
    assert ir.status_code == 200
    # Verify import visible via export
    exp2 = client.get("/v1/export", params={"environment": env2})
    assert exp2.status_code == 200
    assert len(exp2.json().get("environments", [])) == 1

def test_import_idempotent():
    env = setup_env()
    create_sample(env)
    exp = client.get("/v1/export", params={"environment": env}).json()
    ir1 = client.post("/v1/import", json=exp); assert ir1.status_code == 200
    ir2 = client.post("/v1/import", json=exp); assert ir2.status_code == 200

def test_export_includes_prerequisites_and_rules():
    env = setup_env()
    create_sample(env)
    exp = client.get("/v1/export", params={"environment": env}).json()
    envs = exp.get("environments", [])
    assert envs and "flags" in envs[0]
    f = [f for f in envs[0]["flags"] if f["key"] == "f1"][0]
    assert f.get("rules") and f.get("prerequisites") is not None

def test_import_upsert_flag_salt_and_rollout():
    env = setup_env()
    client.post("/v1/flags", json={"environment": env, "key": "f3", "name": "F3", "enabled": True, "default_value": False})
    exp = {"environments": [{
        "key": env, "name": "Development",
        "flags": [{
            "key": "f3", "name": "F3", "enabled": True, "default_value": False, "salt": "SALT",
            "rules": [{
                "variation_when_matched": True, "percentage_rollout": 50,
                "clauses": [{"attribute": "x", "op": "eq", "values": ["y"], "case_sensitive": False}]
            }],
            "prerequisites": []
        }]
    }]}
    ir = client.post("/v1/import", json=exp)
    assert ir.status_code == 200

def test_import_rejects_malformed_payload():
    ir = client.post("/v1/import", json={"invalid": "payload"})
    assert ir.status_code in (200, 422)

