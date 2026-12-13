import httpx

from app.config import settings

_token_cache: dict = {"token": None, "expires_at": 0.0}


async def _get_access_token() -> str | None:
    """获取并缓存微信 access_token（含 5 分钟过期缓冲）。"""
    import time

    now = time.time()
    if _token_cache["token"] and _token_cache["expires_at"] > now + 300:
        return _token_cache["token"]
    if not settings.WECHAT_APPID or not settings.WECHAT_SECRET:
        return None
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                "https://api.weixin.qq.com/cgi-bin/token",
                params={
                    "grant_type": "client_credential",
                    "appid": settings.WECHAT_APPID,
                    "secret": settings.WECHAT_SECRET,
                },
            )
            data = resp.json()
        token = data.get("access_token")
        if token:
            _token_cache["token"] = token
            _token_cache["expires_at"] = now + int(data.get("expires_in", 7200))
        return token
    except Exception:
        return None


async def send_subscribe_message(
    openid: str, template_id: str, data: dict, page: str = "pages/index/index"
) -> bool:
    """发送订阅消息。"""
    if settings.WECHAT_MOCK:
        return True
    if not template_id:
        return False

    token = await _get_access_token()
    if not token:
        return False

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                "https://api.weixin.qq.com/cgi-bin/message/subscribe/send",
                params={"access_token": token},
                json={
                    "touser": openid,
                    "template_id": template_id,
                    "page": page,
                    "data": data,
                },
            )
            return resp.json().get("errcode") == 0
    except Exception:
        return False
