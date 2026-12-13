import os
import sqlite3
import sys
from pathlib import Path

import pytest

# ---- 必须在导入 app 之前配置测试环境 ----
BACKEND_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BACKEND_DIR / "_test_runtime.db"

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB_PATH}"
os.environ["JWT_SECRET"] = "test-jwt-secret-for-pytest-only"
os.environ["JWT_EXPIRE_MINUTES"] = "60"
os.environ["WECHAT_MOCK"] = "true"
os.environ["ENABLE_EMBEDDING"] = "false"
os.environ["ZHIPU_API_KEY"] = "test-key"
os.environ["PUBLIC_BASE_URL"] = "http://127.0.0.1:8000"
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token, hash_password  # noqa: E402
from app.main import app  # noqa: E402
import app.api.items as items_api  # noqa: E402


# 屏蔽后台 AI 匹配管线，避免测试触发外部模型调用
async def _noop_pipeline(item, db):
    return None


items_api.run_matching_pipeline = _noop_pipeline


def _reset_db():
    """清空测试数据（不删除文件，避免触发环境的安全删除限制）。"""
    conn = sqlite3.connect(DB_PATH)
    for table in ("messages", "claims", "matches", "items", "users"):
        try:
            conn.execute(f"DELETE FROM {table}")
        except sqlite3.OperationalError:
            pass  # 表尚未建立
    conn.commit()
    conn.close()


@pytest.fixture()
def client():
    with TestClient(app) as c:  # lifespan 触发建表
        _reset_db()
        yield c
        _reset_db()


def make_user(username: str, role: str = "user", password: str = "Test@12345") -> dict:
    """直接在测试库创建用户，返回 id 与可用的 Bearer token。"""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        "INSERT INTO users (openid, nickname, role, username, password_hash) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            f"mock_{username}",
            username,
            role,
            username,
            hash_password(password),
        ),
    )
    uid = cur.lastrowid
    conn.commit()
    conn.close()
    return {"id": uid, "username": username, "password": password,
            "token": create_access_token(uid),
            "headers": {"Authorization": f"Bearer {create_access_token(uid)}"}}


def make_item(
    user_id: int,
    title: str = "黑色雨伞",
    description: str = "折叠伞，黑色，有明显划痕",
    item_type: int = 0,
    category: str = "其他",
    status: int = 0,
) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        "INSERT INTO items (user_id, type, category, title, description, location, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, item_type, category, title, description, "图书馆", status),
    )
    iid = cur.lastrowid
    conn.commit()
    conn.close()
    return iid


def make_claim(item_id: int, claimant_id: int, status: int = 0) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        "INSERT INTO claims (item_id, claimant_id, answers, status) VALUES (?, ?, ?, ?)",
        (item_id, claimant_id, "伞柄有蓝色贴纸", status),
    )
    cid = cur.lastrowid
    conn.commit()
    conn.close()
    return cid
