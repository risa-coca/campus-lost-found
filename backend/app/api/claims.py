from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user
from app.core.sensitive import check_text_safety
from app.models.item import Item, Claim
from app.models.user import User

router = APIRouter(prefix="/claims", tags=["claims"])


def _clean(obj) -> dict:
    """将 ORM 对象转为可 JSON 序列化的字典，剔除内部状态。"""
    return {k: v for k, v in obj.__dict__.items() if not k.startswith("_sa")}


class ClaimCreate(BaseModel):
    item_id: int = Field(gt=0)
    answers: str = Field(min_length=1, max_length=500)


@router.post("")
async def create_claim(
    payload: ClaimCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = await db.get(Item, payload.item_id)
    if not item or item.type != 1:
        raise HTTPException(status_code=400, detail="只能对招领物品发起认领")
    if item.status != 0:
        raise HTTPException(status_code=400, detail="该物品已不在待认领状态")
    if item.user_id == current_user.id:
        raise HTTPException(status_code=400, detail="不能认领自己发布的物品")

    # 同一用户不能对同一物品重复提交认领
    dup = await db.execute(
        select(Claim).where(
            Claim.item_id == payload.item_id,
            Claim.claimant_id == current_user.id,
            Claim.status.in_([0, 1, 3]),
        )
    )
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="您已提交过认领申请")

    check_text_safety(payload.answers)

    claim = Claim(
        item_id=payload.item_id,
        claimant_id=current_user.id,
        answers=payload.answers.strip(),
    )
    db.add(claim)
    await db.commit()
    return {"message": "认领申请已提交，等待拾主审核"}


@router.get("/sent")
async def my_sent_claims(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Claim, Item)
        .join(Item, Claim.item_id == Item.id)
        .where(Claim.claimant_id == current_user.id)
        .order_by(Claim.created_at.desc())
    )
    return [{"claim": _clean(c), "item": _clean(i)} for c, i in result.all()]


@router.get("/received")
async def my_received_claims(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Claim, Item, User)
        .join(Item, Claim.item_id == Item.id)
        .join(User, Claim.claimant_id == User.id)
        .where(Item.user_id == current_user.id)
        .order_by(Claim.created_at.desc())
    )
    return [
        {"claim": _clean(c), "item": _clean(i), "user": _clean(u)}
        for c, i, u in result.all()
    ]


async def _get_claim_and_item(claim_id: int, db: AsyncSession) -> tuple[Claim, Item]:
    claim = await db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=404, detail="认领记录不存在")
    item = await db.get(Item, claim.item_id)
    if not item:
        raise HTTPException(status_code=404, detail="关联物品不存在")
    return claim, item


@router.post("/{claim_id}/approve")
async def approve_claim(
    claim_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    claim, item = await _get_claim_and_item(claim_id, db)
    if item.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="无权操作")
    if claim.status != 0:
        raise HTTPException(status_code=400, detail="该认领申请已处理，不能重复操作")
    if item.status != 0:
        raise HTTPException(status_code=400, detail="物品状态不允许该操作")

    claim.status = 1
    await db.commit()
    return {"message": "已同意认领"}


@router.post("/{claim_id}/reject")
async def reject_claim(
    claim_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    claim, item = await _get_claim_and_item(claim_id, db)
    if item.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="无权操作")
    if claim.status != 0:
        raise HTTPException(status_code=400, detail="该认领申请已处理，不能重复操作")

    claim.status = 2
    await db.commit()
    return {"message": "已拒绝认领"}


@router.post("/{claim_id}/complete")
async def complete_claim(
    claim_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    claim, item = await _get_claim_and_item(claim_id, db)
    if current_user.id not in (claim.claimant_id, item.user_id):
        raise HTTPException(status_code=403, detail="无权操作")
    # 关键修复：必须先经拾主同意才能完成交接，防止认领者绕过审核
    if claim.status != 1:
        raise HTTPException(status_code=400, detail="该认领尚未通过审核，不能完成交接")
    if item.status not in (0, 1):
        raise HTTPException(status_code=400, detail="物品状态不允许该操作")

    claim.status = 3
    item.status = 2
    await db.commit()
    return {"message": "交接完成"}
