from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, and_, update, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user
from app.models.item import Message, Item
from app.models.user import User

router = APIRouter(prefix="/messages", tags=["messages"])


def _clean(obj) -> dict:
    return {k: v for k, v in obj.__dict__.items() if not k.startswith("_sa")}


class MessageCreate(BaseModel):
    receiver_id: int = Field(gt=0)
    item_id: int = Field(gt=0)
    content: str = Field(min_length=1, max_length=500)


@router.post("")
async def send_message(
    payload: MessageCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.receiver_id == current_user.id:
        raise HTTPException(status_code=400, detail="不能给自己发送消息")
    receiver = await db.get(User, payload.receiver_id)
    if not receiver:
        raise HTTPException(status_code=400, detail="接收用户不存在")
    item = await db.get(Item, payload.item_id)
    if not item:
        raise HTTPException(status_code=400, detail="关联物品不存在")

    msg = Message(
        sender_id=current_user.id,
        receiver_id=payload.receiver_id,
        item_id=payload.item_id,
        content=payload.content.strip(),
    )
    db.add(msg)
    await db.commit()
    return {"message": "发送成功"}


@router.get("/history")
async def get_history(
    receiver_id: int,
    item_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 把对方发给我的消息标记为已读
    await db.execute(
        update(Message)
        .where(
            Message.item_id == item_id,
            Message.sender_id == receiver_id,
            Message.receiver_id == current_user.id,
            Message.is_read == 0,
        )
        .values(is_read=1)
    )
    await db.commit()

    result = await db.execute(
        select(Message).where(
            Message.item_id == item_id,
            or_(
                and_(
                    Message.sender_id == current_user.id,
                    Message.receiver_id == receiver_id,
                ),
                and_(
                    Message.sender_id == receiver_id,
                    Message.receiver_id == current_user.id,
                ),
            ),
        ).order_by(Message.created_at.asc())
    )
    return [_clean(m) for m in result.scalars().all()]


@router.get("/conversations")
async def get_conversations(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Message)
        .where(
            or_(
                Message.sender_id == current_user.id,
                Message.receiver_id == current_user.id,
            )
        )
        .order_by(Message.created_at.desc())
    )
    msgs = result.scalars().all()

    convs = {}
    for m in msgs:
        other_id = m.receiver_id if m.sender_id == current_user.id else m.sender_id
        key = f"{other_id}_{m.item_id}"
        if key in convs:
            continue

        user = await db.get(User, other_id)
        item = await db.get(Item, m.item_id)

        unread_result = await db.execute(
            select(func.count())
            .select_from(Message)
            .where(
                Message.item_id == m.item_id,
                Message.sender_id == other_id,
                Message.receiver_id == current_user.id,
                Message.is_read == 0,
            )
        )
        unread_count = unread_result.scalar() or 0

        convs[key] = {
            "other_id": other_id,
            "other_name": (user.nickname if user and user.nickname else "校园用户"),
            "avatar_url": user.avatar_url if user else None,
            "item_id": m.item_id,
            "item_title": item.title if item else "未知物品",
            "last_msg": m.content,
            "time": m.created_at,
            "unread_count": unread_count,
        }
    return list(convs.values())


@router.get("/unread_total")
async def get_unread_total(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(func.count())
        .select_from(Message)
        .where(Message.receiver_id == current_user.id, Message.is_read == 0)
    )
    return {"count": result.scalar() or 0}
