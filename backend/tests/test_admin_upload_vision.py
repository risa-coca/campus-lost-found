"""管理后台权限、上传校验、路径遍历防护测试。"""
import sqlite3

from tests.conftest import make_item, make_user, client, DB_PATH  # noqa: F401
from app.core.vision import analyze_image_with_glm
from app.config import settings


# ---------- 管理后台 ----------
def test_admin_routes_require_admin(client):
    u = make_user("notadmin")
    for path in ("/api/admin/dashboard", "/api/admin/items", "/api/admin/claims"):
        assert client.get(path, headers=u["headers"]).status_code == 403


def test_admin_dashboard_and_lists(client):
    admin = make_user("theadmin", role="admin")
    owner = make_user("itemowner")
    claimer = make_user("claimant")
    iid = make_item(owner["id"], item_type=1)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO claims (item_id, claimant_id, answers, status) VALUES (?,?,?,0)",
        (iid, claimer["id"], "特征"),
    )
    conn.commit()
    conn.close()

    dash = client.get("/api/admin/dashboard", headers=admin["headers"])
    assert dash.status_code == 200
    assert dash.json()["pending_claims"] == 1

    items = client.get("/api/admin/items", headers=admin["headers"])
    assert items.status_code == 200
    assert "_sa_instance_state" not in items.json()[0]

    claims = client.get("/api/admin/claims", headers=admin["headers"])
    assert claims.status_code == 200
    assert "_sa_instance_state" not in claims.json()[0]["claim"]


# ---------- 上传 ----------
def test_upload_requires_auth(client):
    assert client.post("/api/upload").status_code == 401


def test_upload_rejects_bad_extension(client):
    u = make_user("uploader")
    resp = client.post(
        "/api/upload",
        headers=u["headers"],
        files={"file": ("evil.exe", b"MZ\x00\x00", "application/octet-stream")},
    )
    assert resp.status_code == 400


def test_upload_rejects_empty(client):
    u = make_user("uploader2")
    resp = client.post(
        "/api/upload",
        headers=u["headers"],
        files={"file": ("a.png", b"", "image/png")},
    )
    assert resp.status_code == 400


def test_upload_rejects_oversize(client):
    u = make_user("uploader3")
    big = b"x" * (settings.MAX_UPLOAD_BYTES + 10)
    resp = client.post(
        "/api/upload",
        headers=u["headers"],
        files={"file": ("big.png", big, "image/png")},
    )
    assert resp.status_code == 400


def test_upload_success(client):
    u = make_user("uploader4")
    resp = client.post(
        "/api/upload",
        headers=u["headers"],
        files={"file": ("photo.png", b"\x89PNG\r\n\x1a\n" + b"fake-data", "image/png")},
    )
    assert resp.status_code == 200
    assert resp.json()["url"].startswith(settings.PUBLIC_BASE_URL + "/static/uploads/")


# ---------- 路径遍历防护 ----------
def test_vision_rejects_path_traversal():
    """恶意 URL 不得读取 uploads 目录之外的文件。"""
    malicious = (
        settings.PUBLIC_BASE_URL.rstrip("/")
        + "/static/uploads/../../../../../../etc/passwd"
    )
    assert analyze_image_with_glm(malicious) is None

    # 指向项目内 .env（存在）也不能被读取
    malicious2 = settings.PUBLIC_BASE_URL.rstrip("/") + "/static/uploads/../.env"
    assert analyze_image_with_glm(malicious2) is None


def test_vision_rejects_foreign_host():
    assert analyze_image_with_glm("http://evil.example.com/static/uploads/x.png") is None
