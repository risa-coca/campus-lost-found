from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user
from app.core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.core.wechat import code2session
from app.models.user import User

from app.schemas.user import LoginRequest, LoginResponse, UserOut, UserUpdate

router = APIRouter(prefix="/auth", tags=["auth"])


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


@router.post("/admin_login", response_model=LoginResponse)
async def admin_login(payload: AdminLoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(User).where(User.username == payload.username.strip())
    )
    user = result.scalar_one_or_none()

    # 密码错误与账号不存在返回相同信息，避免账号枚举
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=400, detail="账号或密码错误")

    if user.role != "admin":
        raise HTTPException(status_code=403, detail="该账号无管理员权限")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        await db.commit()

    token = create_access_token(user.id)
    return LoginResponse(token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        session_data = await code2session(payload.code)
        openid = session_data["openid"]
    except Exception:
        # 不向客户端泄露微信接口细节
        raise HTTPException(status_code=400, detail="微信登录失败，请稍后重试")

    result = await db.execute(select(User).where(User.openid == openid))
    user = result.scalar_one_or_none()

    if not user:
        user = User(openid=openid, nickname="校园用户")
        db.add(user)
        await db.commit()
        await db.refresh(user)

    token = create_access_token(user.id)
    return LoginResponse(token=token, user=UserOut.model_validate(user))


@router.patch("/profile", response_model=UserOut)
async def update_profile(
    payload: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.nickname is not None:
        current_user.nickname = payload.nickname.strip()[:64]
    if payload.avatar_url is not None:
        current_user.avatar_url = payload.avatar_url

    await db.commit()
    await db.refresh(current_user)
    return UserOut.model_validate(current_user)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6, max_length=128)
    nickname: str = Field(min_length=1, max_length=64)


@router.post("/register", response_model=LoginResponse)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)):
    import uuid

    username = payload.username.strip()
    result = await db.execute(select(User).where(User.username == username))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="该账号已被注册")

    new_user = User(
        openid=f"local_{uuid.uuid4().hex[:16]}",
        username=username,
        password_hash=hash_password(payload.password),
        nickname=payload.nickname.strip(),
        role="user",
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    token = create_access_token(new_user.id)
    return LoginResponse(token=token, user=UserOut.model_validate(new_user))


class AccountLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


@router.post("/account_login", response_model=LoginResponse)
async def account_login(
    payload: AccountLoginRequest, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(User).where(User.username == payload.username.strip())
    )
    user = result.scalar_one_or_none()

    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=400, detail="账号或密码错误")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        await db.commit()

    token = create_access_token(user.id)
    return LoginResponse(token=token, user=UserOut.model_validate(user))
