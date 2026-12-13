from tests.conftest import make_user


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_db_ready(client):
    u = make_user("smoke_user")
    resp = client.get("/api/items/mine", headers=u["headers"])
    assert resp.status_code == 200
    assert resp.json()["total"] == 0
