"""认证与授权测试：注册、登录、密码安全、越权。"""
import hashlib
import sqlite3

from tests.conftest import DB_PATH, make_user, client  # noqa: F401
from app.core.security import hash_password, verify_password, needs_rehash


def _set_password_hash(username: str, value: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE users SET password_hash=? WHERE username=?", (value, username)
    )
    conn.commit()
    conn.close()


# ---------- 密码哈希单元 ----------
def test_hash_format_and_verify():
    h = hash_password("S3cure@pass")
    assert h.startswith("pbkdf2_sha256$")
    assert h != "S3cure@pass"
    assert h != hashlib.sha256(b"S3cure@pass").hexdigest()
    assert verify_password("S3cure@pass", h)
    assert not verify_password("wrong", h)
    assert not needs_rehash(h)


def test_legacy_sha256_compatibility_and_rehash():
    legacy = hashlib.sha256(b"Legacy@123").hexdigest()
    assert verify_password("Legacy@123", legacy)
    assert needs_rehash(legacy)


def test_verify_none_and_malformed():
    assert not verify_password("x", None)
    assert not verify_password("x", "pbkdf2_sha256$garbage")
    assert needs_rehash(None)


# ---------- 注册 ----------
def test_register_success(client):
    resp = client.post("/api/auth/register", json={
        "username": "newuser", "password": "Abc@12345", "nickname": "新同学"
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["token"]
    assert body["user"]["nickname"] == "新同学"
    assert body["user"]["role"] == "user"


def test_register_duplicate(client):
    make_user("dupe")
    resp = client.post("/api/auth/register", json={
        "username": "dupe", "password": "Abc@12345", "nickname": "x"
    })
    assert resp.status_code == 400


def test_register_password_too_short(client):
    resp = client.post("/api/auth/register", json={
        "username": "shorty", "password": "123", "nickname": "x"
    })
    assert resp.status_code == 422


def test_register_username_whitespace_stripped(client):
    resp = client.post("/api/auth/register", json={
        "username": "  spaced  ", "password": "Abc@12345", "nickname": " x "
    })
    assert resp.status_code == 200
    assert resp.json()["user"]["nickname"] == "x"


# ---------- 登录 ----------
def test_account_login_success(client):
    u = make_user("loginuser", password="Myp@ss123")
    resp = client.post("/api/auth/account_login", json={
        "username": "loginuser", "password": "Myp@ss123"
    })
    assert resp.status_code == 200
    assert resp.json()["user"]["id"] == u["id"]


def test_account_login_wrong_password(client):
    make_user("loginwrong", password="Right@123")
    resp = client.post("/api/auth/account_login", json={
        "username": "loginwrong", "password": "Wrong@123"
    })
    assert resp.status_code == 400
    assert resp.json()["detail"] == "账号或密码错误"


def test_account_login_nonexistent_and_wrong_same_message(client):
    r1 = client.post("/api/auth/account_login", json={
        "username": "ghost", "password": "Whatever@1"
    })
    make_user("realuser", password="Real@1234")
    r2 = client.post("/api/auth/account_login", json={
        "username": "realuser", "password": "Wrong@123"
    })
    assert r1.json()["detail"] == r2.json()["detail"]


def test_legacy_hash_upgraded_on_login(client):
    u = make_user("legacyuser", password="Legacy@123")
    _set_password_hash("legacyuser", hashlib.sha256(b"Legacy@123").hexdigest())
    resp = client.post("/api/auth/account_login", json={
        "username": "legacyuser", "password": "Legacy@123"
    })
    assert resp.status_code == 200
    conn = sqlite3.connect(DB_PATH)
    stored = conn.execute(
        "SELECT password_hash FROM users WHERE id=?", (u["id"],)
    ).fetchone()[0]
    conn.close()
    assert stored.startswith("pbkdf2_sha256$")


def test_wx_login_mock(client):
    resp = client.post("/api/auth/login", json={"code": "fake-code"})
    assert resp.status_code == 200
    assert resp.json()["token"]


# ---------- 管理员登录 ----------
def test_admin_login_success(client):
    make_user("rootadmin", role="admin", password="Admin@123")
    resp = client.post("/api/auth/admin_login", json={
        "username": "rootadmin", "password": "Admin@123"
    })
    assert resp.status_code == 200
    assert resp.json()["user"]["role"] == "admin"


def test_admin_login_rejects_normal_user(client):
    make_user("plainuser", role="user", password="Plain@123")
    resp = client.post("/api/auth/admin_login", json={
        "username": "plainuser", "password": "Plain@123"
    })
    assert resp.status_code == 403


# ---------- JWT ----------
def test_protected_route_requires_token(client):
    assert client.get("/api/items/mine").status_code == 401


def test_malformed_token_rejected(client):
    resp = client.get("/api/items/mine", headers={"Authorization": "Bearer not.a.jwt"})
    assert resp.status_code == 401


def test_token_for_deleted_user_rejected(client):
    u = make_user("goner")
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM users WHERE id=?", (u["id"],))
    conn.commit()
    conn.close()
    resp = client.get("/api/items/mine", headers=u["headers"])
    assert resp.status_code == 401
