import asyncio

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.llm import extract_item_attributes
from app.core.notify import send_subscribe_message
from app.core.retriever import find_candidates
from app.models.item import Item, Match
from app.models.user import User

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
OLLAMA_MODEL = "qwen2.5:1.5b"


def _extract_attributes(title: str, description: str) -> dict:
    return extract_item_attributes(title, description)


async def _explain_match(item: Item, candidate: Item) -> str:
    prompt = f"""
系统发现两条可能匹配的记录。
寻物：{item.title} - {item.description}
招领：{candidate.title} - {candidate.description}
请用一句话向用户解释为什么它们可能是同一个东西（比如颜色、地点、独特标记相同）。
"""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                OLLAMA_URL,
                json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
            )
            resp.raise_for_status()
            return resp.json().get("response", "特征相似，建议核实。").strip()
    except Exception:
        return "特征描述高度相似，建议进一步核实。"


async def run_matching_pipeline(item: Item, db: AsyncSession):
    """异步执行匹配管线。"""
    # 1. 属性抽取（同步 SDK 放到线程，避免阻塞事件循环）
    await asyncio.to_thread(_extract_attributes, item.title, item.description)

    # 2. 混合召回
    candidates = await find_candidates(db, item)

    # 3. 生成解释并入库
    for candidate, score in candidates:
        if score < 0.6:
            continue

        explanation = await _explain_match(item, candidate)

        lost_id = item.id if item.type == 0 else candidate.id
        found_id = item.id if item.type == 1 else candidate.id

        existing = await db.execute(
            select(Match).where(
                Match.lost_item_id == lost_id, Match.found_item_id == found_id
            )
        )
        if existing.scalar_one_or_none():
            continue

        db.add(
            Match(
                lost_item_id=lost_id,
                found_item_id=found_id,
                score=round(score * 100, 2),
                explanation=explanation,
            )
        )

        # 通知匹配记录的发布者（去重后才有意义）
        target_user = await db.get(User, candidate.user_id)
        if target_user and target_user.openid and settings.WECHAT_TEMPLATE_MATCH:
            await send_subscribe_message(
                openid=target_user.openid,
                template_id=settings.WECHAT_TEMPLATE_MATCH,
                data={
                    "thing1": {"value": item.title[:20]},
                    "phrase2": {"value": "系统发现匹配线索"},
                    "time3": {"value": "刚刚"},
                },
                page=f"pages/detail/detail?id={item.id}",
            )

    await db.commit()
