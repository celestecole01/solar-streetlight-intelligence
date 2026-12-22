from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_capabilities_lists_core_packages():
    names = {c["name"] for c in client.get("/api/v1/system/capabilities").json()["capabilities"]}
    assert {"fastapi", "sqlalchemy", "sqlite"} <= names
