"""消息接口测试：校验、未读数、序列化、越权隔离。"""
from tests.conftest import make_item, make_user, client  # noqa: F401


def _pair():
    a = make_user("msga")
    b = make_user("msgb")
    iid = make_item(a["id"])
    return a, b, iid


def test_send_message_success(client):
    a, b, iid = _pair()
    resp = client.post("/api/messages", headers=a["headers"], json={
        "receiver_id": b["id"], "item_id": iid, "content": "你好，我捡到了"
    })
    assert resp.status_code == 200


def test_send_message_validation(client):
    a, b, iid = _pair()
    assert client.post("/api/messages", headers=a["headers"], json={
        "receiver_id": a["id"], "item_id": iid, "content": "x"
    }).status_code == 400  # 不能给自己发
    assert client.post("/api/messages", headers=a["headers"], json={
        "receiver_id": 999999, "item_id": iid, "content": "x"
    }).status_code == 400  # 接收人不存在
    assert client.post("/api/messages", headers=a["headers"], json={
        "receiver_id": b["id"], "item_id": 999999, "content": "x"
    }).status_code == 400  # 物品不存在
    assert client.post("/api/messages", headers=a["headers"], json={
        "receiver_id": b["id"], "item_id": iid, "content": ""
    }).status_code == 422  # 空内容


def test_history_marks_read_and_serializes(client):
    a, b, iid = _pair()
    client.post("/api/messages", headers=b["headers"], json={
        "receiver_id": a["id"], "item_id": iid, "content": "在图书馆捡到"
    })

    total = client.get("/api/messages/unread_total", headers=a["headers"])
    assert total.json()["count"] == 1

    hist = client.get("/api/messages/history", headers=a["headers"], params={
        "receiver_id": b["id"], "item_id": iid
    })
    assert hist.status_code == 200
    assert len(hist.json()) == 1
    assert "_sa_instance_state" not in hist.json()[0]

    # 读取后应标记为已读
    assert client.get("/api/messages/unread_total", headers=a["headers"]).json()["count"] == 0


def test_history_isolation(client):
    a, b, iid = _pair()
    c = make_user("msgc")
    client.post("/api/messages", headers=a["headers"], json={
        "receiver_id": b["id"], "item_id": iid, "content": "私密消息"
    })
    hist = client.get("/api/messages/history", headers=c["headers"], params={
        "receiver_id": b["id"], "item_id": iid
    })
    assert hist.json() == []


def test_conversations_no_sa_state(client):
    a, b, iid = _pair()
    client.post("/api/messages", headers=a["headers"], json={
        "receiver_id": b["id"], "item_id": iid, "content": "hi"
    })
    convs = client.get("/api/messages/conversations", headers=b["headers"])
    assert convs.status_code == 200
    assert len(convs.json()) == 1
    assert convs.json()[0]["unread_count"] == 1
