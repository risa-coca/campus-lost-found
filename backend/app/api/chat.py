import asyncio

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.retriever import get_embedder
from app.core.vision import analyze_image_with_glm
from app.models.item import Item

router = APIRouter(prefix="/chat", tags=["chat"])

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
OLLAMA_MODEL = "qwen2.5:1.5b"


class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    image_url: str | None = None


async def _generate_reply(prompt: str) -> str:
    """异步调用本地文本模型，失败时返回友好提示。"""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                OLLAMA_URL,
                json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
            )
            resp.raise_for_status()
            return resp.json().get("response", "抱歉，我暂时离线了。").strip()
    except Exception:
        return "抱歉，AI 文本生成服务暂时无法连接。"


@router.post("")
async def chat_assistant(payload: ChatRequest, db: AsyncSession = Depends(get_db)):
    search_query = payload.query.strip()

    # 1. 图片识别（同步 SDK 调用放到线程中，避免阻塞事件循环）
    if payload.image_url:
        image_description = await asyncio.to_thread(
            analyze_image_with_glm, payload.image_url
        )
        if image_description:
            search_query = (
                f"用户上传了物品图片，AI识别描述为：{image_description}。"
                f"用户原话：{payload.query}"
            )
        else:
            return {
                "reply": "抱歉，图片识别服务暂时不可用，请尝试用文字描述您丢失的物品。",
                "matches": [],
            }

    # 2. 向量检索；模型不可用时返回空匹配
    embedder = get_embedder()
    top_items: list[Item] = []
    if embedder is not None:
        query_vec = embedder.encode(search_query, normalize_embeddings=True)
        result = await db.execute(
            select(Item)
            .where(Item.status == 0)
            .order_by(Item.created_at.desc())
            .limit(100)
        )
        items = result.scalars().all()

        scored = []
        for i in items:
            i_vec = embedder.encode(f"{i.title} {i.description}", normalize_embeddings=True)
            scored.append((i, float(query_vec @ i_vec)))
        scored.sort(key=lambda x: x[1], reverse=True)
        top_items = [i for i, s in scored[:3] if s > 0.5]

    context = "\n".join(
        f"物品：{i.title}，描述：{i.description}，地点：{i.location}" for i in top_items
    ) or "没有找到高度相关的记录。"

    prompt = f"""
你是校园失物招领助手。用户的搜索意图是：{search_query}
以下是数据库中可能相关的记录：
{context}

请根据上述记录，用一两句简短的话回答用户。如果匹配，直接告诉他找到了什么线索；如果不匹配，直接说没找到。不要编造物品细节，不要发散。
"""
    reply = await _generate_reply(prompt)

    match_items = [
        {
            "id": i.id,
            "title": i.title,
            "description": i.description,
            "location": i.location,
            "image_url": i.image_url,
            "type": i.type,
        }
        for i in top_items
    ]
    return {"reply": reply, "matches": match_items}
