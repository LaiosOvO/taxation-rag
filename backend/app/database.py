"""数据库连接 + 全局 settings。"""
from __future__ import annotations

import os
from pydantic_settings import BaseSettings
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base


class Settings(BaseSettings):
    # LLM
    glm_api_key: str = ""
    glm_base_url: str = "https://open.bigmodel.cn/api/coding/paas/v4"
    chat_model: str = "glm-5.1"
    embedding_model: str = "embedding-3"
    # 聊天模型上下文窗口（token），按模型能力而非写死的字符数
    # GLM-5.1 官方支持 128k；留 8k 给输出 + 系统提示
    chat_context_tokens: int = 128_000

    # Proxy
    http_proxy: str = ""
    https_proxy: str = ""
    no_proxy: str = "localhost,.cn"

    # Storage
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin123"
    minio_bucket: str = "taxation-rag"
    minio_secure: bool = False

    database_url: str = "postgresql://rag:ragpwd@postgres:5432/taxation_rag"
    es_url: str = "http://elasticsearch:9200"
    redis_url: str = "redis://redis:6379/0"

    # Auth
    jwt_secret: str = "change-me"
    jwt_expire_hours: int = 24

    cors_origins: str = "http://localhost:3000"

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
