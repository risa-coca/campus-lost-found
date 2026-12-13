from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    JWT_SECRET: str
    JWT_EXPIRE_MINUTES: int = 10080
    WECHAT_APPID: str = ""
    WECHAT_SECRET: str = ""
    WECHAT_MOCK: bool = True
    PUBLIC_BASE_URL: str = "http://127.0.0.1:8000"

    WECHAT_TEMPLATE_MATCH: str = ""
    WECHAT_TEMPLATE_CLAIM: str = ""

    ZHIPU_API_KEY: str = ""

    # 允许跨域的来源，逗号分隔；生产环境应显式配置，避免 "*" + credentials 的安全问题
    CORS_ORIGINS: str = "*"
    # 本地静态资源根目录（绝对路径，避免依赖进程工作目录）
    STATIC_DIR: str = ""
    # 单张上传图片最大字节数（默认 5MB）
    MAX_UPLOAD_BYTES: int = 5 * 1024 * 1024
    # 是否加载本地向量模型（测试/无模型环境可关闭以加速启动）
    ENABLE_EMBEDDING: bool = True

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    @property
    def static_path(self) -> Path:
        if self.STATIC_DIR:
            return Path(self.STATIC_DIR).resolve()
        return Path(__file__).resolve().parent.parent / "static"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        return origins or ["*"]


settings = Settings()
