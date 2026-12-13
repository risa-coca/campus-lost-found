"""物品接口测试：CRUD、分页、筛选、权限、输入校验。"""
from tests.conftest import make_item, make_user, client  # noqa: F401


def test_create_item(client):
    u = make_user("publisher")
    resp = client.post("/api/items", headers=u["headers"], json={
        "type": 0, "category": "电子产品", "title": "黑色耳机",
        "description": "索尼耳机，有划痕", "location": "图书馆",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["user_id"] == u["id"]
    assert body["status"] == 0


def test_create_item_requires_auth(client):
    resp = client.post("/api/items", json={"type": 0, "category": "x", "title": "y"})
    assert resp.status_code == 401


def test_create_item_rejects_bad_type(client):
    u = make_user("badtype")
    resp = client.post("/api/items", headers=u["headers"], json={
        "type": 9, "category": "x", "title": "y",
    })
    assert resp.status_code == 422


def test_create_item_sensitive_word_blocked(client):
    u = make_user("sensitive")
    resp = client.post("/api/items", headers=u["headers"], json={
        "type": 0, "category": "x", "title": "赌博机", "description": "test",
    })
    assert resp.status_code == 400


def test_create_item_contact_info_blocked(client):
    u = make_user("contact")
    resp = client.post("/api/items", headers=u["headers"], json={
        "type": 0, "category": "x", "title": "手机", "description": "联系我 13800138000",
    })
    assert resp.status_code == 400


def test_list_items_pagination_and_filter(client):
    u = make_user("lister")
    for i in range(5):
        make_item(u["id"], title=f"雨伞{i}", item_type=0)
    make_item(u["id"], title="找到的书", item_type=1)

    resp = client.get("/api/items", params={"page": 1, "page_size": 3, "type": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 5
    assert len(body["items"]) == 3

    resp2 = client.get("/api/items", params={"type": 1})
    assert resp2.json()["total"] == 1

    resp3 = client.get("/api/items", params={"keyword": "雨伞"})
    assert resp3.json()["total"] == 5


def test_list_items_rejects_invalid_type_status(client):
    assert client.get("/api/items", params={"type": 5}).status_code == 422
    assert client.get("/api/items", params={"status": 99}).status_code == 422


def test_like_wildcard_escaped(client):
    u = make_user("wildcard")
    make_item(u["id"], title="100%真品")
    make_item(u["id"], title="普通物品")
    resp = client.get("/api/items", params={"keyword": "%"})
    assert resp.json()["total"] == 1


def test_my_items_isolation(client):
    u1 = make_user("owner1")
    u2 = make_user("owner2")
    make_item(u1["id"], title="u1的东西")
    resp = client.get("/api/items/mine", headers=u2["headers"])
    assert resp.json()["total"] == 0
    resp1 = client.get("/api/items/mine", headers=u1["headers"])
    assert resp1.json()["total"] == 1


def test_get_item_public(client):
    u = make_user("getter")
    iid = make_item(u["id"])
    resp = client.get(f"/api/items/{iid}")
    assert resp.status_code == 200
    assert resp.json()["id"] == iid


def test_get_item_not_found(client):
    assert client.get("/api/items/999999").status_code == 404


def test_close_item_permission(client):
    owner = make_user("closeowner")
    other = make_user("closeother")
    iid = make_item(owner["id"])

    assert client.patch(f"/api/items/{iid}/close", headers=other["headers"]).status_code == 403
    ok = client.patch(f"/api/items/{iid}/close", headers=owner["headers"])
    assert ok.status_code == 200
    assert ok.json()["status"] == 3
    again = client.patch(f"/api/items/{iid}/close", headers=owner["headers"])
    assert again.status_code == 400


def test_admin_can_close_any_item(client):
    owner = make_user("admincloseowner")
    admin = make_user("admincloser", role="admin")
    iid = make_item(owner["id"])
    resp = client.patch(f"/api/items/{iid}/close", headers=admin["headers"])
    assert resp.status_code == 200
