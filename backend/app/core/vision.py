import base64
from pathlib import Path

from app.config import settings


def analyze_image_with_glm(
    image_url: str,
    prompt: str = "请详细描述这张图片中的物品，包括它的类别、颜色、品牌、材质以及任何显著的特征。",
):
    """调用智谱 GLM 视觉模型分析图片（Base64 方式）。"""
    api_key = settings.ZHIPU_API_KEY
    if not api_key:
        return None

    # 延迟导入，避免未安装 SDK 时阻塞整个后端启动
    try:
        from zai import ZhipuAiClient
    except ImportError:
        return None

    # 安全：只接受本站 /static/uploads/ 下的图片，且解析后必须仍在上传目录内，
    # 阻断 ../../ 等路径遍历，防止读取服务器任意文件并外发
    base_url = settings.PUBLIC_BASE_URL.rstrip("/")
    if not image_url.startswith(base_url + "/static/uploads/"):
        return None
    relative = image_url[len(base_url) :].lstrip("/")
    upload_dir = (settings.static_path / "uploads").resolve()
    try:
        local_path = (settings.static_path / relative).resolve()
    except (OSError, ValueError):
        return None
    if upload_dir not in local_path.parents or not local_path.is_file():
        return None

    try:
        raw = local_path.read_bytes()
    except OSError:
        return None
    if len(raw) > settings.MAX_UPLOAD_BYTES:
        return None
    base64_image = base64.b64encode(raw).decode("utf-8")

    try:
        client = ZhipuAiClient(api_key=api_key)
        response = client.chat.completions.create(
            model="glm-4.6v-flash",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_image}"
                            },
                        },
                    ],
                }
            ],
        )
        return response.choices[0].message.content
    except Exception:
        # 由调用方降级处理，不向客户端暴露下游错误
        return None
