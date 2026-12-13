import os

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.item import Item

# 延迟加载，避免未安装/未缓存模型时整个后端无法启动
_embedder = None
_EMBEDDING_FAILED = False


def get_embedder():
    global _embedder, _EMBEDDING_FAILED
    if _embedder is not None:
        return _embedder
    if _EMBEDDING_FAILED or not settings.ENABLE_EMBEDDING:
        return None
    try:
        from sentence_transformers import SentenceTransformer

        _embedder = SentenceTransformer("BAAI/bge-small-zh-v1.5")
        return _embedder
    except Exception:
        _EMBEDDING_FAILED = True
        return None


async def find_candidates(db: AsyncSession, new_item: Item) -> list[tuple[Item, float]]:
    """找出最相似的候选物品；模型不可用时返回空列表。"""
    embedder = get_embedder()
    if embedder is None:
        return []

    query_text = f"{new_item.title} {new_item.description}"
    query_vec = embedder.encode(query_text, normalize_embeddings=True)

    opposite_type = 1 if new_item.type == 0 else 0
    result = await db.execute(
        select(Item).where(
            Item.type == opposite_type,
            Item.status == 0,
            Item.id != new_item.id,
        )
    )
    candidates = result.scalars().all()
    if not candidates:
        return []

    scored = []
    for c in candidates:
        c_vec = embedder.encode(f"{c.title} {c.description}", normalize_embeddings=True)
        scored.append((c, float(np.dot(query_vec, c_vec))))

    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:5]
