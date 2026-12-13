"""认领流程测试：状态机、越权、判空、重复提交、序列化。"""
from tests.conftest import make_claim, make_item, make_user, client  # noqa: F401


def _found_item(owner_id):
    return make_item(owner_id, title="捡到的钱包", item_type=1)


def test_create_claim_success(client):
    owner = make_user("claimowner")
    claimer = make_user("claimer")
    iid = _found_item(owner["id"])
    resp = client.post("/api/claims", headers=claimer["headers"], json={
        "item_id": iid, "answers": "钱包里有学生卡"
    })
    assert resp.status_code == 200


def test_cannot_claim_own_item(client):
    owner = make_user("selfclaim")
    iid = _found_item(owner["id"])
    resp = client.post("/api/claims", headers=owner["headers"], json={
        "item_id": iid, "answers": "特征"
    })
    assert resp.status_code == 400


def test_cannot_claim_lost_item(client):
    owner = make_user("lostowner")
    claimer = make_user("lostclaimer")
    iid = make_item(owner["id"], item_type=0)
    resp = client.post("/api/claims", headers=claimer["headers"], json={
        "item_id": iid, "answers": "特征"
    })
    assert resp.status_code == 400


def test_cannot_claim_nonexistent_item(client):
    claimer = make_user("noitemclaimer")
    resp = client.post("/api/claims", headers=claimer["headers"], json={
        "item_id": 999999, "answers": "特征"
    })
    assert resp.status_code == 400


def test_cannot_claim_closed_or_returned_item(client):
    owner = make_user("closedowner")
    claimer = make_user("closedclaimer")
    iid = _found_item(owner["id"])
    # 直接把物品改成已归还
    import sqlite3
    from tests.conftest import DB_PATH
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE items SET status=2 WHERE id=?", (iid,))
    conn.commit()
    conn.close()
    resp = client.post("/api/claims", headers=claimer["headers"], json={
        "item_id": iid, "answers": "特征"
    })
    assert resp.status_code == 400


def test_duplicate_claim_blocked(client):
    owner = make_user("dupowner")
    claimer = make_user("dupclaimer")
    iid = _found_item(owner["id"])
    payload = {"item_id": iid, "answers": "特征"}
    assert client.post("/api/claims", headers=claimer["headers"], json=payload).status_code == 200
    assert client.post("/api/claims", headers=claimer["headers"], json=payload).status_code == 400


def test_claim_sent_and_received_serialization(client):
    owner = make_user("recvowner")
    claimer = make_user("sentclaimer")
    iid = _found_item(owner["id"])
    make_claim(iid, claimer["id"])

    sent = client.get("/api/claims/sent", headers=claimer["headers"])
    assert sent.status_code == 200
    assert len(sent.json()) == 1
    assert sent.json()[0]["item"]["title"] == "捡到的钱包"

    received = client.get("/api/claims/received", headers=owner["headers"])
    assert received.status_code == 200
    assert len(received.json()) == 1


def test_approve_permission(client):
    owner = make_user("approveowner")
    other = make_user("approveother")
    claimer = make_user("approveclaimer")
    iid = _found_item(owner["id"])
    cid = make_claim(iid, claimer["id"])

    assert client.post(f"/api/claims/{cid}/approve", headers=other["headers"]).status_code == 403
    assert client.post(f"/api/claims/{cid}/approve", headers=owner["headers"]).status_code == 200


def test_approve_nonexistent_claim_returns_404(client):
    owner = make_user("noclaimowner")
    resp = client.post("/api/claims/999999/approve", headers=owner["headers"])
    assert resp.status_code == 404


def test_complete_requires_approval(client):
    """核心 bug 回归：认领者不得在未被批准时直接 complete。"""
    owner = make_user("completeowner")
    claimer = make_user("completeclaimer")
    iid = _found_item(owner["id"])
    cid = make_claim(iid, claimer["id"])

    resp = client.post(f"/api/claims/{cid}/complete", headers=claimer["headers"])
    assert resp.status_code == 400
    assert "审核" in resp.json()["detail"]


def test_complete_after_approval(client):
    owner = make_user("okowner")
    claimer = make_user("okclaimer")
    iid = _found_item(owner["id"])
    cid = make_claim(iid, claimer["id"])

    assert client.post(f"/api/claims/{cid}/approve", headers=owner["headers"]).status_code == 200
    resp = client.post(f"/api/claims/{cid}/complete", headers=claimer["headers"])
    assert resp.status_code == 200

    import sqlite3
    from tests.conftest import DB_PATH
    conn = sqlite3.connect(DB_PATH)
    cstatus, istatus = conn.execute(
        "SELECT c.status, i.status FROM claims c JOIN items i ON i.id=c.item_id WHERE c.id=?",
        (cid,),
    ).fetchone()
    conn.close()
    assert cstatus == 3 and istatus == 2


def test_complete_permission(client):
    owner = make_user("permowner")
    claimer = make_user("permclaimer")
    stranger = make_user("permstranger")
    iid = _found_item(owner["id"])
    cid = make_claim(iid, claimer["id"], status=1)

    resp = client.post(f"/api/claims/{cid}/complete", headers=stranger["headers"])
    assert resp.status_code == 403


def test_reject_and_no_double_process(client):
    owner = make_user("rejectowner")
    claimer = make_user("rejectclaimer")
    iid = _found_item(owner["id"])
    cid = make_claim(iid, claimer["id"])

    assert client.post(f"/api/claims/{cid}/reject", headers=owner["headers"]).status_code == 200
    assert client.post(f"/api/claims/{cid}/approve", headers=owner["headers"]).status_code == 400


def test_admin_can_review(client):
    owner = make_user("adminrevowner")
    admin = make_user("adminreviewer", role="admin")
    claimer = make_user("adminrevclaimer")
    iid = _found_item(owner["id"])
    cid = make_claim(iid, claimer["id"])
    resp = client.post(f"/api/claims/{cid}/approve", headers=admin["headers"])
    assert resp.status_code == 200
